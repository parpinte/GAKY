"""
Admin back-office.

Vulns:
  - Broken function-level access control: ANY authenticated user reaches /admin/*
  - Command injection: network-diagnostics "ping" tool (shell=True)
  - SSRF: "fetch supplier feed" pulls an arbitrary URL server-side
  - SSTI: quote-email template preview via render_template_string
  - Insecure deserialization (RCE): YAML config import with UnsafeLoader
  - Privilege escalation: change any user's role
  - Sensitive data exposure: user list shows password hashes + api tokens
"""
import subprocess
import yaml
import requests
from flask import (Blueprint, request, render_template, redirect, url_for,
                   render_template_string, jsonify)

import db
from config import Config
from .common import current_user, label

bp = Blueprint("admin", __name__)


def _guard():
    """Broken access control: only checks that SOMEONE is logged in, not that
    they are an admin. Returns the user or a redirect response."""
    user = current_user()
    if not user:
        return None
    return user


@bp.route("/")
def dashboard():
    label("admin.dashboard", "broken_access_control")
    user = _guard()
    if not user:
        return redirect(url_for("auth.login", next="/admin/"))
    stats = {
        "users": db.query("SELECT COUNT(*) c FROM users", one=True)["c"],
        "orders": db.query("SELECT COUNT(*) c FROM orders", one=True)["c"],
        "tickets": db.query("SELECT COUNT(*) c FROM tickets", one=True)["c"],
    }
    return render_template("admin_dashboard.html", user=user, stats=stats)


@bp.route("/users")
def users():
    """Sensitive data exposure: dumps password hashes + api tokens."""
    label("admin.users", "sensitive_exposure")
    if not _guard():
        return redirect(url_for("auth.login", next="/admin/users"))
    rows = db.query("SELECT id, username, password_md5, email, role, api_token "
                    "FROM users ORDER BY id")
    return render_template("admin_users.html", users=rows)


@bp.route("/users/role", methods=["POST"])
def set_role():
    """Privilege escalation: set any user to any role, no checks."""
    label("admin.set_role", "privilege_escalation")
    if not _guard():
        return redirect(url_for("auth.login"))
    uid = request.form.get("uid")
    role = request.form.get("role", "customer")
    db.query("UPDATE users SET role=%s WHERE id=%s", (role, uid))
    return redirect(url_for("admin.users"))


@bp.route("/tools")
def tools():
    label("admin.tools")
    if not _guard():
        return redirect(url_for("auth.login", next="/admin/tools"))
    return render_template("admin_tools.html")


@bp.route("/ping", methods=["POST"])
def ping():
    """Command injection: host concatenated into a shell command."""
    label("admin.ping", "command_injection")
    if not _guard():
        return redirect(url_for("auth.login"))
    host = request.form.get("host", "127.0.0.1")
    # VULNERABLE: shell=True with unsanitized input -> `127.0.0.1; id`
    cmd = "ping -c 1 " + host
    try:
        out = subprocess.check_output(cmd, shell=True, stderr=subprocess.STDOUT,
                                      timeout=8).decode("utf-8", "replace")
    except subprocess.CalledProcessError as e:
        out = e.output.decode("utf-8", "replace")
    except Exception as e:
        out = f"error: {e}"
    return render_template("admin_tools.html", ping_result=out, ping_host=host)


@bp.route("/supplier-feed", methods=["POST"])
def supplier_feed():
    """SSRF: fetches an arbitrary URL server-side and echoes the body."""
    label("admin.supplier_feed", "ssrf")
    if not _guard():
        return redirect(url_for("auth.login"))
    url = request.form.get("url", "")
    body, err = "", None
    try:
        # VULNERABLE: no allowlist/scheme/host validation. Reaches internal VLAN,
        # cloud metadata (169.254.169.254), localhost, etc.
        r = requests.get(url, timeout=5)
        body = r.text[:4000]
    except Exception as e:
        err = str(e)
    return render_template("admin_tools.html", feed_body=body, feed_err=err,
                           feed_url=url)


@bp.route("/quote-preview", methods=["GET", "POST"])
def quote_preview():
    """SSTI: user-supplied template rendered with render_template_string."""
    label("admin.quote_preview", "ssti")
    if not _guard():
        return redirect(url_for("auth.login", next="/admin/quote-preview"))
    rendered, tpl = None, ""
    if request.method == "POST":
        tpl = request.form.get("template", "")
        try:
            # VULNERABLE: Jinja SSTI -> `{{7*7}}`, `{{config}}`, RCE gadgets.
            rendered = render_template_string(tpl)
        except Exception as e:
            rendered = f"error: {e}"
    return render_template("admin_quote.html", rendered=rendered, tpl=tpl)


@bp.route("/import", methods=["GET", "POST"])
def import_config():
    """Insecure deserialization (RCE): YAML UnsafeLoader.
    Payload e.g.:
      !!python/object/apply:os.system ["id"]
    """
    label("admin.import_config", "insecure_deserialization")
    if not _guard():
        return redirect(url_for("auth.login", next="/admin/import"))
    result = None
    if request.method == "POST":
        blob = request.form.get("config", "")
        try:
            # VULNERABLE: UnsafeLoader executes Python object constructors.
            result = yaml.load(blob, Loader=yaml.UnsafeLoader)
        except Exception as e:
            result = f"error: {e}"
    return render_template("admin_import.html", result=result)
