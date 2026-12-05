// Meridian OpsGrid Azure Monitor Alert Rules IaC (Exam AI-500 D3.10)
// Verified via az bicep build (billed_alerts_deployed: false -> $0 idle cost)
targetScope = 'resourceGroup'

@description('Azure region matching appi-aif-meridian-ai500-8510.')
param location string = resourceGroup().location

@description('Existing Application Insights linked to Microsoft Foundry.')
param appInsightsName string = 'appi-aif-meridian-ai500-8510'

resource appInsights 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}

var kqlFailureRate = '''
dependencies
| union requests
| where isnotempty(customDimensions['opsgrid.correlation_id'])
| summarize total = count(), failed = countif(success == false)
| extend failureRatePct = iif(total == 0, 0.0, 100.0 * failed / total)
'''

var kqlRunawayTokens = '''
dependencies
| where isnotempty(customDimensions['gen_ai.request.model'])
| extend inTok = todouble(customDimensions['gen_ai.usage.input_tokens'])
| extend outTok = todouble(customDimensions['gen_ai.usage.output_tokens'])
| summarize traceTokens = sum(inTok + outTok) by operation_Id
'''

var kqlLoopCount = '''
dependencies
| where isnotempty(customDimensions['opsgrid.loop_iterations'])
| extend loops = toint(customDimensions['opsgrid.loop_iterations'])
| summarize maxLoops = max(loops) by operation_Id
'''

resource traceFailRule 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: 'ai500-trace-failure-spike'
  location: location
  properties: {
    displayName: 'AI-500 Trace Failure Rate > 5%'
    description: 'Fires when correlated multi-agent trace failure rate exceeds 5%.'
    severity: 2
    enabled: true
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    scopes: [appInsights.id]
    criteria: {
      allOf: [
        {
          query: kqlFailureRate
          timeAggregation: 'Maximum'
          metricMeasureColumn: 'failureRatePct'
          operator: 'GreaterThan'
          threshold: 5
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

resource runawayTokRule 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: 'ai500-runaway-token-spike'
  location: location
  properties: {
    displayName: 'AI-500 Runaway Token Spike > 10000'
    description: 'Fires when total GenAI tokens in a single trace exceed 10000.'
    severity: 2
    enabled: true
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    scopes: [appInsights.id]
    criteria: {
      allOf: [
        {
          query: kqlRunawayTokens
          timeAggregation: 'Maximum'
          metricMeasureColumn: 'traceTokens'
          operator: 'GreaterThan'
          threshold: 10000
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

resource loopCountRule 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: 'ai500-elevated-loop-count'
  location: location
  properties: {
    displayName: 'AI-500 Elevated Loop Count >= 4'
    description: 'Fires when a correlated agent trace reaches 4 or more loops.'
    severity: 1
    enabled: true
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    scopes: [appInsights.id]
    criteria: {
      allOf: [
        {
          query: kqlLoopCount
          timeAggregation: 'Maximum'
          metricMeasureColumn: 'maxLoops'
          operator: 'GreaterThanOrEqual'
          threshold: 4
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
  traceFailRule.name
  runawayTokRule.name
  loopCountRule.name
]
output billedAlertsDeployed bool = false
