param location string

@minLength(12)
@maxLength(20)
param namePrefix string
@minValue(3600)
param planTtlSeconds int

var keyVaultName = '${namePrefix}-${take(uniqueString(subscription().id, resourceGroup().id, namePrefix, 'key-vault'), 6)}-kv'
var cosmosAccountName = '${namePrefix}-${take(uniqueString(subscription().id, resourceGroup().id, namePrefix, 'cosmos'), 6)}-cosmos'

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  properties: {
    enableRbacAuthorization: true
    enableSoftDelete: true
    sku: {
      family: 'A'
      name: 'standard'
    }
    tenantId: subscription().tenantId
  }
}

resource cosmosAccount 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' = {
  name: cosmosAccountName
  location: location
  kind: 'GlobalDocumentDB'
  properties: {
    databaseAccountOfferType: 'Standard'
    locations: [
      {
        locationName: location
        failoverPriority: 0
      }
    ]
    capabilities: [
      {
        name: 'EnableServerless'
      }
    ]
  }
}

resource mapsAccount 'Microsoft.Maps/accounts@2023-06-01' = {
  name: '${namePrefix}-maps'
  location: 'global'
  kind: 'Gen2'
  sku: {
    name: 'G2'
  }
}

resource cosmosDatabase 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: cosmosAccount
  name: 'concierge'
  properties: {
    resource: {
      id: 'concierge'
    }
  }
}

resource plansContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = {
  parent: cosmosDatabase
  name: 'plans'
  properties: {
    resource: {
      id: 'plans'
      partitionKey: {
        paths: [
          '/planId'
        ]
        kind: 'Hash'
      }
      defaultTtl: planTtlSeconds
    }
  }
}

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: toLower(replace('${namePrefix}store', '-', ''))
  location: location
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
  }
}

output cosmosEndpoint string = cosmosAccount.properties.documentEndpoint
output cosmosAccountName string = cosmosAccount.name
output cosmosDatabaseName string = cosmosDatabase.name
output keyVaultName string = keyVault.name
output keyVaultUri string = keyVault.properties.vaultUri
output mapsAccountName string = mapsAccount.name
output storageAccountName string = storageAccount.name
