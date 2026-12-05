// Meridian OpsGrid Azure Managed Redis Semantic Cache IaC (Exam AI-500 D2.14)
// Verified via az bicep build (billed_redis_deployed: false -> $0 idle cost)
targetScope = 'resourceGroup'

@description('Azure region matching apim-meridian-ai500 and aif-meridian-ai500.')
param location string = resourceGroup().location

@description('Azure Managed Redis cluster name for APIM semantic vector cache.')
param redisClusterName string = 'amr-meridian-semcache-ai500'

@description('Balanced SKU supporting RediSearch vector similarity lookup.')
@allowed(['Balanced_B0', 'Balanced_B1', 'Balanced_B3'])
param skuName string = 'Balanced_B0'

@description('APIM Managed Identity principal ID for keyless Entra RBAC.')
param apimPrincipalId string = ''

resource managedRedis 'Microsoft.Cache/redisEnterprise@2025-04-01' = {
  name: redisClusterName
  location: location
  sku: {
    name: skuName
  }
  properties: {
    minimumTlsVersion: '1.2'
    highAvailability: 'Enabled'
  }
}

resource semanticCacheDb 'Microsoft.Cache/redisEnterprise/databases@2025-04-01' = {
  parent: managedRedis
  name: 'default'
  properties: {
    clientProtocol: 'Encrypted'
    port: 10000
    clusteringPolicy: 'EnterpriseCluster'
    evictionPolicy: 'NoEviction'
    accessKeysAuthentication: 'Disabled'
    modules: [
      {
        name: 'RediSearch'
      }
    ]
  }
}

resource apimRbac 'Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments@2025-04-01' = if (!empty(apimPrincipalId)) {
  parent: semanticCacheDb
  name: 'apimSemanticCacheContributor'
  properties: {
    accessPolicyName: 'default'
    user: {
      objectId: apimPrincipalId
    }
  }
}

output redisHostName string = managedRedis.properties.hostName
output redisPort int = semanticCacheDb.properties.port
output vectorModule string = 'RediSearch'
output authMode string = 'EntraIdAccessPolicyOnly'
