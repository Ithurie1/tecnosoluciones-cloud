// =============================================================================
// TecnoSoluciones Global - Infraestructura como código (Azure Bicep)
// Despliega TODA la solución en un grupo de recursos:
//   App Service (Linux, Python) + PostgreSQL Flexible Server + Storage (Blob)
//   + Key Vault + Log Analytics + Application Insights + alertas
// Uso:
//   az deployment group create -g rg-tecnosoluciones -f infra/main.bicep \
//      -p infra/main.parameters.json -p pgAdminPassword='<segura>' demoPassword='<segura>'
// =============================================================================

@description('Región. Por defecto la del grupo de recursos.')
param location string = resourceGroup().location

@description('Prefijo corto para nombrar recursos (solo minúsculas y números).')
@maxLength(10)
param prefix string = 'tecnosol'

@description('Plan de App Service. B1 = 1 vCPU / 1.75 GB. F1 es gratuito pero con límite de CPU diario.')
@allowed(['F1', 'B1', 'B2', 'S1'])
param appServiceSku string = 'B1'

@description('Usuario administrador de PostgreSQL.')
param pgAdminLogin string = 'tsadmin'

@secure()
@description('Contraseña del administrador de PostgreSQL (mín. 8 caracteres, mayúsc., minúsc., número).')
param pgAdminPassword string

@secure()
@description('Contraseña de los usuarios demo de la aplicación (admin, gerente, vendedor).')
param demoPassword string

@secure()
@description('Llave de sesión de Flask. Se genera sola en cada despliegue nuevo.')
param flaskSecretKey string = newGuid()

@description('Correo que recibe las alertas.')
param alertEmail string

@description('Object ID de TU usuario en Entra ID (az ad signed-in-user show --query id -o tsv). Te da acceso a ver blobs y secretos.')
param userObjectId string = ''

var suffix = uniqueString(resourceGroup().id)
var names = {
  plan: 'plan-${prefix}-${suffix}'
  web: 'app-${prefix}-${suffix}'
  pg: 'psql-${prefix}-${suffix}'
  st: take('st${prefix}${suffix}', 24)
  kv: take('kv-${prefix}-${suffix}', 24)
  law: 'log-${prefix}-${suffix}'
  ai: 'appi-${prefix}-${suffix}'
  ag: 'ag-${prefix}'
}
var tags = {
  proyecto: 'TecnoSoluciones Global'
  ambiente: 'prototipo-academico'
  materia: 'Servicios en la Nube'
}
var dbName = 'tecnosoluciones'

// IDs de roles integrados de Azure (RBAC)
var roleBlobContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe' // Storage Blob Data Contributor
var roleKvSecretsUser = '4633458b-17de-408a-b874-0445c86b69e6' // Key Vault Secrets User
var roleKvSecretsOfficer = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7' // Key Vault Secrets Officer

// ----------------------------------------------------------- Monitoreo
resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: names.law
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: 1 } // tope diario para controlar costos
  }
}

resource appi 'Microsoft.Insights/components@2020-02-02' = {
  name: names.ai
  location: location
  kind: 'web'
  tags: tags
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: law.id
  }
}

// ----------------------------------------------------------- Almacenamiento
resource st 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: names.st
  location: location
  tags: tags
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    accessTier: 'Hot'
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false // nada es público
    allowSharedKeyAccess: false // sin llaves: solo identidades de Entra ID (RBAC)
    defaultToOAuthAuthentication: true
    encryption: {
      keySource: 'Microsoft.Storage'
      services: { blob: { enabled: true } }
    }
  }
}

resource blobSvc 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: st
  name: 'default'
  properties: {
    deleteRetentionPolicy: { enabled: true, days: 7 } // eliminación temporal
    containerDeleteRetentionPolicy: { enabled: true, days: 7 }
    isVersioningEnabled: true
  }
}

resource cImages 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobSvc
  name: 'productos'
  properties: { publicAccess: 'None' }
}

resource cBackups 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobSvc
  name: 'respaldos'
  properties: { publicAccess: 'None' }
}

