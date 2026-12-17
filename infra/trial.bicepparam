// Parameters for the free-trial subscription (what actually deployed; see docs/deploy.md).
// $env:DEPLOYER_OBJECT_ID = az ad signed-in-user show --query id -o tsv
using 'main.bicep'

param deployerPrincipalId = readEnvironmentVariable('DEPLOYER_OBJECT_ID')
param chatSku = 'GlobalStandard'   // the trial has no DataZoneStandard quota for gpt-4.1-mini
param embedSku = 'DataZoneStandard'
param searchSku = 'free'
param minCoverage = '0.3'
param chatCapacity = 100        // thousand tokens/min; the trial allows 200 GlobalStandard
param apiImage = readEnvironmentVariable('CITEWISE_API_IMAGE', 'mcr.microsoft.com/k8se/quickstart:latest')
