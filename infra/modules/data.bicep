param location string

@minLength(12)
@maxLength(20)
param namePrefix string
@minValue(3600)
param planTtlSeconds int

var cosmosAccountName = '${namePrefix}-${take(uniqueString(subscription().id, resourceGroup().id, namePrefix, 'cosmos'), 6)}-cosmos'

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

output cosmosEndpoint string = cosmosAccount.properties.documentEndpoint
output cosmosAccountName string = cosmosAccount.name
output cosmosDatabaseName string = cosmosDatabase.name
