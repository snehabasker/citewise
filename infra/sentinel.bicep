// Microsoft Sentinel on the app's Log Analytics workspace: AI-app security monitoring.
// The app writes security events (prompt_attack, document_attack, shield_error, ...) to
// App Insights -> AppTraces; these scheduled analytics rules turn them into incidents.
// Deploy after main.bicep:  az deployment group create -g rg-citewise -f infra/sentinel.bicep
targetScope = 'resourceGroup'

param workspaceName string = 'citewise-logs'

@description('How often the rules run, and how far back they look.')
param queryFrequency string = 'PT5M'
param queryPeriod string = 'PT1H'

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: workspaceName
}

resource sentinel 'Microsoft.SecurityInsights/onboardingStates@2024-03-01' = {
  scope: workspace
  name: 'default'
  properties: {}
}

var rules = [
  {
    id: 'citewise-prompt-attack-burst'
    displayName: 'citewise: repeated prompt-injection attempts from one caller'
    description: 'Three or more questions blocked by Azure AI Content Safety Prompt Shields (user prompt attack) from the same caller within the lookback window.'
    severity: 'Medium'
    query: loadTextContent('../sentinel/rules/prompt-attack-burst.kql')
    tactics: ['InitialAccess', 'DefenseEvasion']
    entityMappings: [
      { entityType: 'IP', fieldMappings: [{ identifier: 'Address', columnName: 'ClientIP' }] }
      { entityType: 'Account', fieldMappings: [{ identifier: 'FullName', columnName: 'ClientAccount' }] }
    ]
    groupBy: ['Ip', 'Account']
  }
  {
    id: 'citewise-poisoned-document'
    displayName: 'citewise: indirect prompt injection in a retrieved policy document'
    description: 'Prompt Shields flagged a retrieved policy chunk as a document attack. The source document needs review; the app flags it to users and keeps answering from validated citations only.'
    severity: 'High'
    query: loadTextContent('../sentinel/rules/poisoned-document.kql')
    tactics: ['Persistence', 'Impact']
    entityMappings: []
    groupBy: []
  }
  {
    id: 'citewise-shield-outage'
    displayName: 'citewise: Prompt Shields unavailable'
    description: 'Prompt Shields calls are failing. The app refuses (fails closed), so users get no answers and the control is not screening anything.'
    severity: 'Low'
    query: loadTextContent('../sentinel/rules/shield-outage.kql')
    tactics: ['DefenseEvasion']
    entityMappings: []
    groupBy: []
  }
]

resource alertRules 'Microsoft.SecurityInsights/alertRules@2024-03-01' = [
  for rule in rules: {
    scope: workspace
    name: guid(workspace.id, rule.id)
    kind: 'Scheduled'
    dependsOn: [sentinel]
    properties: {
      displayName: rule.displayName
      description: rule.description
      enabled: true
      severity: rule.severity
      query: rule.query
      queryFrequency: queryFrequency
      queryPeriod: queryPeriod
      triggerOperator: 'GreaterThan'
      triggerThreshold: 0
      suppressionEnabled: false
      suppressionDuration: 'PT1H'
      tactics: rule.tactics
      entityMappings: empty(rule.entityMappings) ? null : rule.entityMappings
      eventGroupingSettings: { aggregationKind: 'AlertPerResult' }
      incidentConfiguration: {
        createIncident: true
        groupingConfiguration: {
          enabled: !empty(rule.groupBy)
          reopenClosedIncident: false
          lookbackDuration: 'PT5H'
          matchingMethod: empty(rule.groupBy) ? 'AllEntities' : 'Selected'
          groupByEntities: empty(rule.groupBy) ? null : rule.groupBy
        }
      }
    }
  }
]

output sentinelRules array = [for (rule, i) in rules: alertRules[i].properties.displayName]
