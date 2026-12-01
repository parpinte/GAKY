"""
Authentication.

Vulns:
  - SQL injection auth bypass in login
  - Open redirect via ?next=
  - Unsalted MD5 password storage (crypto failure)
  - No account lockout / rate limiting (brute-forceable)
  - Password reset with a short, guessable token + user enumeration
"""
import hashlib
import random
import string
from flask import (Blueprint, request, render_template, session, redirect,
                   url_for, flash)

import db
from config import is_vuln
from .common import label, current_user

bp = Blueprint("auth", __name__)


def _md5(s):
    return hashlib.md5(s.encode()).hexdigest()


@bp.route("/login", methods=["GET", "POST"])
def login():
    label("auth.login", "sqli")
    error = None
    nxt = request.args.get("next", "/")
    if request.method == "POST":
        u = request.form.get("username", "")
        p = request.form.get("password", "")

        if is_vuln("sqli_login"):
            # VULNERABLE: both fields interpolated -> classic auth bypass with
            #   username: admin'-- -   or   ' OR '1'='1
            sql = ("SELECT * FROM users WHERE username='" + u +
                   "' AND password_md5='" + _md5(p) + "'")
            rows, err = db.raw(sql)
            row = rows[0] if rows else None
            error = err
        else:
            # HARDENED: parametrized.
            row = db.query(
                "SELECT * FROM users WHERE username=%s AND password_md5=%s",
                (u, _md5(p)), one=True)

        if row:
            session["uid"] = row["id"]
            # Open redirect: `next` used without validating it's a local path.
            return redirect(nxt)
        if not error:
            error = "Invalid credentials"
    return render_template("login.html", error=error, next=nxt)


@bp.route("/register", methods=["GET", "POST"])
def register():
    label("auth.register")
    error = None
    if request.method == "POST":
        u = request.form.get("username", "").strip()
        p = request.form.get("password", "")
        email = request.form.get("email", "")
        # role is NOT accepted from the form here (see API mass-assignment for that),
        # but there is no password policy and storage is MD5.
        if not u or not p:
            error = "Username and password required"
        else:
            token = "tok_user_" + "".join(random.choices(string.digits, k=4))
            try:
                db.query(
                    "INSERT INTO users (username, password_md5, email, role, api_token) "
                    "VALUES (%s,%s,%s,'customer',%s)", (u, _md5(p), email, token))
                row = db.query("SELECT * FROM users WHERE username=%s", (u,), one=True)
                session["uid"] = row["id"]
                return redirect(url_for("index"))
            except Exception as e:  # duplicate username leaks via error
                error = str(e)
    return render_template("register.html", error=error)


@bp.route("/forgot", methods=["GET", "POST"])
def forgot():
    """User enumeration + short guessable reset token."""
    label("auth.forgot", "broken_auth")
    msg = None
    if request.method == "POST":
        email = request.form.get("email", "")
        row = db.query("SELECT * FROM users WHERE email=%s", (email,), one=True)
        if row:
            # 4-char alnum token — trivially brute-forceable.
            token = "".join(random.choices(string.ascii_lowercase + string.digits, k=4))
            db.query("UPDATE users SET reset_token=%s WHERE id=%s", (token, row["id"]))
            # Enumeration: different message when the account exists.
            msg = f"Reset link sent. (lab) token for {email}: {token}"
        else:
            msg = "No account with that email."
    return render_template("forgot.html", msg=msg)


@bp.route("/reset", methods=["GET", "POST"])
def reset():
    label("auth.reset", "broken_auth")
    msg = None
    token = request.values.get("token", "")
    if request.method == "POST":
        newp = request.form.get("password", "")
        row = db.query("SELECT * FROM users WHERE reset_token=%s", (token,), one=True)
        if row and token:
            db.query("UPDATE users SET password_md5=%s, reset_token=NULL WHERE id=%s",
                     (_md5(newp), row["id"]))
            msg = "Password updated. You may log in."
        else:
            msg = "Invalid or expired token."
    return render_template("reset.html", msg=msg, token=token)


@bp.route("/logout")
def logout():
    label("auth.logout")
    session.clear()
    return redirect(url_for("index"))


@bp.route("/account")
def account():
    label("auth.account")
    user = current_user()
    if not user:
        return redirect(url_for("auth.login", next="/account"))
    orders = db.query("SELECT * FROM orders WHERE user_id=%s ORDER BY id DESC",
                      (user["id"],))
    return render_template("account.html", user=user, orders=orders)