// Ciclo de vida: respaldos lógicos pasan a Cool a los 7 días y se borran a los 30 (retención)
resource lifecycle 'Microsoft.Storage/storageAccounts/managementPolicies@2023-05-01' = {
  parent: st
  name: 'default'
  properties: {
    policy: {
      rules: [
        {
          name: 'retencion-respaldos'
          enabled: true
          type: 'Lifecycle'
          definition: {
            filters: { blobTypes: ['blockBlob'], prefixMatch: ['respaldos/'] }
            actions: {
              baseBlob: {
                tierToCool: { daysAfterModificationGreaterThan: 7 }
                delete: { daysAfterModificationGreaterThan: 30 }
              }
            }
          }
        }
      ]
    }
  }
}

// ----------------------------------------------------------- Base de datos
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: names.pg
  location: location
  tags: tags
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: pgAdminLogin
    administratorLoginPassword: pgAdminPassword
    storage: { storageSizeGB: 32, autoGrow: 'Disabled' }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    network: { publicNetworkAccess: 'Enabled' }
    authConfig: { passwordAuth: 'Enabled', activeDirectoryAuth: 'Disabled' }
  }
}

resource pgDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: pg
  name: dbName
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}

// Solo servicios de Azure pueden conectarse (0.0.0.0 es la regla especial de Azure).
// Limitación documentada: con VNet + Private Endpoint quedaría completamente privado.
resource pgFw 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: pg
  name: 'AllowAzureServices'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
}

// ----------------------------------------------------------- Secretos
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: names.kv
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
  }
}

resource secDb 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'DATABASE-URL'
  properties: {
    value: 'postgresql://${pgAdminLogin}:${uriComponent(pgAdminPassword)}@${pg.properties.fullyQualifiedDomainName}:5432/${dbName}?sslmode=require'
  }
}

resource secFlask 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'FLASK-SECRET-KEY'
  properties: { value: flaskSecretKey }
}

resource secDemo 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'DEMO-PASSWORD'
  properties: { value: demoPassword }
}

// ----------------------------------------------------------- Cómputo
resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: names.plan
  location: location
  tags: tags
  kind: 'linux'
  sku: { name: appServiceSku }
  properties: { reserved: true }
}

var kvRef = 'https://${names.kv}${environment().suffixes.keyvaultDns}/secrets'

resource web 'Microsoft.Web/sites@2023-12-01' = {
  name: names.web
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' } // identidad administrada: sin credenciales en el código
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    clientAffinityEnabled: false
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      appCommandLine: 'bash startup.sh'
      alwaysOn: appServiceSku != 'F1'
      healthCheckPath: '/health'
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      http20Enabled: true
      appSettings: [
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
        { name: 'FLASK_ENV_AZURE', value: '1' }
        { name: 'DATABASE_URL', value: '@Microsoft.KeyVault(SecretUri=${kvRef}/DATABASE-URL/)' }
        { name: 'SECRET_KEY', value: '@Microsoft.KeyVault(SecretUri=${kvRef}/FLASK-SECRET-KEY/)' }
        { name: 'SEED_PASSWORD_ADMIN', value: '@Microsoft.KeyVault(SecretUri=${kvRef}/DEMO-PASSWORD/)' }
        { name: 'SEED_PASSWORD_GERENTE', value: '@Microsoft.KeyVault(SecretUri=${kvRef}/DEMO-PASSWORD/)' }
        { name: 'SEED_PASSWORD_VENDEDOR', value: '@Microsoft.KeyVault(SecretUri=${kvRef}/DEMO-PASSWORD/)' }
        { name: 'AZURE_STORAGE_ACCOUNT', value: st.name }
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appi.properties.ConnectionString }
        { name: 'WEBSITE_HEALTHCHECK_MAXPINGFAILURES', value: '5' }
      ]
    }
  }
}

// Permite descargar el "perfil de publicación" que usa GitHub Actions.
// (En una empresa se usaría OIDC con una entidad de servicio; ver informe, sección DevOps.)
resource scmCreds 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: web
  name: 'scm'
  properties: { allow: true }
}

resource ftpCreds 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: web
  name: 'ftp'
  properties: { allow: false }
}

// ----------------------------------------------------------- RBAC (mínimo privilegio)
resource raWebBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: st
  name: guid(st.id, web.id, roleBlobContributor)
  properties: {
    principalId: web.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBlobContributor)
  }
}

