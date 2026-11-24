"""Pruebas funcionales del prototipo (se ejecutan en el pipeline de CI)."""
from app.models import AuditLog, Inventory, Order, Product
from tests.conftest import csrf_of


# ----------------------------------------------------------- acceso y salud
def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json()["database"] == "ok"


def test_rutas_protegidas_requieren_login(client):
    assert client.get("/productos").status_code == 302
    assert client.get("/api/productos").status_code == 401


def test_login_incorrecto_queda_en_auditoria(client, login, app):
    r = login("admin", "contraseña-mala")
    assert "incorrectos" in r.get_data(as_text=True)
    assert AuditLog.query.filter_by(accion="login.fallido", usuario="admin").count() == 1


def test_login_sin_csrf_rechazado(client):
    r = client.post("/login", data={"username": "admin", "password": "prueba-admin"})
    assert r.status_code == 400


def test_cabeceras_de_seguridad(client):
    r = client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"


# ----------------------------------------------------------- función 1: catálogo
def test_consultar_productos(client, login):
    login("vendedor.leon", "prueba-vendedor")
    data = client.get("/api/productos").get_json()
    assert len(data) == Product.query.count() > 0
    assert {"sku", "nombre", "precio"} <= data[0].keys()


def test_buscar_producto(client, login):
    login("vendedor.leon", "prueba-vendedor")
    data = client.get("/api/productos?q=SSD").get_json()
    assert data and all("SSD" in p["nombre"] for p in data)


# ----------------------------------------------------------- función 2: inventario
def test_consultar_inventario_por_sucursal(client, login):
    login("vendedor.leon", "prueba-vendedor")
    data = client.get("/api/inventario/TS-0001").get_json()
    assert len(data["existencias"]) == 5
    assert data["total"] == sum(data["existencias"].values())


def test_gerente_actualiza_su_sucursal(client, login):
    login("gerente.leon", "prueba-gerente")
    token = csrf_of(client, "/inventario")
    r = client.post("/inventario", data={"csrf": token, "sku": "TS-0001",
                                         "sucursal_id": 1, "cantidad": 99})
    assert r.status_code == 302
    p = Product.query.filter_by(sku="TS-0001").first()
    assert Inventory.query.filter_by(producto_id=p.id, sucursal_id=1).first().cantidad == 99


def test_gerente_no_puede_tocar_otra_sucursal(client, login):
    login("gerente.leon", "prueba-gerente")
    token = csrf_of(client, "/inventario")
    r = client.post("/inventario", data={"csrf": token, "sku": "TS-0001",
                                         "sucursal_id": 2, "cantidad": 1})
    assert r.status_code == 403
    assert AuditLog.query.filter_by(accion="acceso.denegado").count() == 1


def test_vendedor_no_puede_modificar_inventario(client, login):
    login("vendedor.leon", "prueba-vendedor")
    token = csrf_of(client, "/inventario")
    r = client.post("/inventario", data={"csrf": token, "sku": "TS-0001",
                                         "sucursal_id": 1, "cantidad": 1})
    assert r.status_code == 403


def test_vendedor_no_ve_auditoria(client, login):
    login("vendedor.leon", "prueba-vendedor")
    assert client.get("/auditoria").status_code == 403


# ----------------------------------------------------------- función 3: pedidos
def _stock(sku, suc):
    p = Product.query.filter_by(sku=sku).first()
    return Inventory.query.filter_by(producto_id=p.id, sucursal_id=suc).first()


def test_registrar_pedido_descuenta_inventario(client, login, app):
    login("vendedor.leon", "prueba-vendedor")
    inv = _stock("TS-0002", 1)
    inv.cantidad = 10
    from app.models import db
    db.session.commit()

    r = client.post("/api/pedidos", json={
        "cliente": "Cliente Ficticio SA", "sucursal_id": 1,
        "partidas": [{"sku": "TS-0002", "cantidad": 3}]})
    assert r.status_code == 201
    body = r.get_json()
    assert body["total"] > 0
    assert _stock("TS-0002", 1).cantidad == 7
    assert Order.query.count() == 1


def test_pedido_sin_existencia_se_revierte_completo(client, login):
    login("vendedor.leon", "prueba-vendedor")
    from app.models import db
    _stock("TS-0003", 1).cantidad = 5
    _stock("TS-0004", 1).cantidad = 0
    db.session.commit()

    r = client.post("/api/pedidos", json={
        "cliente": "Cliente Ficticio", "sucursal_id": 1,
        "partidas": [{"sku": "TS-0003", "cantidad": 2}, {"sku": "TS-0004", "cantidad": 1}]})
    assert r.status_code == 400
    assert "insuficiente" in r.get_json()["error"]
    # La primera partida NO debe haberse descontado (transacción atómica)
    assert _stock("TS-0003", 1).cantidad == 5
    assert Order.query.count() == 0


def test_api_pedidos_exige_json(client, login):
    login("vendedor.leon", "prueba-vendedor")
    r = client.post("/api/pedidos", data={"cliente": "x"})
    assert r.status_code == 415


def test_pedido_desde_formulario(client, login):
    login("vendedor.leon", "prueba-vendedor")
    from app.models import db
    _stock("TS-0005", 1).cantidad = 4
    db.session.commit()
    token = csrf_of(client, "/pedidos/nuevo")
    r = client.post("/pedidos/nuevo", data={
        "csrf": token, "cliente": "Mostrador", "sucursal_id": "1",
        "sku": ["TS-0005", "", ""], "cantidad": ["2", "0", "0"]})
    assert r.status_code == 302
    assert _stock("TS-0005", 1).cantidad == 2


# ----------------------------------------------------------- respaldo
def test_admin_genera_respaldo(client, login, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    login("admin", "prueba-admin")
    token = csrf_of(client, "/auditoria")
    r = client.post("/respaldo", data={"csrf": token})
    assert r.status_code == 302
    files = list((tmp_path / "respaldos").glob("respaldo-*.json"))
    assert len(files) == 1 and "TS-0001" in files[0].read_text()


def test_vendedor_no_genera_respaldo(client, login):
    login("vendedor.leon", "prueba-vendedor")
    token = csrf_of(client, "/productos")
    assert client.post("/respaldo", data={"csrf": token}).status_code == 403
