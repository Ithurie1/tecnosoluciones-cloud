#!/bin/bash
# Comando de inicio de Azure App Service (Configuración > Comando de inicio).
# 1) Crea tablas y datos ficticios si la base está vacía (idempotente).
# 2) Arranca gunicorn. 2 workers es adecuado para el plan B1 (1 vCPU).
set -e
flask --app wsgi init-db
exec gunicorn --bind=0.0.0.0:${PORT:-8000} --workers=2 --threads=4 --timeout=120 \
     --access-logfile - --error-logfile - wsgi:app
