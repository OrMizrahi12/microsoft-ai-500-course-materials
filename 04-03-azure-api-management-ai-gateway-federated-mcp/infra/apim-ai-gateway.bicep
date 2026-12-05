@description('Azure region for Azure API Management AI Gateway')
param location string = 'eastus2'

@description('Globally unique Azure API Management service name')
param apimName string = 'apim-meridian-ai500'

@description('APIM v2 or Consumption SKU for rapid provisioning')
@allowed([
  'BasicV2'
  'Consumption'
])
param skuName string = 'BasicV2'

@description('Publisher display name')
param publisherName string = 'Meridian OpsGrid Platform'

@description('Publisher email supplied at deploy time')
param publisherEmail string

@secure()
@description('Backend Azure Functions host key stored as a secret Named Value')
param funcMcpBackendKey string

@secure()
@description('Backend Logic Apps SAS signature stored as a secret Named Value')
param logicItsmSasSig string

param logicItsmApiVersion string = '2022-05-01'
param logicItsmSp string = '/triggers/When_a_HTTP_request_is_received/run'
param logicItsmSv string = '1.0'

resource apim 'Microsoft.ApiManagement/service@2024-05-01' = {
  name: apimName
  location: location
  sku: {
    name: skuName
    capacity: skuName == 'Consumption' ? 0 : 1
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    publisherName: publisherName
    publisherEmail: publisherEmail
  }
}

resource nvFuncKey 'Microsoft.ApiManagement/service/namedValues@2024-05-01' = {
  parent: apim
  name: 'func-mcp-backend-key'
  properties: {
    displayName: 'func-mcp-backend-key'
    secret: true
    value: funcMcpBackendKey
  }
}

resource nvLogicSig 'Microsoft.ApiManagement/service/namedValues@2024-05-01' = {
  parent: apim
  name: 'logic-itsm-sas-sig'
  properties: {
    displayName: 'logic-itsm-sas-sig'
    secret: true
    value: logicItsmSasSig
  }
}

resource nvLogicVer 'Microsoft.ApiManagement/service/namedValues@2024-05-01' = {
  parent: apim
  name: 'logic-itsm-api-version'
  properties: {
    displayName: 'logic-itsm-api-version'
    secret: false
    value: logicItsmApiVersion
  }
}

resource nvLogicSp 'Microsoft.ApiManagement/service/namedValues@2024-05-01' = {
  parent: apim
  name: 'logic-itsm-sp'
  properties: {
    displayName: 'logic-itsm-sp'
    secret: false
    value: logicItsmSp
  }
}

resource nvLogicSv 'Microsoft.ApiManagement/service/namedValues@2024-05-01' = {
  parent: apim
  name: 'logic-itsm-sv'
  properties: {
    displayName: 'logic-itsm-sv'
    secret: false
    value: logicItsmSv
  }
}

resource mcpApi 'Microsoft.ApiManagement/service/apis@2024-05-01' = {
  parent: apim
  name: 'federated-mcp'
  properties: {
    displayName: 'Meridian Federated MCP Gateway'
    path: 'mcp'
    protocols: [
      'https'
    ]
    serviceUrl: 'https://func-meridian-mcp-ai500.azurewebsites.net'
    subscriptionRequired: true
  }
}

resource mcpPostOp 'Microsoft.ApiManagement/service/apis/operations@2024-05-01' = {
  parent: mcpApi
  name: 'mcp-jsonrpc'
  properties: {
    displayName: 'MCP JSON-RPC 2.0 Streamable HTTP'
    method: 'POST'
    urlTemplate: '/'
  }
}

resource mcpPostPolicy 'Microsoft.ApiManagement/service/apis/operations/policies@2024-05-01' = {
  parent: mcpPostOp
  name: 'policy'
  dependsOn: [
    nvFuncKey
  ]
  properties: {
    format: 'rawxml'
    value: loadTextContent('./apim-policies/mcp-federated-policy.xml')
  }
}

resource itsmApi 'Microsoft.ApiManagement/service/apis@2024-05-01' = {
  parent: apim
  name: 'itsm-dispatch'
  properties: {
    displayName: 'Meridian Federated ITSM Dispatch'
    path: 'itsm'
    protocols: [
      'https'
    ]
    serviceUrl: 'https://logic-meridian-mcp-ai500.azurewebsites.net'
    subscriptionRequired: true
  }
}

resource itsmV2Op 'Microsoft.ApiManagement/service/apis/operations@2024-05-01' = {
  parent: itsmApi
  name: 'dispatch-v2'
  properties: {
    displayName: 'ITSM Dispatch v2 (Active)'
    method: 'POST'
    urlTemplate: '/v2/dispatch'
  }
}

resource itsmV2Policy 'Microsoft.ApiManagement/service/apis/operations/policies@2024-05-01' = {
  parent: itsmV2Op
  name: 'policy'
  dependsOn: [
    nvLogicSig
    nvLogicVer
    nvLogicSp
    nvLogicSv
  ]
  properties: {
    format: 'rawxml'
    value: loadTextContent('./apim-policies/itsm-v2-policy.xml')
  }
}

resource itsmV1Op 'Microsoft.ApiManagement/service/apis/operations@2024-05-01' = {
  parent: itsmApi
  name: 'dispatch-v1'
  properties: {
    displayName: 'ITSM Dispatch v1 (Deprecated)'
    method: 'POST'
    urlTemplate: '/v1/dispatch'
  }
}

resource itsmV1Policy 'Microsoft.ApiManagement/service/apis/operations/policies@2024-05-01' = {
  parent: itsmV1Op
  name: 'policy'
  dependsOn: [
    nvLogicSig
    nvLogicVer
    nvLogicSp
    nvLogicSv
  ]
  properties: {
    format: 'rawxml'
    value: loadTextContent('./apim-policies/itsm-v1-deprecated-policy.xml')
  }
}

resource agentSub 'Microsoft.ApiManagement/service/subscriptions@2024-05-01' = {
  parent: apim
  name: 'meridian-agents-sub'
  properties: {
    displayName: 'Meridian OpsGrid Agents Subscription'
    scope: '/apis'
    state: 'active'
    allowTracing: false
  }
}

output gatewayUrl string = apim.properties.gatewayUrl
output skuDeployed string = apim.sku.name
