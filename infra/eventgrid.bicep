// Event-driven index sync: Storage (corpus container) -> Event Grid system topic -> Function.
// Deploy after the Function code is published (the subscription validates that the
// `corpus_changed` function exists):
//   az deployment group create -g rg-citewise -f infra/eventgrid.bicep
targetScope = 'resourceGroup'

param prefix string = 'citewise'
param location string = resourceGroup().location
param corpusContainer string = 'corpus'

var suffix = uniqueString(resourceGroup().id)

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: take('${prefix}st${suffix}', 24)
}

resource func 'Microsoft.Web/sites@2024-04-01' existing = {
  name: '${prefix}-func-${suffix}'
}

resource topic 'Microsoft.EventGrid/systemTopics@2024-06-01-preview' = {
  name: '${prefix}-storage-events'
  location: location
  properties: {
    source: storage.id
    topicType: 'Microsoft.Storage.StorageAccounts'
  }
}

resource toFunction 'Microsoft.EventGrid/systemTopics/eventSubscriptions@2024-06-01-preview' = {
  parent: topic
  name: 'corpus-to-index'
  properties: {
    destination: {
      endpointType: 'AzureFunction'
      properties: {
        resourceId: '${func.id}/functions/corpus_changed'
        maxEventsPerBatch: 1
        preferredBatchSizeInKilobytes: 64
      }
    }
    filter: {
      includedEventTypes: ['Microsoft.Storage.BlobCreated', 'Microsoft.Storage.BlobDeleted']
      subjectBeginsWith: '/blobServices/default/containers/${corpusContainer}/blobs/'
      subjectEndsWith: '.md'
    }
    eventDeliverySchema: 'EventGridSchema'
    retryPolicy: { maxDeliveryAttempts: 10, eventTimeToLiveInMinutes: 60 }
  }
}

output subscription string = toFunction.name
