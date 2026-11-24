# Guía de despliegue y captura de evidencias

Tiempo estimado: **3 a 4 horas** la primera vez (la mayor parte es esperar a que Azure cree los recursos).
Usa siempre **datos ficticios** y **nunca** pongas contraseñas en capturas, en el repositorio ni en el informe.

Cada vez que veas 📸 toma una captura y guárdala con el nombre indicado (ej. `E4-03-app-catalogo.png`).
El prefijo `E#` es el número de evidencia del manual. Al final hay una tabla con todas.

---

## 0. Preparación (20 min)

1. **Azure for Students**: entra a <https://azure.microsoft.com/free/students> con tu correo institucional y activa la suscripción (no pide tarjeta).
2. **MFA**: en <https://mysignins.microsoft.com/security-info> agrega Microsoft Authenticator.
   📸 `E7-01-mfa-activado.png` (oculta tu número de teléfono).
3. **GitHub**: crea una cuenta si no tienes y activa la verificación en dos pasos (Settings → Password and authentication).
4. Instala **Git** en tu computadora: <https://git-scm.com/downloads>.

## 1. Subir el código a GitHub (15 min)

1. En GitHub crea un repositorio **público** llamado `tecnosoluciones-cloud` **sin** README.
2. Descomprime el proyecto en tu computadora, abre una terminal en esa carpeta y ejecuta:

```bash
git init
git add .
git commit -m "Prototipo inicial TecnoSoluciones Global"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/tecnosoluciones-cloud.git
git push -u origin main
```

El primer *push* ejecuta el pipeline: la etapa de pruebas pasará y la de despliegue fallará porque Azure aún no existe. Es normal.

📸 `E6-01-repositorio.png` — página principal del repositorio con las carpetas `app`, `infra`, `tests`, `.github`.

## 2. Crear la infraestructura con Bicep (30–40 min)

Abre **Cloud Shell** en el portal de Azure (icono `>_` arriba a la derecha) y elige **Bash**.

```bash
# 2.1 Registrar proveedores (solo la primera vez; tarda unos minutos)
for p in Microsoft.Web Microsoft.DBforPostgreSQL Microsoft.KeyVault Microsoft.Storage \
         Microsoft.OperationalInsights Microsoft.Insights Microsoft.AlertsManagement; do
  az provider register --namespace $p; done

# 2.2 Variables (cambia la región si da error de política, ver nota abajo)
RG=rg-tecnosoluciones
LOC=southcentralus
az group create -n $RG -l $LOC --tags proyecto="TecnoSoluciones Global"

# 2.3 Clonar el repositorio
git clone https://github.com/TU_USUARIO/tecnosoluciones-cloud.git && cd tecnosoluciones-cloud

# 2.4 Editar el correo de alertas
sed -i 's/TU_CORREO@itleon.edu.mx/tucorreo@dominio.com/' infra/main.parameters.json

# 2.5 Desplegar (te pedirá las dos contraseñas; NO las escribas en la línea de comandos)
read -s -p "Contraseña PostgreSQL: " PGPASS; echo
read -s -p "Contraseña usuarios demo: " DEMOPASS; echo
ME=$(az ad signed-in-user show --query id -o tsv)

az deployment group create -g $RG -n despliegue-inicial \
  -f infra/main.bicep -p infra/main.parameters.json \
  -p pgAdminPassword="$PGPASS" demoPassword="$DEMOPASS" userObjectId="$ME" \
  --query properties.outputs -o table
```

Contraseñas: mínimo 12 caracteres con mayúsculas, minúsculas y números. Anota la de los usuarios demo en un lugar seguro: la usarás para entrar a la app.

> **Si sale `RequestDisallowedByPolicy` o "location is not available"**: las cuentas de estudiante sólo permiten ciertas regiones. El mensaje de error lista las permitidas; borra el grupo (`az group delete -n $RG -y`), cambia `LOC` (prueba `centralus`, `eastus2`, `westus2` o `mexicocentral`) y repite desde 2.2.

📸 `E4-01-despliegue-bicep.png` — salida con `webAppName`, `webAppUrl`, etc.
📸 `E4-02-grupo-recursos.png` — Portal → Grupos de recursos → `rg-tecnosoluciones` (lista de recursos).

Guarda el nombre de la app:

