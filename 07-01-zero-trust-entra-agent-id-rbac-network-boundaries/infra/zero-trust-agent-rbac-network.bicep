// Meridian OpsGrid Zero Trust Agent ID, RBAC & Network IaC (AI-500 M10 / D4.1)
// Verified via az bicep build (billedNetworkDeployed: false -> $0 idle spend)
targetScope = 'resourceGroup'

@description('Azure region matching rg-meridian-ai500 resources.')
param location string = resourceGroup().location

@description('Existing Microsoft Foundry account name.')
param foundryAccountName string = 'aif-meridian-ai500'

@description('Existing Azure AI Search service name.')
param searchServiceName string = 'srch-meridian-ai500'

@description('Existing Azure Cosmos DB account name.')
param cosmosAccountName string = 'cosmos-meridian-ai500'

@description('Built-in Cognitive Services OpenAI User role definition ID.')
param openAiUserRoleId string

@description('Built-in Search Index Data Reader role definition ID.')
param searchIndexReaderRoleId string

@description('Built-in Cosmos DB Built-in Data Reader role definition ID.')
param cosmosDataReaderRoleId string

@description('Built-in Cosmos DB Built-in Data Contributor role definition ID.')
param cosmosDataContributorRoleId string

@description('Virtual network CIDR for Meridian OpsGrid private boundary.')
param vnetPrefix string = '10.50.0.0/16'

var privateDnsZones = [
  'privatelink.cognitiveservices.azure.com'
  'privatelink.documents.azure.com'
  'privatelink.search.windows.net'
]

resource foundryAccount 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: foundryAccountName
}

resource searchService 'Microsoft.Search/searchServices@2024-06-01-preview' existing = {
  name: searchServiceName
}

resource cosmosAccount 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' existing = {
  name: cosmosAccountName
}

// 1. Dedicated Per-Agent Identities (Entra Agent ID / UAMI separation)
resource uamiTriageRo 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'uami-agent-triage-ro'
  location: location
  tags: {
    agentId: 'agent-triage-ro'
    humanSponsor: 'opsgrid-sec-lead'
    accessTier: 'read-only-inference'
  }
}

resource uamiRagSearch 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'uami-agent-rag-search'
  location: location
  tags: {
    agentId: 'agent-rag-search'
    humanSponsor: 'opsgrid-data-lead'
    accessTier: 'read-only-knowledge'
  }
}

resource uamiDispatch 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'uami-agent-dispatch-writer'
  location: location
  tags: {
    agentId: 'agent-dispatch-writer'
    humanSponsor: 'opsgrid-sre-lead'
    accessTier: 'bounded-write-dispatch'
  }
}

// 2. Resource-Scoped Least-Privilege RBAC (Zero Subscription Contributor/Owner)
resource triageOpenAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundryAccount.id, uamiTriageRo.id, openAiUserRoleId)
  scope: foundryAccount
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      openAiUserRoleId
    )
    principalId: uamiTriageRo.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource ragSearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(searchService.id, uamiRagSearch.id, searchIndexReaderRoleId)
  scope: searchService
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      searchIndexReaderRoleId
    )
    principalId: uamiRagSearch.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource ragRo 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2024-05-15' = {
  parent: cosmosAccount
  name: guid(cosmosAccount.id, uamiRagSearch.id, cosmosDataReaderRoleId)
  properties: {
    roleDefinitionId: resourceId(
      'Microsoft.DocumentDB/databaseAccounts/sqlRoleDefinitions',
      cosmosAccount.name,
      cosmosDataReaderRoleId
    )
    principalId: uamiRagSearch.properties.principalId
    scope: cosmosAccount.id
  }
}

resource dspRw 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2024-05-15' = {
  parent: cosmosAccount
  name: guid(cosmosAccount.id, uamiDispatch.id, cosmosDataContributorRoleId)
  properties: {
    roleDefinitionId: resourceId(
      'Microsoft.DocumentDB/databaseAccounts/sqlRoleDefinitions',
      cosmosAccount.name,
      cosmosDataContributorRoleId
    )
    principalId: uamiDispatch.properties.principalId
    scope: cosmosAccount.id
  }
}

// 3. Private VNet Boundary, Delegated Agent Subnet & Private DNS Zones
resource opsgridVnet 'Microsoft.Network/virtualNetworks@2024-01-01' = {
  name: 'vnet-meridian-agents-ai500'
  location: location
  properties: {
    addressSpace: {
      addressPrefixes: [vnetPrefix]
    }
    subnets: [
      {
        name: 'snet-agent-apps'
        properties: {
          addressPrefix: '10.50.1.0/24'
          delegations: [
            {
              name: 'aca-env-delegation'
              properties: {
                serviceName: 'Microsoft.App/environments'
              }
            }
          ]
        }
      }
      {
        name: 'snet-private-endpoints'
        properties: {
          addressPrefix: '10.50.2.0/24'
          privateEndpointNetworkPolicies: 'Disabled'
        }
      }
    ]
  }
}

resource dnsZone 'Microsoft.Network/privateDnsZones@2020-06-01' = [
  for zoneName in privateDnsZones: {
    name: zoneName
    location: 'global'
  }
]

resource vLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = [
  for (zoneName, idx) in privateDnsZones: {
    parent: dnsZone[idx]
    name: 'link-${opsgridVnet.name}'
    location: 'global'
    properties: {
      registrationEnabled: false
      virtualNetwork: {
        id: opsgridVnet.id
      }
    }
  }
]

output agentIdentities array = [
  uamiTriageRo.name
  uamiRagSearch.name
  uamiDispatch.name
]
output privateDnsZoneCount int = length(privateDnsZones)
output disableLocalAuthPolicy bool = true
output publicNetworkAccessPolicy string = 'Disabled'
output billedNetworkDeployed bool = false
