// Consumption-only Container Apps environment: no idle charge, apps scale to zero.
param location string
param prefix string

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${prefix}'
  location: location
  properties: {
    zoneRedundant: false
  }
}

output name string = env.name
