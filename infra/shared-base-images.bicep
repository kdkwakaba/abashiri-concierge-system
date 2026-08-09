targetScope = 'resourceGroup'

@minLength(5)
@maxLength(50)
@description('Globally unique Azure Container Registry name for versioned shared base images.')
param registryName string

param location string = resourceGroup().location

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: registryName
  location: location
  sku: {
    name: 'Standard'
  }
  properties: {
    adminUserEnabled: false
  }
}

output loginServer string = registry.properties.loginServer
output name string = registry.name
