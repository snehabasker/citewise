// citewise: one resource group, identity-based end to end (local auth disabled where possible).
//   Azure AI Search  ·  Foundry resource + project (chat, embeddings, agents, Prompt Shields)  ·  Storage (corpus + Functions)
//   Functions (Flex Consumption, nightly/on-demand index sync)  ·  Container Apps (API) + ACR
//   Log Analytics + Application Insights
targetScope = 'resourceGroup'

@description('Short prefix for resource names (lowercase letters/digits).')
@minLength(3)
@maxLength(10)
param prefix string = 'citewise'

param location string = resourceGroup().location

@description('Object id of the person deploying (az ad signed-in-user show --query id -o tsv); gets data-plane roles so `citewise sync-azure` and `eval --search azure` work from a laptop.')
param deployerPrincipalId string

@allowed(['free', 'basic'])
param searchSku string = 'free'

@description('Semantic ranker plan. Not available on the free search tier.')
@allowed(['disabled', 'free'])
param semanticSearch string = 'disabled'

@description('DataZoneStandard keeps prompts and completions processed inside the EU data zone (GDPR); GlobalStandard has the most quota.')
@allowed(['DataZoneStandard', 'GlobalStandard', 'Standard'])
param chatSku string = 'DataZoneStandard'

@description('Lexical answerability gate for the Azure (hybrid + LLM) pipeline; 0.3 was chosen on the dev split (docs/eval.md).')
param minCoverage string = '0.3'

@description('Answer backend: azure = v1 fixed pipeline; foundry = hosted Foundry agent; agentframework = Agent Framework in the API container.')
@allowed(['azure', 'foundry', 'agentframework'])
param llmBackend string = 'foundry'

@description('Screen questions and retrieved sources with Content Safety Prompt Shields.')
param promptShields bool = true

param chatModel string = 'gpt-4.1-mini'
param chatModelVersion string = '2025-04-14'
@description('Embedding deployment SKU. Sweden Central offers text-embedding-3-small only as DataZoneStandard or GlobalStandard (no regional Standard).')
@allowed(['DataZoneStandard', 'GlobalStandard', 'Standard'])
param embedSku string = 'DataZoneStandard'

param embedModel string = 'text-embedding-3-small'
param embedModelVersion string = '1'

@description('Deployment capacity in thousands of tokens per minute.')
param chatCapacity int = 100
param embedCapacity int = 20

@description('API container image. Leave the default for the first deploy, then push to ACR and redeploy.')
param apiImage string = 'mcr.microsoft.com/k8se/quickstart:latest'

var suffix = uniqueString(resourceGroup().id)
var names = {
  identity: '${prefix}-id'
  logs: '${prefix}-logs'
  insights: '${prefix}-ai'
  search: '${prefix}-search-${suffix}'
  openai: '${prefix}-oai-${suffix}'
  project: '${prefix}-project'
  storage: take('${prefix}st${suffix}', 24)
  registry: take('${prefix}acr${suffix}', 50)
  plan: '${prefix}-plan'
  func: '${prefix}-func-${suffix}'
  env: '${prefix}-env'
  api: '${prefix}-api'
}

// Built-in role definition ids
var roles = {
  searchIndexDataContributor: '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
  searchIndexDataReader: '1407120a-92aa-4202-b7e9-c0e197c71c8f'
  searchServiceContributor: '7ca78c08-252a-4471-8644-bb5ff32d4ba0'
  openAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  blobDataOwner: 'b7e6dc6d-f1e8-4753-8033-0f276bb0955b'
  blobDataContributor: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
  queueDataContributor: '974c5e8b-45b9-4653-ba55-5f855dd0fb88'
  tableDataContributor: '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3'
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  monitoringMetricsPublisher: '3913510d-42f4-4e42-8a64-420c390055eb'
  azureAiUser: '53ca6127-db72-4b80-b1b0-d745d6d5456d'
  cognitiveServicesUser: 'a97b65f3-24c7-4388-baec-2e87135dc908'
}

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: names.identity
  location: location
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: names.logs
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: names.insights
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
    DisableLocalAuth: true
  }
}

