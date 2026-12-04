@description('Azure region for Meridian OpsGrid compute baseline')
param location string = resourceGroup().location

@description('Deterministic short suffix for globally unique names')
param nameSuffix string = take(uniqueString(resourceGroup().id), 8)

// 1. Log Analytics Workspace for Container Apps telemetry
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'law-meridian-ai500'
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

// 2. Azure Container Apps Managed Environment (D1.12)
resource acaEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-meridian-ai500'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

// 3. Scale-to-zero Coordinator & A2A Container App (D1.12, D1.9)
resource coordinatorApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ca-opsgrid-coordinator'
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    managedEnvironmentId: acaEnv.id
    configuration: {
      activeRevisionsMode: 'Multiple'
      ingress: {
        external: false
        targetPort: 8080
        transport: 'http'
      }
    }
    template: {
      containers: [
        {
          name: 'coordinator'
          image: 'mcr.microsoft.com/k8se/quickstart:latest'
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 10
        rules: [
          {
            name: 'http-concurrency'
            http: {
              metadata: {
                concurrentRequests: '20'
              }
            }
          }
        ]
      }
    }
  }
}

// 4. Hardened Keyless Storage Account for MCP Function Host
resource mcpStorage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'stmeridian${nameSuffix}'
  location: location
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
}

// 5. Azure Functions Flex Consumption Plan for MCP Tools (D1.12)
resource mcpPlan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: 'asp-opsgrid-mcp'
  location: location
  kind: 'functionapp'
  sku: {
    tier: 'FlexConsumption'
    name: 'FC1'
  }
  properties: {
    reserved: true
  }
}

// 6. Serverless MCP Tool Host (Keyless Managed Identity, HTTPS-Only)
resource mcpFunctionApp 'Microsoft.Web/sites@2024-04-01' = {
  name: 'func-opsgrid-mcp-${nameSuffix}'
  location: location
  kind: 'functionapp,linux'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: mcpPlan.id
    httpsOnly: true
    siteConfig: {
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
    }
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${mcpStorage.properties.primaryEndpoints.blob}deployments'
          authentication: {
            type: 'SystemAssignedIdentity'
          }
        }
      }
      scaleAndConcurrency: {
        maximumInstanceCount: 40
        instanceMemoryMB: 2048
      }
      runtime: {
        name: 'python'
        version: '3.12'
      }
    }
  }
}

output coordinatorAppName string = coordinatorApp.name
output mcpFunctionAppName string = mcpFunctionApp.name
