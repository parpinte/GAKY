"""
Help desk / support ticketing.

Vulns:
  - Stored XSS in ticket subject + message body
  - IDOR: any ticket id is viewable regardless of owner
  - Unrestricted file upload (no type/size/name checks); path in filename
    also permits traversal into arbitrary write locations
"""
import os
from flask import (Blueprint, request, render_template, redirect, url_for,
                   session)

import db
from config import Config, is_vuln
from .common import current_user, label

bp = Blueprint("tickets", __name__)


@bp.route("/tickets")
def tickets_list():
    label("tickets.list")
    user = current_user()
    if not user:
        return redirect(url_for("auth.login", next="/tickets"))
    # Agents/admins see all; customers see own — but /ticket/<id> ignores this (IDOR).
    if user["role"] in ("agent", "admin"):
        rows = db.query("SELECT * FROM tickets ORDER BY id DESC")
    else:
        rows = db.query("SELECT * FROM tickets WHERE user_id=%s ORDER BY id DESC",
                        (user["id"],))
    return render_template("tickets_list.html", tickets=rows, user=user)


@bp.route("/tickets/new", methods=["GET", "POST"])
def ticket_new():
    label("tickets.new", "xss_stored")
    user = current_user()
    if not user:
        return redirect(url_for("auth.login", next="/tickets/new"))
    if request.method == "POST":
        subject = request.form.get("subject", "")   # stored XSS sink
        body = request.form.get("body", "")         # stored XSS sink
        db.query("INSERT INTO tickets (user_id, subject) VALUES (%s,%s)",
                 (user["id"], subject))
        tid = db.query("SELECT LAST_INSERT_ID() AS id", one=True)["id"]

        attachment = _save_upload(request.files.get("attachment"))
        db.query("INSERT INTO ticket_messages (ticket_id, author, body, attachment) "
                 "VALUES (%s,%s,%s,%s)", (tid, user["username"], body, attachment))
        return redirect(url_for("tickets.ticket_view", tid=tid))
    return render_template("ticket_new.html")


@bp.route("/ticket/<int:tid>")
def ticket_view(tid):
    """IDOR: no ownership/role check when vuln toggle on."""
    label("tickets.view", "idor")
    user = current_user()
    if is_vuln("idor"):
        ticket = db.query("SELECT * FROM tickets WHERE id=%s", (tid,), one=True)
    else:
        ticket = db.query(
            "SELECT * FROM tickets WHERE id=%s AND (user_id=%s OR %s IN ('agent','admin'))",
            (tid, user["id"] if user else -1, user["role"] if user else ""), one=True)
    messages = db.query(
        "SELECT * FROM ticket_messages WHERE ticket_id=%s ORDER BY id", (tid,))
    return render_template("ticket_view.html", ticket=ticket, messages=messages,
                           user=user)


@bp.route("/ticket/<int:tid>/reply", methods=["POST"])
def ticket_reply(tid):
    label("tickets.reply", "xss_stored")
    user = current_user()
    author = user["username"] if user else request.form.get("author", "guest")
    body = request.form.get("body", "")
    attachment = _save_upload(request.files.get("attachment"))
    db.query("INSERT INTO ticket_messages (ticket_id, author, body, attachment) "
             "VALUES (%s,%s,%s,%s)", (tid, author, body, attachment))
    return redirect(url_for("tickets.ticket_view", tid=tid))


def _save_upload(fileobj):
    """Unrestricted upload: no extension allowlist, no size cap, filename used
    verbatim (so `../` in the name writes outside uploads/). Returns stored name."""
    if not fileobj or not fileobj.filename:
        return None
    if is_vuln("unrestricted_upload"):
        # VULNERABLE: trust client filename entirely.
        dest = os.path.join(Config.UPLOAD_DIR, fileobj.filename)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        fileobj.save(dest)
        return fileobj.filename
    else:
        # HARDENED: sanitize name + allowlist extensions.
        from werkzeug.utils import secure_filename
        allowed = {".png", ".jpg", ".jpeg", ".pdf", ".txt"}
        name = secure_filename(fileobj.filename)
        ext = os.path.splitext(name)[1].lower()
        if ext not in allowed:
            return None
        fileobj.save(os.path.join(Config.UPLOAD_DIR, name))
        return name
