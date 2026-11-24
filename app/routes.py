"""Rutas web (HTML) y API (JSON)."""
import hmac
import secrets
import time
from functools import wraps

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from sqlalchemy import func, text

from . import storage
from .models import AuditLog, Branch, Inventory, Order, Product, User, db
from .services import BusinessError, audit, create_order, update_stock

bp = Blueprint("main", __name__)


# ---------------------------------------------------------------- seguridad
@bp.before_app_request
def load_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        g.user = db.session.get(User, uid)
    session.setdefault("csrf", secrets.token_hex(16))


@bp.app_context_processor
def inject():
    return {"user": g.get("user"), "csrf": session.get("csrf"),
            "version": current_app.config["APP_VERSION"]}


def check_csrf():
    sent = request.form.get("csrf", "")
    if not hmac.compare_digest(sent, session.get("csrf", "")):
        abort(400, "Token CSRF inválido")


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            if request.path.startswith("/api/"):
                return jsonify(error="no autenticado"), 401
            return redirect(url_for("main.login", next=request.path))
        return view(*a, **kw)
    return wrapped


def roles(*allowed):
    def deco(view):
        @wraps(view)
        def wrapped(*a, **kw):
            if g.user is None or g.user.rol not in allowed:
                audit("acceso.denegado", f"{request.method} {request.path}")
                db.session.commit()
                abort(403)
            return view(*a, **kw)
        return login_required(wrapped)
    return deco


