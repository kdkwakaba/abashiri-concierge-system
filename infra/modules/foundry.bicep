param location string
param modelDeploymentCapacity int
param modelDeploymentName string
param modelName string
param modelVersion string
param namePrefix string

var customSubDomainName = '${namePrefix}-${uniqueString(subscription().id, resourceGroup().id, namePrefix)}-foundry'

resource foundryAccount 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: '${namePrefix}-foundry'
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  kind: 'AIServices'
  sku: {
    name: 'S0'
  }
  properties: {
    allowProjectManagement: true
    customSubDomainName: customSubDomainName
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource modelDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: foundryAccount
  name: modelDeploymentName
  sku: {
    name: 'GlobalStandard'
    capacity: modelDeploymentCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: modelName
      version: modelVersion
    }
    versionUpgradeOption: 'OnceNewDefaultVersionAvailable'
  }
}

resource foundryProject 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: foundryAccount
  name: '${namePrefix}-project'
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    displayName: 'Abashiri Concierge'
    description: 'AI project for the Abashiri concierge application.'
  }
}

output endpoint string = foundryAccount.properties.endpoint
output name string = foundryAccount.name
output projectId string = foundryProject.id
output projectName string = foundryProject.name
output modelDeploymentName string = modelDeployment.name