resource search 'Microsoft.Search/searchServices@2023-11-01' = {
  name: names.search
  location: location
  sku: { name: searchSku }
  properties: {
    replicaCount: 1
    partitionCount: 1
    disableLocalAuth: true
    semanticSearch: searchSku == 'free' ? null : semanticSearch
  }
}

// Foundry resource. Was kind 'OpenAI' until v2; upgraded in place (same endpoint, same
// deployments) so it can hold a Foundry project, hosted agents, evaluations and Content
// Safety (Prompt Shields). See docs/adr/0003-foundry-upgrade-and-agent-frameworks.md.
resource openai 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: names.openai
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: names.openai
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
    allowProjectManagement: true
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: openai
  name: names.project
  location: location
  identity: { type: 'SystemAssigned' }
  // One operation at a time on the account: a project created while the deployments are
  // being updated fails with RequestConflict (seen on the first v2 deploy).
  dependsOn: [embedDeployment]
  properties: {
    displayName: 'citewise'
    description: 'Grounded policy Q&A: hosted agent, evaluations, tracing'
  }
}

resource chatDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: openai
  name: chatModel
  sku: { name: chatSku, capacity: chatCapacity }
  properties: {
    model: { format: 'OpenAI', name: chatModel, version: chatModelVersion }
  }
}

// Deployments on one account must be created one at a time.
resource embedDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: openai
  name: embedModel
  dependsOn: [chatDeployment]
  sku: { name: embedSku, capacity: embedCapacity }
  properties: {
    model: { format: 'OpenAI', name: embedModel, version: embedModelVersion }
  }
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: names.storage
  location: location
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
}

resource corpusContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'corpus'
}

resource deploymentContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'function-releases'
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: names.registry
  location: location
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

// ---- role assignments: the app identity -------------------------------------------------
resource idSearchData 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: search
  name: guid(search.id, identity.id, roles.searchIndexDataContributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchIndexDataContributor)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource idSearchService 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: search
  name: guid(search.id, identity.id, roles.searchServiceContributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchServiceContributor)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource idOpenAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: openai
  name: guid(openai.id, identity.id, roles.openAiUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.openAiUser)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource idStorage 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in [roles.blobDataOwner, roles.queueDataContributor, roles.tableDataContributor]: {
    scope: storage
    name: guid(storage.id, identity.id, role)
    properties: {
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
      principalId: identity.properties.principalId
      principalType: 'ServicePrincipal'
    }
  }
]

// Foundry agents (Azure AI User) and Content Safety / Prompt Shields (Cognitive Services User).
resource idFoundry 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in [roles.azureAiUser, roles.cognitiveServicesUser]: {
    scope: openai
    name: guid(openai.id, identity.id, role)
    properties: {
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
      principalId: identity.properties.principalId
      principalType: 'ServicePrincipal'
    }
  }
]

resource idAcr 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: registry
  name: guid(registry.id, identity.id, roles.acrPull)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.acrPull)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource idInsights 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: insights
  name: guid(insights.id, identity.id, roles.monitoringMetricsPublisher)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.monitoringMetricsPublisher)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// ---- role assignments: the deployer (laptop: sync, eval, upload corpus) ------------------
resource meSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in [roles.searchIndexDataContributor, roles.searchServiceContributor]: {
    scope: search
    name: guid(search.id, deployerPrincipalId, role)
    properties: {
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
      principalId: deployerPrincipalId
      principalType: 'User'
    }
  }
]

resource meOpenAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: openai
  name: guid(openai.id, deployerPrincipalId, roles.openAiUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.openAiUser)
    principalId: deployerPrincipalId
    principalType: 'User'
  }
}

resource meFoundry 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in [roles.azureAiUser, roles.cognitiveServicesUser]: {
    scope: openai
    name: guid(openai.id, deployerPrincipalId, role)
    properties: {
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
      principalId: deployerPrincipalId
      principalType: 'User'
    }
  }
]

resource meBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage
  name: guid(storage.id, deployerPrincipalId, roles.blobDataContributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.blobDataContributor)
    principalId: deployerPrincipalId
    principalType: 'User'
  }
}