```bash
APP=$(az deployment group show -g $RG -n despliegue-inicial --query properties.outputs.webAppName.value -o tsv)
echo $APP
```

## 3. Conectar GitHub Actions con Azure (10 min)

```bash
az webapp deployment list-publishing-profiles -g $RG -n $APP --xml
```

1. Copia **todo** el XML que imprime.
2. En GitHub: **Settings → Secrets and variables → Actions**
   - Pestaña *Secrets* → **New repository secret**: nombre `AZURE_WEBAPP_PUBLISH_PROFILE`, valor = el XML.
   - Pestaña *Variables* → **New repository variable**: nombre `AZURE_WEBAPP_NAME`, valor = el nombre de `$APP`.
3. Pestaña **Actions** → workflow **CI-CD** → **Run workflow** (o haz cualquier commit).

Cuando termine en verde, reinicia la app para que lea los secretos de Key Vault:

```bash
az webapp restart -g $RG -n $APP
```

📸 `E6-02-secret-y-variable.png` — lista de secrets/variables (GitHub muestra el nombre, nunca el valor).
📸 `E6-03-pipeline-verde.png` — ejecución con las etapas *Construcción y pruebas* y *Despliegue* en verde.
📸 `E6-04-pruebas-pytest.png` — abre el paso "Pruebas automatizadas" y captura los 18 `PASSED`.
📸 `E6-05-smoke-test.png` — paso "Verificación post-despliegue" con "Despliegue verificado".

## 4. Probar la aplicación (20 min)

Abre `https://<APP>.azurewebsites.net` (fíjate en el candado HTTPS).

Usuarios (todos con la contraseña demo): `admin`, `gerente.leon`, `gerente.gdl`, `vendedor.leon`.

| Captura | Qué hacer |
|---|---|
| 📸 `E4-03-login-https.png` | Pantalla de login con la URL y el candado visibles |
| 📸 `E4-04-catalogo.png` | Entrar como `vendedor.leon`, buscar "SSD" |
| 📸 `E4-05-inventario.png` | Inventario de Matriz León |
| 📸 `E4-06-pedido-nuevo.png` | Registrar un pedido de 2 piezas y ver el mensaje "Pedido #… registrado" |
| 📸 `E4-07-inventario-descontado.png` | Volver a inventario y ver que bajó la existencia |
| 📸 `E7-02-permiso-denegado.png` | Como `gerente.leon` intenta editar inventario de Guadalajara → error 403 |
| 📸 `E4-08-imagen-blob.png` | Como `admin`, sube una imagen a un producto |
| 📸 `E4-09-contenedor-blob.png` | Portal → Storage account → Contenedores → `productos` (se ve el archivo) |
| 📸 `E4-10-health.png` | Abre `/health` → `"database":"ok","storage":"azure-blob"` |
| 📸 `E7-03-auditoria-app.png` | Como `admin` abre **Auditoría** (logins, pedido, acceso denegado) |
| 📸 `E4-11-api-json.png` | Con sesión iniciada abre `/api/inventario/TS-0001` |

## 5. Monitoreo y alertas (30 min)

1. Portal → Application Insights `appi-…` → **Live metrics**. Navega en la app y captura el tráfico.
   📸 `E5-01-live-metrics.png`
2. App Service → **Métricas**: agrega *Requests*, *Response Time*, *Http 5xx* y *CPU Time* en un gráfico; **Anclar al panel**.
   📸 `E5-02-metricas-app.png`
3. PostgreSQL → **Métricas**: *CPU percent* y *Storage percent*.
   📸 `E5-03-metricas-postgres.png`
4. Monitor → **Alertas → Reglas de alerta**: se ven las 4 reglas creadas por Bicep.
   📸 `E5-04-reglas-alerta.png`
5. Monitor → **Grupos de acciones** → `ag-tecnosol` → **Probar** → tipo "Metric alert". Te llega un correo.
   📸 `E5-05-correo-alerta.png`
6. Log Analytics `log-…` → **Registros** → pega y ejecuta (captura cada resultado):

```kusto
// Solicitudes por código de estado cada 5 minutos
AppServiceHTTPLogs
| summarize solicitudes = count() by ScStatus, bin(TimeGenerated, 5m)
| render timechart
```
📸 `E5-06-kql-estados.png`

