using './main.bicep'

param environmentName = 'prod'
param location = 'japaneast'
param acrSkuName = 'Standard'
param appMinReplicas = 1
param appMaxReplicas = 10
param logsRetentionDays = 90
param planTtlSeconds = 2592000
param liveCatalogEnabled = true
