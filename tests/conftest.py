import re

import pytest

from app import create_app
from app.cli import _seed
from app.models import db


@pytest.fixture()
def app(monkeypatch):
    for rol in ("ADMIN", "GERENTE", "VENDEDOR"):
        monkeypatch.setenv(f"SEED_PASSWORD_{rol}", f"prueba-{rol.lower()}")
    monkeypatch.delenv("AZURE_STORAGE_ACCOUNT", raising=False)
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.app_context():
        db.create_all()
        _seed()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf_of(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf" value="([0-9a-f]+)"', html).group(1)


@pytest.fixture()
def login(client):
    def _login(username, password):
        token = csrf_of(client)
        return client.post("/login", data={"username": username, "password": password,
                                           "csrf": token})
    return _login
