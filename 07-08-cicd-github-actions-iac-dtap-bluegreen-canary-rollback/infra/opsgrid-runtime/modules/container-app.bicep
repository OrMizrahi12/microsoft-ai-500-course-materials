// Container App: health probes, scale to zero, managed-identity image pull.
param name string
param location string
param environmentId string
param identityId string
param image string
param revisionSuffix string
@allowed(['Single', 'Multiple'])
param revisionsMode string
param traffic array
param env array

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: name
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identityId}': {}
    }
  }
  properties: {
    environmentId: environmentId
    configuration: {
      activeRevisionsMode: revisionsMode
      ingress: {
        external: true
        targetPort: 8080
        traffic: traffic
      }
      registries: [
        { server: split(image, '/')[0], identity: identityId }
      ]
    }
    template: {
      revisionSuffix: revisionSuffix
      containers: [
        {
          name: 'opsgrid'
          image: image
          env: env
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          probes: [
            { type: 'Liveness', httpGet: { path: '/healthz', port: 8080 } }
            { type: 'Readiness', httpGet: { path: '/healthz', port: 8080 } }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 2
        rules: [
          { name: 'http', http: { metadata: { concurrentRequests: '50' } } }
        ]
      }
    }
  }
}

output fqdn string = app.properties.configuration.ingress.fqdn
