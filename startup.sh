#!/bin/bash
# Comando de inicio de Azure App Service.
# Activa el entorno virtual que Oryx crea al compilar (antenv) para que
# flask y gunicorn estén disponibles; luego crea tablas si hace falta y arranca.
set -e
if [ -f antenv/bin/activate ]; then
  source antenv/bin/activate
fi
python -m flask --app wsgi init-db
exec python -m gunicorn --bind=0.0.0.0:${PORT:-8000} --workers=2 --threads=4 --timeout=120 \
     --access-logfile - --error-logfile - wsgi:app
