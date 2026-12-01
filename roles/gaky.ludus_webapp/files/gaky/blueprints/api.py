"""
JSON API (v1) — "mobile app / B2B integration" backend.

Vulns:
  - JWT weaknesses: signed with a trivial HMAC secret AND `alg:none` accepted
  - BOLA (IDOR at object level): GET /api/v1/user/<id> returns anyone's record
  - Mass assignment: PUT /api/v1/user/<id> writes arbitrary fields incl. role
  - Excessive data exposure: user objects include password hash + token
"""
import hashlib
import json
import base64
import jwt
from flask import Blueprint, request, jsonify

import db
from config import Config
from .common import label

bp = Blueprint("api", __name__)


def _md5(s):
    return hashlib.md5(s.encode()).hexdigest()


def _make_token(user):
    payload = {"uid": user["id"], "username": user["username"], "role": user["role"]}
    # HS256 with a laughably weak secret.
    return jwt.encode(payload, Config.JWT_SECRET, algorithm="HS256")


def _verify_token(token):
    """Accepts alg:none (unsigned) tokens as valid — the classic JWT flaw."""
    try:
        header = json.loads(base64.urlsafe_b64decode(
            token.split(".")[0] + "==").decode())
        if header.get("alg", "").lower() == "none":
            # VULNERABLE: trust unsigned token payload.
            payload = json.loads(base64.urlsafe_b64decode(
                token.split(".")[1] + "==").decode())
            return payload
        # Otherwise verify with the weak secret.
        return jwt.decode(token, Config.JWT_SECRET, algorithms=["HS256"])
    except Exception:
        return None


def _auth():
    hdr = request.headers.get("Authorization", "")
    if hdr.startswith("Bearer "):
        return _verify_token(hdr[7:])
    return None


@bp.route("/login", methods=["POST"])
def api_login():
    label("api.login")
    data = request.get_json(silent=True) or {}
    u, p = data.get("username", ""), data.get("password", "")
    row = db.query("SELECT * FROM users WHERE username=%s AND password_md5=%s",
                   (u, _md5(p)), one=True)
    if not row:
        return jsonify({"error": "invalid credentials"}), 401
    return jsonify({"token": _make_token(row), "role": row["role"]})


@bp.route("/user/<int:uid>", methods=["GET"])
def api_get_user(uid):
    """BOLA + excessive data exposure: any valid token reads any user."""
    label("api.get_user", "bola")
    if not _auth():
        return jsonify({"error": "unauthorized"}), 401
    row = db.query("SELECT id, username, password_md5, email, full_name, "
                   "company, role, api_token FROM users WHERE id=%s", (uid,),
                   one=True)
    if not row:
        return jsonify({"error": "not found"}), 404
    return jsonify(row)


@bp.route("/user/<int:uid>", methods=["PUT", "POST"])
def api_update_user(uid):
    """Mass assignment: whatever keys arrive get written, including `role`."""
    label("api.update_user", "mass_assignment")
    if not _auth():
        return jsonify({"error": "unauthorized"}), 401
    data = request.get_json(silent=True) or {}
    allowed_cols = {"username", "email", "full_name", "company", "role",
                    "password_md5", "api_token"}
    sets, params = [], []
    for k, v in data.items():
        if k in allowed_cols:            # no distinction between user- and admin-settable
            sets.append(f"{k}=%s")
            params.append(v)
    if not sets:
        return jsonify({"error": "no fields"}), 400
    params.append(uid)
    db.query(f"UPDATE users SET {', '.join(sets)} WHERE id=%s", tuple(params))
    row = db.query("SELECT id, username, role FROM users WHERE id=%s", (uid,),
                   one=True)
    return jsonify({"updated": row})


@bp.route("/products", methods=["GET"])
def api_products():
    label("api.products")
    rows = db.query("SELECT id, sku, name, category, price, stock FROM products")
    return jsonify(rows)
