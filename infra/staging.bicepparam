using './main.bicep'

param environmentName = 'staging'
param location = 'japaneast'
param acrSkuName = 'Standard'
param appMinReplicas = 0
param appMaxReplicas = 3
param logsRetentionDays = 30
param planTtlSeconds = 604800
param liveCatalogEnabled = true
