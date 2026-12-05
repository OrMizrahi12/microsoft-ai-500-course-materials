@description('Existing Cosmos DB for NoSQL account name')
param accountName string = 'cosmos-meridian-ai500'

@description('Existing SQL database name for Meridian OpsGrid memory')
param databaseName string = 'opsgrid-memory'

@description('Multi-tenant isolated container with Sharded DiskANN')
param containerName string = 'agent-memories-isolated'

resource cosmosAccount 'Microsoft.DocumentDB/databaseAccounts@2025-10-15' existing = {
  name: accountName
}

resource memoryDb 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2025-10-15' existing = {
  parent: cosmosAccount
  name: databaseName
}

resource isolatedContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2025-10-15' = {
  parent: memoryDb
  name: containerName
  properties: {
    resource: {
      id: containerName
      defaultTtl: -1
      partitionKey: {
        paths: [
          '/tenantId'
          '/agentScope'
        ]
        kind: 'MultiHash'
        version: 2
      }
      vectorEmbeddingPolicy: {
        vectorEmbeddings: [
          {
            path: '/embedding'
            dataType: 'float32'
            distanceFunction: 'cosine'
            dimensions: 1536
          }
        ]
      }
      indexingPolicy: {
        indexingMode: 'consistent'
        automatic: true
        includedPaths: [
          { path: '/*' }
        ]
        excludedPaths: [
          { path: '/"_etag"/?' }
          { path: '/embedding/*' }
        ]
        vectorIndexes: [
          {
            path: '/embedding'
            type: 'diskANN'
            vectorIndexShardKey: [
              '/tenantId'
            ]
          }
        ]
      }
    }
  }
}

output containerName string = isolatedContainer.name
output partitionPaths array = isolatedContainer.properties.resource.partitionKey.paths
output defaultTtl int = isolatedContainer.properties.resource.defaultTtl
