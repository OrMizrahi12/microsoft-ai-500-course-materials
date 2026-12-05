// Shared release foundation: registry, pull identity, Container Apps environment.
// Deployed once per pipeline run with what-if first; every DTAP stage reuses it.
targetScope = 'resourceGroup'

param location string = resourceGroup().location
param prefix string = 'opsgrid'

module registry 'modules/registry.bicep' = {
  name: '${prefix}-registry'
  params: {
    location: location
    prefix: prefix
  }
}

module environment 'modules/container-env.bicep' = {
  name: '${prefix}-environment'
  params: {
    location: location
    prefix: prefix
  }
}

output registryServer string = registry.outputs.loginServer
output registryName string = registry.outputs.name
output environmentName string = environment.outputs.name