```kusto
// Latencia promedio y percentil 95 (ms)
AppServiceHTTPLogs
| summarize promedio = avg(TimeTaken), p95 = percentile(TimeTaken, 95) by bin(TimeGenerated, 1m)
| render timechart
```
📸 `E5-07-kql-latencia.png`

## 6. Seguridad (30 min)

| Captura | Dónde |
|---|---|
| 📸 `E7-04-identidad-administrada.png` | App Service → **Identidad** → Asignado por el sistema: *Activado* |
| 📸 `E7-05-rbac-storage.png` | Storage → **Control de acceso (IAM)** → Asignaciones de roles (la app tiene *Storage Blob Data Contributor*) |
| 📸 `E7-06-rbac-keyvault.png` | Key Vault → IAM → la app tiene *Key Vault Secrets User* |
| 📸 `E7-07-keyvault-secretos.png` | Key Vault → Secretos (solo nombres) |
| 📸 `E7-08-appsettings-kv.png` | App Service → **Variables de entorno**: `DATABASE_URL` con ✔ verde "Referencia de Key Vault" (no muestres valores) |
| 📸 `E7-09-https-tls.png` | App Service → **Configuración**: *Solo HTTPS* = Activado, TLS mínimo 1.2, FTP deshabilitado |
| 📸 `E7-10-storage-config.png` | Storage → **Configuración**: acceso anónimo deshabilitado, clave de acceso compartida deshabilitada, TLS 1.2 |
| 📸 `E7-11-storage-proteccion.png` | Storage → **Protección de datos**: eliminación temporal y versiones activas |
| 📸 `E7-12-postgres-red.png` | PostgreSQL → **Redes**: solo regla *AllowAzureServices* |
| 📸 `E7-13-registro-actividad.png` | Grupo de recursos → **Registro de actividad** (quién creó qué) |

Consulta de auditoría en Log Analytics:

```kusto
// Eventos de auditoría de la aplicación (logins, pedidos, accesos denegados)
AppServiceConsoleLogs
| where ResultDescription has "AUDIT"
| project TimeGenerated, ResultDescription
| order by TimeGenerated desc
```
📸 `E7-14-kql-auditoria.png`

```kusto
// Accesos a secretos de Key Vault
AzureDiagnostics
| where ResourceProvider == "MICROSOFT.KEYVAULT"
| project TimeGenerated, OperationName, ResultType, CallerIPAddress
```
📸 `E7-15-kql-keyvault.png`

## 7. Respaldos (20 min)

1. **Respaldo automático**: PostgreSQL → **Copia de seguridad y restauración**: retención 7 días y punto de restauración más antiguo.
   📸 `E7-16-backups-postgres.png`
2. **Restauración (simulada)**: botón **Restaurar** → elige un punto en el tiempo → llega hasta la pantalla de revisión y **no** confirmes (crearía otro servidor con costo). Documéntalo como simulación.
   📸 `E7-17-restauracion-simulada.png`
3. **Respaldo lógico a Blob**: entra a la app como `admin` → **Auditoría** → **Generar respaldo ahora**.
   📸 `E7-18-respaldo-app.png` (mensaje "Respaldo generado") y 📸 `E7-19-respaldo-blob.png` (Portal → Storage → contenedor `respaldos` con el archivo JSON).
4. **Retención**: Storage → **Administración del ciclo de vida** → regla `retencion-respaldos` (Cool a 7 días, borrado a 30).
   📸 `E7-20-ciclo-de-vida.png`

## 8. Pruebas de carga y de falla (40 min)

**Carga controlada** (desde tu computadora):

```bash
pip install locust
# Windows PowerShell:  $env:LOCUST_USER="vendedor.leon"; $env:LOCUST_PASS="<demo>"
export LOCUST_USER=vendedor.leon LOCUST_PASS='<demo>'
locust -f scripts/locustfile.py --host https://<APP>.azurewebsites.net
```

En <http://localhost:8089>: 50 usuarios, tasa 5/s, durante 3 minutos. Luego 100 usuarios.

📸 `E8-01-locust-estadisticas.png` (pestaña *Statistics*), 📸 `E8-02-locust-graficas.png` (pestaña *Charts*),
📸 `E8-03-metricas-durante-carga.png` (App Service → Métricas en el mismo horario: CPU, tiempo de respuesta).
Anota: solicitudes/segundo, tiempo promedio, p95 y % de fallas. Van en el informe.

**Falla de componente no crítico** (almacenamiento de imágenes):

