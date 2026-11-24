"""Modelo de datos: sucursales, usuarios, productos, inventario y pedidos."""
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()

# Roles con mínimo privilegio:
#   admin    -> todo, incluida la carga de imágenes y el respaldo
#   gerente  -> consulta y ACTUALIZA inventario de su sucursal, registra pedidos
#   vendedor -> consulta catálogo/inventario y registra pedidos
ROLES = ("admin", "gerente", "vendedor")


def utcnow():
    return datetime.now(timezone.utc)


class Branch(db.Model):
    __tablename__ = "sucursales"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), unique=True, nullable=False)
    ciudad = db.Column(db.String(80), nullable=False)


class User(db.Model):
    __tablename__ = "usuarios"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    nombre = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    rol = db.Column(db.String(20), nullable=False, default="vendedor")
    sucursal_id = db.Column(db.Integer, db.ForeignKey("sucursales.id"))
    sucursal = db.relationship("Branch")

    def set_password(self, raw: str) -> None:
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw: str) -> bool:
        return check_password_hash(self.password_hash, raw)


class Product(db.Model):
    __tablename__ = "productos"
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(20), unique=True, nullable=False, index=True)
    nombre = db.Column(db.String(120), nullable=False)
    categoria = db.Column(db.String(60), nullable=False, index=True)
    precio = db.Column(db.Numeric(10, 2), nullable=False)
    imagen_url = db.Column(db.String(400))

    def to_dict(self):
        return {
            "sku": self.sku,
            "nombre": self.nombre,
            "categoria": self.categoria,
            "precio": float(self.precio),
            "imagen_url": self.imagen_url,
        }


class Inventory(db.Model):
    __tablename__ = "inventario"
    id = db.Column(db.Integer, primary_key=True)
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"), nullable=False)
    sucursal_id = db.Column(db.Integer, db.ForeignKey("sucursales.id"), nullable=False)
    cantidad = db.Column(db.Integer, nullable=False, default=0)
    actualizado = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    producto = db.relationship("Product")
    sucursal = db.relationship("Branch")
    __table_args__ = (
        db.UniqueConstraint("producto_id", "sucursal_id", name="uq_producto_sucursal"),
        db.CheckConstraint("cantidad >= 0", name="ck_cantidad_no_negativa"),
    )


class Order(db.Model):
    __tablename__ = "pedidos"
    id = db.Column(db.Integer, primary_key=True)
    cliente = db.Column(db.String(120), nullable=False)
    sucursal_id = db.Column(db.Integer, db.ForeignKey("sucursales.id"), nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    total = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    creado = db.Column(db.DateTime(timezone=True), default=utcnow)
    sucursal = db.relationship("Branch")
    usuario = db.relationship("User")
    partidas = db.relationship("OrderItem", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "cliente": self.cliente,
            "sucursal": self.sucursal.nombre,
            "total": float(self.total),
            "creado": self.creado.isoformat() if self.creado else None,
            "partidas": [
                {"sku": p.producto.sku, "cantidad": p.cantidad, "precio": float(p.precio)}
                for p in self.partidas
            ],
        }


class OrderItem(db.Model):
    __tablename__ = "pedido_partidas"
    id = db.Column(db.Integer, primary_key=True)
    pedido_id = db.Column(db.Integer, db.ForeignKey("pedidos.id"), nullable=False)
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"), nullable=False)
    cantidad = db.Column(db.Integer, nullable=False)
    precio = db.Column(db.Numeric(10, 2), nullable=False)
    producto = db.relationship("Product")


class AuditLog(db.Model):
    """Bitácora de auditoría de la aplicación (quién hizo qué y cuándo)."""

    __tablename__ = "auditoria"
    id = db.Column(db.Integer, primary_key=True)
    usuario = db.Column(db.String(50))
    accion = db.Column(db.String(60), nullable=False)
    detalle = db.Column(db.String(400))
    ip = db.Column(db.String(64))
    creado = db.Column(db.DateTime(timezone=True), default=utcnow)
