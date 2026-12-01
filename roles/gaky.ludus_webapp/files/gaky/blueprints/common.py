"""Shared helpers for blueprints."""
from flask import g, session
import db


def current_user():
    """Load the logged-in user into g.user (or None). Uses a plain session uid."""
    if "user" in g:
        return g.user
    uid = session.get("uid")
    g.user = None
    if uid is not None:
        g.user = db.query("SELECT * FROM users WHERE id=%s", (uid,), one=True)
    return g.user


def label(endpoint_id, vuln_class=None):
    """Tag this request for the JSON access log so attacks are self-labelling.

    endpoint_id -> matches an id in ground_truth.yaml
    vuln_class  -> OWASP-ish class string
    """
    g.endpoint_id = endpoint_id
    g.vuln_class = vuln_class