```bash
ST=$(az deployment group show -g $RG -n despliegue-inicial --query properties.outputs.storageAccount.value -o tsv)
az storage account update -g $RG -n $ST --public-network-access Disabled
```

Espera 1–2 min y prueba: el catálogo, inventario y pedidos **siguen funcionando**; subir una imagen falla.
📸 `E8-04-falla-storage.png` (catálogo funcionando) y 📸 `E8-05-falla-impacto.png` (error al subir imagen o en Application Insights → *Errores*).

Recuperación:

```bash
az storage account update -g $RG -n $ST --public-network-access Enabled
```
📸 `E8-06-recuperacion.png` (la subida de imagen vuelve a funcionar). Anota la hora de falla y de recuperación.

## 9. Estimación de costos (30 min)

En <https://azure.microsoft.com/pricing/calculator/> agrega, en **la misma región** que usaste:

| Servicio | Configuración |
|---|---|
| App Service | Linux, Básico B1, 1 instancia, 730 h |
| Azure Database for PostgreSQL | Servidor flexible, Burstable B1ms, 730 h, 32 GB, respaldo 32 GB LRS |
| Storage Accounts | Blob, Block Blob, LRS, Hot, 5 GB, 100 000 operaciones de escritura |
| Key Vault | Estándar, 10 000 operaciones |
| Log Analytics | 1 GB/día ingesta (≈30 GB/mes) — o el consumo real que veas |
| Application Insights | incluido en Log Analytics (basado en área de trabajo) |
| Bandwidth | 10 GB de salida |

Luego crea un **segundo escenario** "Producción" (P1v3 con 2 instancias, PostgreSQL General Purpose D2ds_v5 con alta disponibilidad).
Usa **Exportar** para bajar el Excel y guarda el **enlace compartido**.

📸 `E9-01-calculadora-prototipo.png`, 📸 `E9-02-calculadora-produccion.png`
📸 `E9-03-cost-management.png` — Portal → **Administración de costos → Análisis de costos** del grupo (lo gastado real).
📸 `E9-04-presupuesto.png` — Administración de costos → **Presupuestos** → crea uno de 20 USD con alertas al 50/80/100 %.
(Si tu tipo de suscripción no permite presupuestos, captura el mensaje y anótalo como limitación.)

## 10. Al terminar (OBLIGATORIO, punto de la lista de verificación)

Después de la exposición:

```bash
az group delete -n rg-tecnosoluciones --yes --no-wait
```
📸 `E10-01-recursos-eliminados.png` — el grupo de recursos ya no aparece.

Mientras tanto, si no vas a usar la app varios días, puedes **detener** PostgreSQL (PostgreSQL → *Detener*) y la Web App para no gastar crédito. PostgreSQL se vuelve a encender solo a los 7 días.

---

## Tabla resumen de evidencias

| Evidencia | Contenido | Capturas |
|---|---|---|
| 1 | Diagnóstico y requisitos | (en el informe, sin capturas) |
| 2 | Matriz comparativa | (en el informe) |
| 3 | Diagrama de arquitectura | (en el informe) |
| 4 | Recursos desplegados y app operando | E4-01 … E4-11 |
| 5 | Monitoreo, métricas, alerta | E5-01 … E5-07 |
| 6 | Repositorio y pipeline | E6-01 … E6-05 |
| 7 | Seguridad, respaldos, auditoría | E7-01 … E7-20 |
| 8 | Pruebas y falla | E8-01 … E8-06 |
| 9 | Costos | E9-01 … E9-04 |
| 10 | Informe, repo, presentación, limpieza | E10-01 + entrega |

## Problemas comunes

| Síntoma | Solución |
|---|---|
| La app muestra "Application Error" | App Service → **Secuencia de registro** (Log stream). Si menciona `@Microsoft.KeyVault`, reinicia la app (paso 3). |
| `DATABASE_URL` sin ✔ verde | Espera 5 min a que se propague el rol de Key Vault y reinicia. |
| El deploy de GitHub dice 401 | Vuelve a copiar el perfil de publicación completo en el secret. |
| Error al subir imagen (403) | El rol de Storage tarda hasta 10 min en aplicarse la primera vez. |
| Plan B1 no permitido | Cambia `appServiceSku` a `F1` en `main.parameters.json` (gratis, sin alerta de CPU, más lento). |
