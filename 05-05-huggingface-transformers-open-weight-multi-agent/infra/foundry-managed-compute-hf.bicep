@description('Azure region for Foundry Managed Compute endpoint')
param location string = resourceGroup().location

@description('Existing Microsoft Foundry / Azure ML workspace name')
param workspaceName string = 'aif-meridian-ai500'

@description('Managed Online Endpoint serving an open-weight HF model')
param endpointName string = 'opsgrid-hf-vllm-ep'

@description('Blue deployment name for blue/green traffic splits')
param blueDeploymentName string = 'hf-llama-blue'

@description('Blue/green traffic share routed to blue deployment')
@minValue(0)
@maxValue(100)
param blueTrafficPercent int = 100

@description('Hugging Face Hub model ID loaded by vLLM or TGI')
param huggingFaceModelId string = 'meta-llama/Llama-3.1-8B-Instruct'

@description('Open-weight serving engine container runtime')
@allowed([
  'vllm'
  'tgi'
])
param servingEngine string = 'vllm'

@description('Dedicated GPU SKU for managed open-weight inference')
param instanceType string = 'Standard_NC24ads_A100_v4'

@description('Dedicated GPU instance count for fixed-rate throughput')
@minValue(1)
@maxValue(4)
param instanceCount int = 1

@description('Disable public network access for private VNet isolation')
@allowed([
  'Disabled'
  'Enabled'
])
param publicNetworkAccess string = 'Disabled'

@description('Curated Foundry vLLM / TGI container environment asset ID')
param envId string = 'azureml://registries/azureml/environments/vllm/versions/1'

@description('Registered Hugging Face model asset ID in Foundry registry')
param modelId string = 'azureml://registries/HuggingFace/models/llama-8b/versions/1'

resource ws 'Microsoft.MachineLearningServices/workspaces@2024-10-01' existing = {
  name: workspaceName
}

resource hfEp 'Microsoft.MachineLearningServices/workspaces/onlineEndpoints@2024-10-01' = {
  parent: ws
  name: endpointName
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    authMode: 'AADToken'
    publicNetworkAccess: publicNetworkAccess
    description: 'Meridian OpsGrid open-weight HF vLLM/TGI endpoint (D2.18)'
    traffic: {
      '${blueDeploymentName}': blueTrafficPercent
    }
  }
}

resource blue 'Microsoft.MachineLearningServices/workspaces/onlineEndpoints/deployments@2024-10-01' = {
  parent: hfEp
  name: blueDeploymentName
  location: location
  kind: 'Managed'
  sku: {
    name: 'Default'
    capacity: instanceCount
  }
  properties: {
    endpointComputeType: 'Managed'
    instanceType: instanceType
    model: modelId
    environmentId: envId
    environmentVariables: {
      HF_MODEL_ID: huggingFaceModelId
      SERVING_ENGINE: servingEngine
      OPENAI_COMPAT_ROUTE: '/v1/chat/completions'
      MAX_MODEL_LEN: '8192'
    }
    livenessProbe: {
      initialDelay: 'PT60S'
      period: 'PT15S'
      timeout: 'PT5S'
      failureThreshold: 3
    }
    readinessProbe: {
      initialDelay: 'PT45S'
      period: 'PT10S'
      timeout: 'PT5S'
      failureThreshold: 3
    }
    requestSettings: {
      requestTimeout: 'PT60S'
      maxConcurrentRequestsPerInstance: 8
    }
  }
}

output endpointScoringUri string = hfEp.properties.scoringUri
output authModeConfigured string = hfEp.properties.authMode
output deploymentSku string = instanceType
