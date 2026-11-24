"""Almacenamiento de archivos.

En Azure se usa Blob Storage autenticando con la IDENTIDAD ADMINISTRADA de
App Service (DefaultAzureCredential): no hay claves ni cadenas de conexión en
el código ni en la configuración. En local se guarda en app/static/uploads.
"""
import json
import os
import uuid

from flask import current_app, url_for

IMAGES_CONTAINER = os.getenv("IMAGES_CONTAINER", "productos")
BACKUP_CONTAINER = os.getenv("BACKUP_CONTAINER", "respaldos")
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp"}


def _account():
    return os.getenv("AZURE_STORAGE_ACCOUNT")


def _service_client():
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient

    return BlobServiceClient(
        account_url=f"https://{_account()}.blob.core.windows.net",
        credential=DefaultAzureCredential(),
    )


def uses_blob() -> bool:
    return bool(_account())


def save_image(file_storage) -> str:
    ext = file_storage.filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXT:
        raise ValueError("Formato no permitido (usa png, jpg o webp)")
    name = f"{uuid.uuid4().hex}.{ext}"

    if uses_blob():
        from azure.storage.blob import ContentSettings

        blob = _service_client().get_blob_client(IMAGES_CONTAINER, name)
        blob.upload_blob(
            file_storage.stream,
            overwrite=True,
            content_settings=ContentSettings(content_type=file_storage.mimetype),
        )
        # El contenedor es privado; la app sirve la imagen a través de /imagen/<name>
        return url_for("main.imagen", name=name)

    folder = os.path.join(current_app.root_path, "static", "uploads")
    os.makedirs(folder, exist_ok=True)
    file_storage.save(os.path.join(folder, name))
    return url_for("static", filename=f"uploads/{name}")


def read_image(name: str) -> bytes:
    blob = _service_client().get_blob_client(IMAGES_CONTAINER, name)
    return blob.download_blob().readall()


def save_backup(payload: dict, name: str) -> str:
    data = json.dumps(payload, ensure_ascii=False, default=str, indent=1).encode()
    if uses_blob():
        blob = _service_client().get_blob_client(BACKUP_CONTAINER, name)
        blob.upload_blob(data, overwrite=False)
        return f"blob://{BACKUP_CONTAINER}/{name}"
    folder = os.path.join(os.getcwd(), "respaldos")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "wb") as fh:
        fh.write(data)
    return path