# --------------------------------------------------------------- sesión
@bp.route("/")
def index():
    return redirect(url_for("main.productos"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        check_csrf()
        u = User.query.filter_by(username=request.form.get("username", "").strip()).first()
        if u and u.check_password(request.form.get("password", "")):
            session.clear()
            session["uid"], session["username"] = u.id, u.username
            session["csrf"] = secrets.token_hex(16)
            audit("login.ok")
            db.session.commit()
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//")
                            else url_for("main.productos"))
        audit("login.fallido", usuario=request.form.get("username", "")[:50])
        db.session.commit()
        flash("Usuario o contraseña incorrectos", "error")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    check_csrf()
    session.clear()
    return redirect(url_for("main.login"))


# --------------------------------------------------------------- catálogo
def _query_products():
    q = Product.query
    term = request.args.get("q", "").strip()
    cat = request.args.get("categoria", "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter((Product.nombre.ilike(like)) | (Product.sku.ilike(like)))
    if cat:
        q = q.filter_by(categoria=cat)
    return q.order_by(Product.nombre)


@bp.route("/productos")
@login_required
def productos():
    items = _query_products().limit(200).all()
    stock = dict(
        db.session.query(Inventory.producto_id, func.sum(Inventory.cantidad))
        .group_by(Inventory.producto_id).all()
    )
    cats = [c for (c,) in db.session.query(Product.categoria).distinct().order_by(Product.categoria)]
    return render_template("productos.html", items=items, stock=stock, cats=cats)


@bp.route("/productos/<sku>/imagen", methods=["POST"])
@roles("admin")
def subir_imagen(sku):
    check_csrf()
    p = Product.query.filter_by(sku=sku).first_or_404()
    f = request.files.get("imagen")
    if not f or not f.filename:
        flash("Selecciona una imagen", "error")
        return redirect(url_for("main.productos"))
    try:
        p.imagen_url = storage.save_image(f)
        audit("producto.imagen", sku)
        db.session.commit()
        flash(f"Imagen de {sku} guardada", "ok")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("main.productos"))


@bp.route("/imagen/<name>")
@login_required
def imagen(name):
    if not storage.uses_blob() or "/" in name:
        abort(404)
    ext = name.rsplit(".", 1)[-1]
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    return Response(storage.read_image(name), mimetype=mime,
                    headers={"Cache-Control": "private, max-age=3600"})


# --------------------------------------------------------------- inventario
@bp.route("/inventario", methods=["GET", "POST"])
@login_required
def inventario():
    branches = Branch.query.order_by(Branch.id).all()
    if request.method == "POST":
        check_csrf()
        if g.user.rol not in ("admin", "gerente"):
            abort(403)
        suc = int(request.form["sucursal_id"])
        if g.user.rol == "gerente" and suc != g.user.sucursal_id:
            audit("acceso.denegado", f"inventario sucursal={suc}")
            db.session.commit()
            abort(403)
        try:
            update_stock(request.form["sku"], suc, int(request.form["cantidad"]))
            flash("Inventario actualizado", "ok")
        except (BusinessError, ValueError) as exc:
            db.session.rollback()
            flash(str(exc), "error")
        return redirect(url_for("main.inventario", sucursal=suc))

    suc = request.args.get("sucursal", type=int) or (g.user.sucursal_id or branches[0].id)
    rows = (
        Inventory.query.filter_by(sucursal_id=suc).join(Product)
        .order_by(Product.nombre).all()
    )
    can_edit = g.user.rol == "admin" or (g.user.rol == "gerente" and g.user.sucursal_id == suc)
    return render_template("inventario.html", rows=rows, branches=branches, suc=suc,
                           can_edit=can_edit)


# --------------------------------------------------------------- pedidos
@bp.route("/pedidos")
@login_required
def pedidos():
    orders = Order.query.order_by(Order.creado.desc()).limit(50).all()
    return render_template("pedidos.html", orders=orders)


@bp.route("/pedidos/nuevo", methods=["GET", "POST"])
@login_required
def nuevo_pedido():
    branches = Branch.query.order_by(Branch.id).all()
    products = Product.query.order_by(Product.nombre).all()
    if request.method == "POST":
        check_csrf()
        items = []
        for sku, qty in zip(request.form.getlist("sku"), request.form.getlist("cantidad"), strict=False):
            if sku and qty and qty.isdigit() and int(qty) > 0:
                items.append({"sku": sku, "cantidad": int(qty)})
        try:
            o = create_order(request.form.get("cliente"), int(request.form["sucursal_id"]),
                             g.user.id, items)
            flash(f"Pedido #{o.id} registrado por ${o.total:,.2f}", "ok")
            return redirect(url_for("main.pedidos"))
        except BusinessError as exc:
            flash(str(exc), "error")
    return render_template("nuevo_pedido.html", branches=branches, products=products)


# --------------------------------------------------------------- auditoría
@bp.route("/auditoria")
@roles("admin")
def auditoria():
    logs = AuditLog.query.order_by(AuditLog.creado.desc()).limit(200).all()
    return render_template("auditoria.html", logs=logs)


@bp.route("/respaldo", methods=["POST"])
@roles("admin")
def respaldo():
    check_csrf()
    from .cli import run_backup

    try:
        dest = run_backup(g.user.username)
        flash(f"Respaldo generado: {dest.rsplit('/', 1)[-1]}", "ok")
    except Exception as exc:  # noqa: BLE001 - se informa al usuario y queda en el log
        current_app.logger.exception("Fallo de respaldo")
        flash(f"No se pudo generar el respaldo: {exc.__class__.__name__}", "error")
    return redirect(url_for("main.auditoria"))


# --------------------------------------------------------------- API JSON
@bp.route("/api/productos")
@login_required
def api_productos():
    return jsonify([p.to_dict() for p in _query_products().limit(500)])


@bp.route("/api/inventario/<sku>")
@login_required
def api_inventario(sku):
    p = Product.query.filter_by(sku=sku).first_or_404()
    rows = Inventory.query.filter_by(producto_id=p.id).all()
    return jsonify(sku=sku, nombre=p.nombre,
                   existencias={r.sucursal.nombre: r.cantidad for r in rows},
                   total=sum(r.cantidad for r in rows))


@bp.route("/api/pedidos", methods=["GET", "POST"])
@login_required
def api_pedidos():
    if request.method == "GET":
        return jsonify([o.to_dict() for o in
                        Order.query.order_by(Order.creado.desc()).limit(50)])
    # Exigir JSON evita CSRF desde formularios de otros sitios
    if not request.is_json:
        return jsonify(error="se requiere application/json"), 415
    data = request.get_json()
    try:
        o = create_order(data.get("cliente"), int(data.get("sucursal_id", 0)),
                         g.user.id, data.get("partidas", []))
        return jsonify(o.to_dict()), 201
    except (BusinessError, ValueError) as exc:
        return jsonify(error=str(exc)), 400


# --------------------------------------------------------------- salud
@bp.route("/health")
def health():
    """Usado por el Health Check de App Service y por las pruebas."""
    t0 = time.perf_counter()
    try:
        db.session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # pragma: no cover
        db_ok = False
    body = {
        "status": "ok" if db_ok else "degradado",
        "database": "ok" if db_ok else "error",
        "storage": "azure-blob" if storage.uses_blob() else "local",
        "version": current_app.config["APP_VERSION"],
        "latencia_db_ms": round((time.perf_counter() - t0) * 1000, 1),
    }
    return jsonify(body), 200 if db_ok else 503


@bp.app_errorhandler(403)
def forbidden(_):
    if request.path.startswith("/api/"):
        return jsonify(error="sin permiso"), 403
    return render_template("error.html", code=403,
                           msg="Tu rol no tiene permiso para esta acción."), 403


@bp.app_errorhandler(404)
def not_found(_):
    if request.path.startswith("/api/"):
        return jsonify(error="no encontrado"), 404
    return render_template("error.html", code=404, msg="Página no encontrada."), 404
