// One OpsGrid runtime app per DTAP stage, built from the same image tag.
// Prod keeps multiple revisions so a canary can share traffic with stable.
targetScope = 'resourceGroup'

@allowed(['dev', 'test', 'acceptance', 'prod'])
param stage string
param image string
param revisionSuffix string
@description('Revision labeled stable in prod; empty on the first release.')
param stableRevision string = ''
@allowed(['none', 'errors'])
param fault string = 'none'
param location string = resourceGroup().location

var appName = 'opsgrid-${stage}'
var canary = stage == 'prod' && !empty(stableRevision)
var candidate = '${appName}--${revisionSuffix}'

resource env 'Microsoft.App/managedEnvironments@2024-03-01' existing = {
  name: 'cae-opsgrid'
}

var identityId = resourceId(
  'Microsoft.ManagedIdentity/userAssignedIdentities',
  'id-opsgrid-acrpull'
)

module app 'modules/container-app.bicep' = {
  name: '${appName}-${revisionSuffix}'
  params: {
    name: appName
    location: location
    environmentId: env.id
    identityId: identityId
    image: image
    revisionSuffix: revisionSuffix
    revisionsMode: stage == 'prod' ? 'Multiple' : 'Single'
    // New prod revision starts at 0%: the pipeline shifts traffic step by step.
    traffic: canary
      ? [
          { revisionName: stableRevision, weight: 100, label: 'stable' }
          { revisionName: candidate, weight: 0, label: 'canary' }
        ]
      : [{ latestRevision: true, weight: 100 }]
    env: [
      { name: 'OPSGRID_VERSION', value: revisionSuffix }
      { name: 'OPSGRID_FAULT', value: stage == 'prod' ? fault : 'none' }
    ]
  }
}

output fqdn string = app.outputs.fqdn
output candidate string = candidate
