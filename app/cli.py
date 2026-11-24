"""Comandos de administración:  flask --app wsgi <comando>

  init-db   crea tablas y carga datos FICTICIOS si la base está vacía
  respaldo  exporta las tablas a JSON y lo sube al contenedor 'respaldos'
"""
import os
import random
import secrets
from datetime import datetime, timezone
from decimal import Decimal

import click

from . import storage
from .models import AuditLog, Branch, Inventory, Order, Product, User, db

SUCURSALES = [
    ("Matriz León", "León, Gto."),
    ("Sucursal Guadalajara", "Guadalajara, Jal."),
    ("Sucursal Querétaro", "Querétaro, Qro."),
    ("Sucursal CDMX", "Ciudad de México"),
    ("Sucursal Monterrey", "Monterrey, N.L."),
]

CATALOGO = {
    "Laptops": ["Laptop Ultra 14", "Laptop Pro 15", "Laptop Gamer 16", "Laptop Estudiante 13"],
    "Monitores": ["Monitor 24 FHD", "Monitor 27 QHD", "Monitor 32 4K"],
    "Periféricos": ["Teclado mecánico", "Mouse inalámbrico", "Webcam HD", "Diadema USB"],
    "Almacenamiento": ["SSD 512 GB", "SSD 1 TB", "Disco externo 2 TB", "Memoria USB 64 GB"],
    "Redes": ["Router Wi-Fi 6", "Switch 8 puertos", "Repetidor Wi-Fi", "Cable Cat6 3 m"],
    "Impresión": ["Impresora láser", "Multifuncional tinta", "Tóner negro"],
    "Accesorios": ["Mochila para laptop", "Base enfriadora", "Hub USB-C", "Cargador 65 W"],
}


def _seed():
    rnd = random.Random(42)  # semilla fija: los datos de prueba son reproducibles
    branches = [Branch(nombre=n, ciudad=c) for n, c in SUCURSALES]
    db.session.add_all(branches)
    db.session.flush()

    n = 1
    for cat, nombres in CATALOGO.items():
        for nombre in nombres:
            for variante in ("", " Plus"):
                p = Product(
                    sku=f"TS-{n:04d}",
                    nombre=nombre + variante,
                    categoria=cat,
                    precio=Decimal(rnd.randrange(150, 30000)) + Decimal("0.99"),
                )
                db.session.add(p)
                db.session.flush()
                for b in branches:
                    db.session.add(Inventory(producto_id=p.id, sucursal_id=b.id,
                                             cantidad=rnd.randint(0, 40)))
                n += 1

    # Contraseñas: se toman de variables de entorno (App Settings / Key Vault).
    # Si no existen se generan al azar y se imprimen una sola vez en el log.
    creds = {}
    usuarios = [
        ("admin", "Administrador TI", "admin", None),
        ("gerente.leon", "Gerente Matriz León", "gerente", branches[0].id),
        ("gerente.gdl", "Gerente Guadalajara", "gerente", branches[1].id),
        ("vendedor.leon", "Vendedor León", "vendedor", branches[0].id),
    ]
    for username, nombre, rol, suc in usuarios:
        env = "SEED_PASSWORD_" + rol.upper()
        pwd = os.getenv(env) or secrets.token_urlsafe(9)
        creds[username] = pwd if not os.getenv(env) else f"(definida en {env})"
        u = User(username=username, nombre=nombre, rol=rol, sucursal_id=suc)
        u.set_password(pwd)
        db.session.add(u)
    db.session.commit()
    return n - 1, creds


def run_backup(usuario: str) -> str:
    """Exporta las tablas de negocio a JSON y lo guarda en el contenedor 'respaldos'."""
    payload = {
        "generado": datetime.now(timezone.utc).isoformat(),
        "sucursales": [{"id": b.id, "nombre": b.nombre} for b in Branch.query],
        "productos": [p.to_dict() for p in Product.query],
        "inventario": [
            {"sku": i.producto.sku, "sucursal_id": i.sucursal_id, "cantidad": i.cantidad}
            for i in Inventory.query
        ],
        "pedidos": [o.to_dict() for o in Order.query],
    }
    name = "respaldo-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json"
    dest = storage.save_backup(payload, name)
    db.session.add(AuditLog(usuario=usuario, accion="respaldo", detalle=dest))
    db.session.commit()
    return dest


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        db.create_all()
        if Branch.query.first():
            click.echo("La base ya tiene datos; no se vuelve a sembrar.")
            return
        total, creds = _seed()
        click.echo(f"Base creada: {len(SUCURSALES)} sucursales, {total} productos (datos ficticios).")
        for u, p in creds.items():
            click.echo(f"  usuario={u}  contraseña={p}")

    @app.cli.command("respaldo")
    def respaldo():
        """Respaldo lógico (complementa los respaldos automáticos de PostgreSQL)."""
        click.echo(f"Respaldo guardado en {run_backup('cli')}")
