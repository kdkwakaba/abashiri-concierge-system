targetScope = 'resourceGroup'

@minLength(3)
@maxLength(8)
@description('Short environment suffix used in resource names.')
param environmentName string

@description('Azure region for all regional resources.')
param location string = resourceGroup().location

@description('Container image for the API. Set this after azd package or CI image publishing.')
param apiImage string = 'mcr.microsoft.com/k8se/quickstart:latest'

@description('Container image for the web application. Set this after azd package or CI image publishing.')
param webImage string = 'mcr.microsoft.com/k8se/quickstart:latest'

@minValue(0)
param appMinReplicas int = 0

@minValue(1)
param appMaxReplicas int = 3

@allowed([
  'Basic'
  'Standard'
  'Premium'
])
param acrSkuName string = 'Basic'

param apiCorsOrigins string = 'http://localhost:5173'
@minValue(1024)
param maxRequestBytes int = 262144
@minValue(1)
param rateLimitRequests int = 60
@minValue(1)
param rateLimitWindowSeconds int = 60
@minValue(1)
param maxSseConnections int = 8
param catalogPath string = '/app/data/seed/spots.json'
param liveCatalogEnabled bool = true
@description('Create application managed-identity role assignments during environment bootstrap.')
param manageRoleAssignments bool = true

@minValue(7)
@maxValue(730)
param logsRetentionDays int = 30

@minValue(3600)
param planTtlSeconds int = 86400

@minValue(1)
param modelDeploymentCapacity int = 225
param modelDeploymentName string = 'abashiri-chat'
param modelName string = 'gpt-5.6-terra'
param modelVersion string = '2026-07-09'

var namePrefix = 'abashiri-${environmentName}'

module observability 'modules/observability.bicep' = {
  name: 'observability'
  params: {
    location: location
    logsRetentionDays: logsRetentionDays
    namePrefix: namePrefix
  }
}

module data 'modules/data.bicep' = {
  name: 'data'
  params: {
    location: location
    namePrefix: namePrefix
    planTtlSeconds: planTtlSeconds
  }
}

module foundry 'modules/foundry.bicep' = {
  name: 'foundry'
  params: {
    location: location
    modelDeploymentCapacity: modelDeploymentCapacity
    modelDeploymentName: modelDeploymentName
    modelName: modelName
    modelVersion: modelVersion
    namePrefix: namePrefix
  }
}

module apps 'modules/apps.bicep' = {
  name: 'apps'
  params: {
    acrSkuName: acrSkuName
    apiCorsOrigins: apiCorsOrigins
    apiImage: apiImage
    appMaxReplicas: appMaxReplicas
    appMinReplicas: appMinReplicas
    applicationInsightsConnectionString: observability.outputs.applicationInsightsConnectionString
    cosmosAccountName: data.outputs.cosmosAccountName
    cosmosDatabaseName: data.outputs.cosmosDatabaseName
    cosmosEndpoint: data.outputs.cosmosEndpoint
    catalogPath: catalogPath
    foundryAccountName: foundry.outputs.name
    foundryEndpoint: foundry.outputs.endpoint
    foundryModelDeployment: foundry.outputs.modelDeploymentName
    location: location
    liveCatalogEnabled: liveCatalogEnabled
    manageRoleAssignments: manageRoleAssignments
    maxRequestBytes: maxRequestBytes
    maxSseConnections: maxSseConnections
    namePrefix: namePrefix
    rateLimitRequests: rateLimitRequests
    rateLimitWindowSeconds: rateLimitWindowSeconds
    webImage: webImage
  }
}

output apiUrl string = apps.outputs.apiUrl
output webUrl string = apps.outputs.webUrl
output foundryEndpoint string = foundry.outputs.endpoint
output cosmosEndpoint string = data.outputs.cosmosEndpoint
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = apps.outputs.containerRegistryEndpoint
