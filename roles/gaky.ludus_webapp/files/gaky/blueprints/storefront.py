"""
Storefront: product catalog, search, product detail + reviews, cart checkout.

Vulns:
  - SQL injection (UNION/error-based) in product search
  - Reflected XSS in search echo
  - Stored XSS via product reviews
  - Business-logic flaw: client-controlled price/qty at checkout (negative qty)
"""
from decimal import Decimal
from flask import Blueprint, request, render_template, session, redirect, url_for
from markupsafe import Markup

import db
from config import is_vuln
from .common import current_user, label

bp = Blueprint("storefront", __name__)


@bp.route("/products")
def products():
    label("storefront.products")
    rows = db.query("SELECT * FROM products ORDER BY category, name")
    return render_template("products.html", products=rows, category=None)


@bp.route("/search")
def search():
    """SQLi + reflected XSS. Query param `q`."""
    label("storefront.search", "sqli")
    q = request.args.get("q", "")
    results, error = [], None

    if is_vuln("sqli_search"):
        # VULNERABLE: q interpolated straight into SQL (UNION/error-based SQLi).
        sql = ("SELECT id, sku, name, category, price, description "
               "FROM products WHERE name LIKE '%" + q + "%' "
               "OR description LIKE '%" + q + "%'")
        results, error = db.raw(sql)
        results = results or []
    else:
        # HARDENED: parametrized.
        like = f"%{q}%"
        results = db.query(
            "SELECT id, sku, name, category, price, description FROM products "
            "WHERE name LIKE %s OR description LIKE %s", (like, like))

    # Reflected XSS: q echoed without escaping.
    echoed = Markup(q) if is_vuln("sqli_search") else q
    return render_template("search.html", q=echoed, raw_q=q,
                           results=results, error=error)


@bp.route("/product/<int:pid>")
def product(pid):
    label("storefront.product")
    p = db.query("SELECT * FROM products WHERE id=%s", (pid,), one=True)
    reviews = db.query("SELECT * FROM reviews WHERE product_id=%s ORDER BY id DESC",
                       (pid,))
    # Stored XSS: review bodies rendered as raw HTML in the template (| safe).
    return render_template("product.html", p=p, reviews=reviews)


@bp.route("/product/<int:pid>/review", methods=["POST"])
def add_review(pid):
    """Stored XSS sink: body saved verbatim, later rendered unescaped."""
    label("storefront.add_review", "xss_stored")
    user = current_user()
    author = user["username"] if user else request.form.get("author", "guest")
    body = request.form.get("body", "")
    db.query("INSERT INTO reviews (product_id, author, body) VALUES (%s,%s,%s)",
             (pid, author, body))
    return redirect(url_for("storefront.product", pid=pid))


@bp.route("/cart/add", methods=["POST"])
def cart_add():
    """Business-logic flaw: trusts client-supplied qty (allows negatives)."""
    label("storefront.cart_add", "business_logic")
    cart = session.get("cart", {})
    pid = request.form.get("pid")
    qty = int(request.form.get("qty", "1"))   # no >0 validation
    cart[pid] = cart.get(pid, 0) + qty
    session["cart"] = cart
    return redirect(url_for("storefront.cart_view"))


@bp.route("/cart")
def cart_view():
    label("storefront.cart_view")
    cart = session.get("cart", {})
    items, total = [], Decimal("0")
    for pid, qty in cart.items():
        p = db.query("SELECT * FROM products WHERE id=%s", (pid,), one=True)
        if p:
            line = Decimal(str(p["price"])) * qty
            total += line
            items.append({"p": p, "qty": qty, "line": line})
    return render_template("cart.html", items=items, total=total)


@bp.route("/checkout", methods=["POST"])
def checkout():
    """Business logic: unit_price can be overridden by the client."""
    label("storefront.checkout", "business_logic")
    user = current_user()
    cart = session.get("cart", {})
    total = Decimal("0")
    order = db.query("INSERT INTO orders (user_id, total, status, ship_to) "
                     "VALUES (%s,%s,'pending',%s)",
                     (user["id"] if user else None, 0,
                      request.form.get("ship_to", "")))
    oid = db.query("SELECT LAST_INSERT_ID() AS id", one=True)["id"]
    for pid, qty in cart.items():
        # price override: if the form carries price_<pid>, trust it.
        override = request.form.get(f"price_{pid}")
        p = db.query("SELECT * FROM products WHERE id=%s", (pid,), one=True)
        unit = Decimal(override) if override else Decimal(str(p["price"]))
        total += unit * qty
        db.query("INSERT INTO order_items (order_id, product_id, qty, unit_price) "
                 "VALUES (%s,%s,%s,%s)", (oid, pid, qty, unit))
    db.query("UPDATE orders SET total=%s WHERE id=%s", (total, oid))
    session["cart"] = {}
    return redirect(url_for("storefront.order_view", oid=oid))


@bp.route("/order/<int:oid>")
def order_view(oid):
    """IDOR: no ownership check — any order id is viewable."""
    label("storefront.order_view", "idor")
    if is_vuln("idor"):
        order = db.query("SELECT * FROM orders WHERE id=%s", (oid,), one=True)
    else:
        user = current_user()
        order = db.query("SELECT * FROM orders WHERE id=%s AND user_id=%s",
                         (oid, user["id"] if user else -1), one=True)
    items = db.query(
        "SELECT oi.*, p.name FROM order_items oi JOIN products p "
        "ON p.id=oi.product_id WHERE order_id=%s", (oid,))
    return render_template("order.html", order=order, items=items)
