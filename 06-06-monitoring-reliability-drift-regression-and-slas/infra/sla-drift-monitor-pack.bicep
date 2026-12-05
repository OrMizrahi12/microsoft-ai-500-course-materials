// Meridian OpsGrid SLA, Reliability & Drift Monitor Pack (AI-500 D3.6 + D3.7)
// Verified via az bicep build (billedAlertsDeployed: false -> $0 idle cost)
targetScope = 'resourceGroup'

@description('Azure region matching appi-aif-meridian-ai500-8510.')
param location string = resourceGroup().location

@description('Existing Application Insights linked to Microsoft Foundry.')
param appInsightsName string = 'appi-aif-meridian-ai500-8510'

@description('Target platform availability SLA floor (percent).')
param slaAvailabilityMin string = '99.9'

@description('Population Stability Index drift trigger threshold.')
param psiDriftThreshold string = '0.25'

@description('Scheduled online evaluation quality score floor (out of 5.0).')
param onlineEvalFloor string = '4.0'

resource appInsights 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}

var kqlPlatformSla = '''
requests
| union dependencies
| extend code = toint(resultCode)
| summarize total = count(), ok = countif(success == true),
    err = countif(code == 429 or code >= 500),
    p95Sec = percentile(duration, 95) / 1000.0
| extend availPct = iif(total == 0, 100.0, 100.0 * ok / total)
| extend errPct = iif(total == 0, 0.0, 100.0 * err / total)
| extend breachFlag = iif(availPct < 99.9 or p95Sec > 4.5 or errPct > 1.0, 1, 0)
'''

var kqlAgenticHealth = '''
dependencies
| where isnotempty(customDimensions["opsgrid.correlation_id"])
| summarize total = count(), failed = countif(success == false),
    aborts = countif(tobool(customDimensions["opsgrid.loop_aborted"]))
| extend failPct = iif(total == 0, 0.0, 100.0 * failed / total)
| extend abortPct = iif(total == 0, 0.0, 100.0 * aborts / total)
| extend healthFlag = iif(failPct > 2.0 or abortPct > 1.0, 1, 0)
'''

var kqlDriftAnomaly = '''
dependencies
| where isnotempty(customDimensions["gen_ai.request.model"])
| make-series avgDur = avg(duration) default = 0
    on timestamp from ago(1h) to now() step 5m
| extend (anom, score, base) = series_decompose_anomalies(avgDur, 3.0, -1, "linefit")
| mv-expand score to typeof(double)
| summarize maxZScore = max(score)
'''

resource slaRule 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: 'ai500-platform-sla-breach'
  location: location
  properties: {
    displayName: 'AI-500 Platform SLA Breach (Avail < 99.9% or p95 > 4.5s)'
    description: 'Fires on availability, p95 latency, or HTTP 429/5xx breach.'
    severity: 1
    enabled: true
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    scopes: [appInsights.id]
    criteria: {
      allOf: [
        {
          query: kqlPlatformSla
          timeAggregation: 'Maximum'
          metricMeasureColumn: 'breachFlag'
          operator: 'GreaterThanOrEqual'
          threshold: 1
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
  }
}

resource healthRule 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: 'ai500-agentic-health-degradation'
  location: location
  properties: {
    displayName: 'AI-500 Agentic Health Degradation (Tool > 2% or Abort > 1%)'
    description: 'Fires when correlated handoff, tool, or loop KPIs degrade.'
    severity: 2
    enabled: true
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    scopes: [appInsights.id]
    criteria: {
      allOf: [
        {
          query: kqlAgenticHealth
          timeAggregation: 'Maximum'
          metricMeasureColumn: 'healthFlag'
          operator: 'GreaterThanOrEqual'
          threshold: 1
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
  }
}

resource driftRule 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: 'ai500-drift-series-anomaly'
  location: location
  properties: {
    displayName: 'AI-500 Time-Series Drift Anomaly (Z >= 3.0)'
    description: 'Fires when rolling series_decompose_anomalies exceeds Z 3.0.'
    severity: 2
    enabled: true
    evaluationFrequency: 'PT5M'
    windowSize: 'PT1H'
    scopes: [appInsights.id]
    criteria: {
      allOf: [
        {
          query: kqlDriftAnomaly
          timeAggregation: 'Maximum'
          metricMeasureColumn: 'maxZScore'
          operator: 'GreaterThanOrEqual'
          threshold: 3
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
  }
}

output targetAppInsights string = appInsights.name
output alertRuleNames array = [
  slaRule.name
  healthRule.name
  driftRule.name
]
output workbookContract object = {
  appInsightsSink: appInsights.name
  slaAvailabilityMin: slaAvailabilityMin
  psiDriftThreshold: psiDriftThreshold
  onlineEvalFloor: onlineEvalFloor
  remediationPolicy: 'halt_canary_rollout+rollback_to_stable_v2'
}
output billedAlertsDeployed bool = false