resource raWebKv 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: kv
  name: guid(kv.id, web.id, roleKvSecretsUser)
  properties: {
    principalId: web.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsUser)
  }
}

resource raUserBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(userObjectId)) {
  scope: st
  name: guid(st.id, userObjectId, roleBlobContributor)
  properties: {
    principalId: userObjectId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBlobContributor)
  }
}

resource raUserKv 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(userObjectId)) {
  scope: kv
  name: guid(kv.id, userObjectId, roleKvSecretsOfficer)
  properties: {
    principalId: userObjectId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsOfficer)
  }
}

// ----------------------------------------------------------- Registros (auditoría)
resource diagWeb 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: web
  name: 'to-log-analytics'
  properties: {
    workspaceId: law.id
    logs: [
      { category: 'AppServiceHTTPLogs', enabled: true }
      { category: 'AppServiceConsoleLogs', enabled: true }
      { category: 'AppServiceAppLogs', enabled: true }
      { category: 'AppServicePlatformLogs', enabled: true }
    ]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

resource diagKv 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: kv
  name: 'to-log-analytics'
  properties: {
    workspaceId: law.id
    logs: [{ categoryGroup: 'audit', enabled: true }]
  }
}

resource diagBlob 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: blobSvc
  name: 'to-log-analytics'
  properties: {
    workspaceId: law.id
    logs: [
      { category: 'StorageWrite', enabled: true }
      { category: 'StorageDelete', enabled: true }
    ]
  }
}

resource diagPg 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: pg
  name: 'to-log-analytics'
  properties: {
    workspaceId: law.id
    logs: [{ category: 'PostgreSQLLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

// ----------------------------------------------------------- Alertas
resource ag 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: names.ag
  location: 'global'
  tags: tags
  properties: {
    groupShortName: 'tsalertas'
    enabled: true
    emailReceivers: [
      { name: 'responsable-ti', emailAddress: alertEmail, useCommonAlertSchema: true }
    ]
  }
}

resource alert5xx 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alerta-errores-http5xx'
  location: 'global'
  tags: tags
  properties: {
    description: 'Más de 5 errores HTTP 5xx en 5 minutos'
    severity: 1
    enabled: true
    scopes: [web.id]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'http5xx'
          metricName: 'Http5xx'
          operator: 'GreaterThan'
          threshold: 5
          timeAggregation: 'Total'
        }
      ]
    }
    actions: [{ actionGroupId: ag.id }]
  }
}

resource alertLatency 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alerta-latencia-alta'
  location: 'global'
  tags: tags
  properties: {
    description: 'Tiempo de respuesta promedio mayor a 2 segundos'
    severity: 2
    enabled: true
    scopes: [web.id]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'latencia'
          metricName: 'HttpResponseTime'
          operator: 'GreaterThan'
          threshold: 2
          timeAggregation: 'Average'
        }
      ]
    }
    actions: [{ actionGroupId: ag.id }]
  }
}

resource alertCpu 'Microsoft.Insights/metricAlerts@2018-03-01' = if (appServiceSku != 'F1') {
  name: 'alerta-cpu-plan'
  location: 'global'
  tags: tags
  properties: {
    description: 'CPU del plan de App Service mayor a 80%'
    severity: 2
    enabled: true
    scopes: [plan.id]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'cpu'
          metricName: 'CpuPercentage'
          operator: 'GreaterThan'
          threshold: 80
          timeAggregation: 'Average'
        }
      ]
    }
    actions: [{ actionGroupId: ag.id }]
  }
}

resource alertPgCpu 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alerta-cpu-postgresql'
  location: 'global'
  tags: tags
  properties: {
    description: 'CPU de PostgreSQL mayor a 80%'
    severity: 2
    enabled: true
    scopes: [pg.id]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'pgcpu'
          metricName: 'cpu_percent'
          operator: 'GreaterThan'
          threshold: 80
          timeAggregation: 'Average'
        }
      ]
    }
    actions: [{ actionGroupId: ag.id }]
  }
}

// ----------------------------------------------------------- Salidas
output webAppName string = web.name
output webAppUrl string = 'https://${web.properties.defaultHostName}'
output postgresServer string = pg.properties.fullyQualifiedDomainName
output storageAccount string = st.name
output keyVault string = kv.name
output logAnalytics string = law.name
