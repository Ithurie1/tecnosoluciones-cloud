"""Reglas de negocio: inventario y pedidos.

El registro de pedidos descuenta inventario en UNA sola transacción. Si algún
producto no tiene existencia suficiente se revierte todo (no quedan pedidos a
medias ni inventarios negativos), que es justo el problema de "diferencias de
inventario entre sucursales" del caso.
"""
from decimal import Decimal

from flask import current_app, request, session

from .models import AuditLog, Branch, Inventory, Order, OrderItem, Product, db


class BusinessError(Exception):
    pass


def audit(accion: str, detalle: str = "", usuario: str | None = None) -> None:
    """Guarda el evento en la tabla de auditoría y lo envía al log (Log Analytics/App Insights)."""
    current_app.logger.info("AUDIT accion=%s usuario=%s detalle=%s", accion,
                            usuario or session.get("username"), detalle)
    db.session.add(
        AuditLog(
            usuario=usuario or session.get("username"),
            accion=accion,
            detalle=detalle[:400],
            ip=request.headers.get("X-Forwarded-For", request.remote_addr),
        )
    )


def update_stock(sku: str, sucursal_id: int, cantidad: int) -> Inventory:
    if cantidad < 0:
        raise BusinessError("La cantidad no puede ser negativa")
    product = Product.query.filter_by(sku=sku).first()
    if not product:
        raise BusinessError(f"No existe el producto {sku}")
    if not db.session.get(Branch, sucursal_id):
        raise BusinessError("Sucursal inválida")
    inv = Inventory.query.filter_by(producto_id=product.id, sucursal_id=sucursal_id).first()
    if not inv:
        inv = Inventory(producto_id=product.id, sucursal_id=sucursal_id, cantidad=0)
        db.session.add(inv)
    anterior = inv.cantidad
    inv.cantidad = cantidad
    audit("inventario.actualizar", f"{sku} sucursal={sucursal_id} {anterior}->{cantidad}")
    db.session.commit()
    return inv


def create_order(cliente: str, sucursal_id: int, usuario_id: int, items: list[dict]) -> Order:
    cliente = (cliente or "").strip()
    if not cliente:
        raise BusinessError("El nombre del cliente es obligatorio")
    if not items:
        raise BusinessError("El pedido no tiene productos")

    try:
        order = Order(cliente=cliente, sucursal_id=sucursal_id, usuario_id=usuario_id)
        total = Decimal("0")
        for item in items:
            sku = item.get("sku")
            qty = int(item.get("cantidad", 0))
            if qty <= 0:
                raise BusinessError(f"Cantidad inválida para {sku}")
            product = Product.query.filter_by(sku=sku).first()
            if not product:
                raise BusinessError(f"No existe el producto {sku}")
            # with_for_update bloquea la fila en PostgreSQL para evitar que dos
            # ventas simultáneas vendan la misma existencia.
            inv = (
                Inventory.query.filter_by(producto_id=product.id, sucursal_id=sucursal_id)
                .with_for_update()
                .first()
            )
            if not inv or inv.cantidad < qty:
                disponible = inv.cantidad if inv else 0
                raise BusinessError(
                    f"Existencia insuficiente de {sku} (disponible: {disponible})"
                )
            inv.cantidad -= qty
            order.partidas.append(
                OrderItem(producto_id=product.id, cantidad=qty, precio=product.precio)
            )
            total += product.precio * qty
        order.total = total
        db.session.add(order)
        db.session.flush()
        audit("pedido.crear", f"pedido={order.id} total={total}")
        db.session.commit()
        return order
    except Exception:
        db.session.rollback()
        raise
