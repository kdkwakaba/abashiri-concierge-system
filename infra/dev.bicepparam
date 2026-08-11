using './main.bicep'

param environmentName = 'dev'
param location = 'japaneast'
param acrSkuName = 'Basic'
param appMinReplicas = 0
param appMaxReplicas = 3
param logsRetentionDays = 30
param planTtlSeconds = 86400
param liveCatalogEnabled = true
param modelDeploymentCapacity = 3
