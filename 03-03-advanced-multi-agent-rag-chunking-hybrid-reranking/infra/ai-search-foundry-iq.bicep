@description('Azure AI Search service name for Meridian OpsGrid Foundry IQ')
param searchServiceName string = 'srch-meridian-ai500'

@description('Azure region for the AI Search service')
param location string = 'eastus'

@description('Dedicated Basic SKU supporting HNSW vectors and Free L2 Semantic Ranker')
@allowed([
  'basic'
  'standard'
  'standard2'
])
param skuName string = 'basic'

@description('L2 Semantic Ranker billing tier (free tier includes 1,000 queries/month)')
@allowed([
  'free'
  'standard'
])
param semanticSearchTier string = 'free'

resource searchService 'Microsoft.Search/searchServices@2025-05-01' = {
  name: searchServiceName
  location: location
  sku: {
    name: skuName
  }
  properties: {
    replicaCount: 1
    partitionCount: 1
    hostingMode: 'Default'
    publicNetworkAccess: 'enabled'
    disableLocalAuth: true
    semanticSearch: semanticSearchTier
  }
}

output searchServiceName string = searchService.name
output searchEndpoint string = 'https://${searchService.name}.search.windows.net'
output sku string = searchService.sku.name
output semanticSearch string = searchService.properties.semanticSearch
output localAuthDisabled bool = searchService.properties.disableLocalAuth
