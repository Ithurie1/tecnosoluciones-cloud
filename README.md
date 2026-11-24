# TecnoSoluciones Global — Prototipo en Microsoft Azure

Proyecto final de **Servicios en la Nube** (Instituto Tecnológico de León).
Prototipo de una solución empresarial para una cadena de 5 sucursales: catálogo,
inventario por sucursal y registro de pedidos, desplegado en Azure con
monitoreo, seguridad, respaldos e integración/despliegue continuo.

> Todos los datos son **ficticios**. No se publican contraseñas, llaves ni tokens.

## Arquitectura

```
Usuarios / sucursales ──HTTPS (TLS 1.2+)──► Azure App Service (Linux, Python 3.12, gunicorn)
                                              │  identidad administrada (sin llaves)
                 ┌────────────────────────────┼─────────────────────────────┐
                 ▼                            ▼                             ▼
   PostgreSQL Flexible Server        Blob Storage                     Key Vault
   (B1ms, SSL, respaldos 7 días)     productos / respaldos            secretos (RBAC)
                 │                    (privado, soft delete,
                 │                     versionado, ciclo de vida)
                 └──────────────► Log Analytics + Application Insights ◄── alertas por correo
GitHub ──► GitHub Actions (ruff + pytest → zip → deploy → smoke test) ──► App Service
```

| Capa | Servicio de Azure | Archivo |
|---|---|---|
| Cómputo (PaaS) | App Service plan B1 Linux | `infra/main.bicep` |
| Base de datos | Azure Database for PostgreSQL Flexible Server (Burstable B1ms) | `infra/main.bicep` |
| Archivos | Storage Account (Blob) | `app/storage.py` |
| Secretos | Key Vault (referencias desde App Settings) | `infra/main.bicep` |
| Identidad | Identidad administrada + RBAC + roles de la app | `app/routes.py` |
| Monitoreo | Application Insights, Log Analytics, 4 alertas | `infra/main.bicep` |
| DevOps | GitHub Actions | `.github/workflows/ci-cd.yml` |
| IaC | Bicep | `infra/` |

## Funciones

| Función | Web | API |
|---|---|---|
| Inicio de sesión con roles (admin, gerente, vendedor) | `/login` | — |
| Consultar productos (búsqueda y categoría) | `/productos` | `GET /api/productos?q=` |
| Consultar / actualizar inventario por sucursal | `/inventario` | `GET /api/inventario/<sku>` |
| Registrar pedidos (descuenta inventario en una transacción) | `/pedidos/nuevo` | `POST /api/pedidos` |
| Imágenes de productos en Blob Storage | `/productos` (admin) | — |
| Bitácora de auditoría | `/auditoria` (admin) | — |
| Estado de salud | — | `GET /health` |

Matriz de permisos:

| Acción | admin | gerente | vendedor |
|---|:-:|:-:|:-:|
| Consultar catálogo e inventario | ✔ | ✔ | ✔ |
| Registrar pedidos | ✔ | ✔ | ✔ |
| Actualizar inventario | todas | solo su sucursal | ✘ |
| Subir imágenes | ✔ | ✘ | ✘ |
| Ver auditoría | ✔ | ✘ | ✘ |

## Ejecutar en local

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export SEED_PASSWORD_ADMIN=demo SEED_PASSWORD_GERENTE=demo SEED_PASSWORD_VENDEDOR=demo
flask --app wsgi init-db
flask --app wsgi run         # http://127.0.0.1:5000
pytest -v                    # 18 pruebas
```

Sin `DATABASE_URL` usa SQLite; sin `AZURE_STORAGE_ACCOUNT` guarda imágenes en disco.

## Desplegar en Azure

Ver **[docs/GUIA_DESPLIEGUE.md](docs/GUIA_DESPLIEGUE.md)** (paso a paso y lista de capturas por evidencia).

## Estructura

```
app/            código Flask (modelos, rutas, reglas de negocio, almacenamiento, CLI)
tests/          pruebas automatizadas (pytest)
infra/          infraestructura como código (Bicep)
scripts/        prueba de carga (Locust)
.github/        pipeline CI/CD
startup.sh      comando de inicio en App Service
```

## Limitaciones conocidas (prototipo)

- 52 productos de ejemplo en lugar de 8,000 (la estructura soporta el volumen real).
- PostgreSQL usa acceso público restringido a servicios de Azure; en producción se usaría VNet + Private Endpoint.
- El despliegue usa perfil de publicación; en producción se usaría OIDC con identidad federada.
- Una sola instancia (plan B1); el escalamiento horizontal automático requiere plan Standard o superior.