// ---- shared app settings -----------------------------------------------------------------
var projectEndpoint = 'https://${names.openai}.services.ai.azure.com/api/projects/${project.name}'
var contentSafetyEndpoint = 'https://${names.openai}.cognitiveservices.azure.com/'
var appEnv = [
  { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
  { name: 'CITEWISE_SEARCH', value: 'azure' }
  { name: 'CITEWISE_LLM', value: llmBackend }
  { name: 'CITEWISE_PROMPT_SHIELDS', value: promptShields ? '1' : '0' }
  { name: 'CITEWISE_MIN_COVERAGE', value: minCoverage }
  { name: 'AZURE_SEARCH_ENDPOINT', value: 'https://${search.name}.search.windows.net' }
  { name: 'AZURE_SEARCH_INDEX', value: 'citewise-chunks' }
  { name: 'AZURE_SEARCH_SEMANTIC', value: (searchSku != 'free' && semanticSearch != 'disabled') ? '1' : '0' }
  { name: 'AZURE_OPENAI_ENDPOINT', value: openai.properties.endpoint }
  { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: chatDeployment.name }
  { name: 'AZURE_OPENAI_EMBED_DEPLOYMENT', value: embedDeployment.name }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: projectEndpoint }
  { name: 'CONTENT_SAFETY_ENDPOINT', value: contentSafetyEndpoint }
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: insights.properties.ConnectionString }
  { name: 'APPLICATIONINSIGHTS_AUTHENTICATION_STRING', value: 'ClientId=${identity.properties.clientId};Authorization=AAD' }
]

// ---- Functions: Flex Consumption ---------------------------------------------------------
resource plan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: names.plan
  location: location
  kind: 'functionapp'
  sku: { tier: 'FlexConsumption', name: 'FC1' }
  properties: { reserved: true }
}

resource func 'Microsoft.Web/sites@2024-04-01' = {
  name: names.func
  location: location
  kind: 'functionapp,linux'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${storage.properties.primaryEndpoints.blob}${deploymentContainer.name}'
          authentication: {
            type: 'UserAssignedIdentity'
            userAssignedIdentityResourceId: identity.id
          }
        }
      }
      scaleAndConcurrency: { maximumInstanceCount: 40, instanceMemoryMB: 2048 }
      runtime: { name: 'python', version: '3.11' }
    }
    siteConfig: {
      minTlsVersion: '1.2'
      appSettings: concat(appEnv, [
        { name: 'AzureWebJobsStorage__accountName', value: storage.name }
        { name: 'AzureWebJobsStorage__credential', value: 'managedidentity' }
        { name: 'AzureWebJobsStorage__clientId', value: identity.properties.clientId }
        { name: 'CORPUS_ACCOUNT_URL', value: storage.properties.primaryEndpoints.blob }
        { name: 'CORPUS_CONTAINER', value: corpusContainer.name }
      ])
    }
  }
  dependsOn: [idStorage]
}

// ---- Container Apps: the API -------------------------------------------------------------
resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: names.env
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

var usesAcr = startsWith(apiImage, registry.properties.loginServer)

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: names.api
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: { external: true, targetPort: usesAcr ? 8000 : 80, transport: 'auto' }
      registries: usesAcr ? [{ server: registry.properties.loginServer, identity: identity.id }] : []
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: appEnv
          probes: usesAcr ? [
            { type: 'Liveness', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 30 }
          ] : []
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 2 }
    }
  }
  dependsOn: [idAcr, idSearchData, idOpenAi, idFoundry]
}

output searchEndpoint string = 'https://${search.name}.search.windows.net'
output openaiEndpoint string = openai.properties.endpoint
output projectEndpoint string = projectEndpoint
output contentSafetyEndpoint string = contentSafetyEndpoint
output chatDeployment string = chatDeployment.name
output embedDeployment string = embedDeployment.name
output storageBlobEndpoint string = storage.properties.primaryEndpoints.blob
output registryLoginServer string = registry.properties.loginServer
output functionAppName string = func.name
output apiUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
