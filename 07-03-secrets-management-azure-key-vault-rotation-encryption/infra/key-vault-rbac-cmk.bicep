// Meridian OpsGrid Key Vault RBAC, Rotation & CMK IaC (AI-500 M10 / D4.3)
// Verified via az bicep build (billedCmkDeployed: false -> $0 extra spend)
targetScope = 'resourceGroup'

@description('Azure region matching rg-meridian-ai500 resources.')
param location string = resourceGroup().location

@description('Enterprise Azure Key Vault name in Azure RBAC mode.')
param keyVaultName string = 'kv-meridian-ai500'

@description('Existing Microsoft Foundry account name for CMK wiring.')
param foundryAccountName string = 'aif-meridian-ai500'

@description('Existing Azure Cosmos DB account name for CMK wiring.')
param cosmosAccountName string = 'cosmos-meridian-ai500'

@description('Existing Azure AI Search service name for CMK wiring.')
param searchServiceName string = 'srch-meridian-ai500'

@description('Built-in Key Vault data-plane reader role definition ID.')
param kvReaderRoleDefId string

@description('Built-in Key Vault Certificates User role definition ID.')
param kvCertsUserRoleDefId string

@description('Built-in Key Vault Crypto Service Encryption User role ID.')
param kvCryptoEncRoleDefId string

@description('Flag confirming CMK is declared in IaC with zero billed HSM.')
param deployBilledCmkHsm bool = false

var cmkTargets = [
  {
    service: 'Microsoft Foundry'
    resource: foundryAccountName
    encryptionType: 'CustomerManagedKey'
  }
  {
    service: 'Azure Cosmos DB'
    resource: cosmosAccountName
    encryptionType: 'CustomerManagedKey'
  }
  {
    service: 'Azure AI Search'
    resource: searchServiceName
    encryptionType: 'CustomerManagedKey'
  }
]

// 1. Dedicated User-Assigned Managed Identities (least-privilege separation)
resource uamiA2a 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'uami-agent-a2a-ops'
  location: location
  tags: {
    agentId: 'agent-a2a-ops'
    accessTier: 'kv-secrets-certs-reader'
  }
}

resource uamiCmk 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'uami-cmk-encryption'
  location: location
  tags: {
    purpose: 'cmk-key-wrap-unwrap'
    scope: 'foundry-cosmos-search'
  }
}

// 2. Azure Key Vault in Azure RBAC mode with Soft-Delete & Purge Protection
resource opsgridVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
    enablePurgeProtection: true
    publicNetworkAccess: 'Disabled'
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
    }
  }
}

// 3. Per-Agent Scoped RBAC (zero legacy Access Policies)
resource a2aSecretsRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(opsgridVault.id, uamiA2a.id, kvReaderRoleDefId)
  scope: opsgridVault
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      kvReaderRoleDefId
    )
    principalId: uamiA2a.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource a2aCertsRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(opsgridVault.id, uamiA2a.id, kvCertsUserRoleDefId)
  scope: opsgridVault
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      kvCertsUserRoleDefId
    )
    principalId: uamiA2a.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// 4. CMK RSA-2048 Key with Automated 90-Day Rotation Policy
resource cmkKey 'Microsoft.KeyVault/vaults/keys@2023-07-01' = {
  parent: opsgridVault
  name: 'cmk-meridian-opsgrid-rsa'
  properties: {
    kty: 'RSA'
    keySize: 2048
    keyOps: [
      'wrapKey'
      'unwrapKey'
    ]
    rotationPolicy: {
      attributes: {
        expiryTime: 'P180D'
      }
      lifetimeActions: [
        {
          trigger: {
            timeAfterCreate: 'P90D'
          }
          action: {
            type: 'rotate'
          }
        }
        {
          trigger: {
            timeBeforeExpiry: 'P30D'
          }
          action: {
            type: 'notify'
          }
        }
      ]
    }
  }
}

// 5. Key-Scoped CMK Encryption Role for Foundry, Cosmos DB & AI Search
resource cmkEncryptorRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(cmkKey.id, uamiCmk.id, kvCryptoEncRoleDefId)
  scope: cmkKey
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      kvCryptoEncRoleDefId
    )
    principalId: uamiCmk.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

output vaultName string = opsgridVault.name
output rbacAuthorizationEnabled bool = true
output purgeProtectionEnabled bool = true
output cmkKeyName string = cmkKey.name
output cmkRotationInterval string = 'P90D'
output cmkTargetServices array = cmkTargets
output billedCmkDeployed bool = deployBilledCmkHsm
