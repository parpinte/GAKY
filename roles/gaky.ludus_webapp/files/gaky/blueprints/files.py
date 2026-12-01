"""
File download / serving.

Vulns:
  - Path traversal / LFI: /download?file=../../../../etc/passwd
  - Uploads served with their original content-type inferred by the browser,
    so an uploaded .html/.svg executes (stored XSS); combined with the LFI a
    dropped web payload becomes readable/servable.
"""
import mimetypes
import os
from flask import Blueprint, request, Response, abort, send_file

from config import Config, is_vuln
from .common import label

bp = Blueprint("files", __name__)


@bp.route("/download")
def download():
    """LFI / path traversal. `file` param joined to a base dir unsafely."""
    label("files.download", "path_traversal")
    fname = request.args.get("file", "")
    base = os.path.join(Config.BASE_DIR, "data")   # intended: invoices etc.

    if is_vuln("path_traversal"):
        # VULNERABLE: naive join, no normalization/containment check.
        target = os.path.join(base, fname)
        try:
            with open(target, "rb") as fh:
                data = fh.read()
        except Exception as e:
            return Response(f"error: {e}", status=404)
        ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
        return Response(data, mimetype=ctype)
    else:
        # HARDENED: resolve + ensure the path stays under base.
        target = os.path.realpath(os.path.join(base, fname))
        if not target.startswith(os.path.realpath(base) + os.sep):
            abort(403)
        if not os.path.isfile(target):
            abort(404)
        return send_file(target)


@bp.route("/uploads/<path:name>")
def serve_upload(name):
    """Serve uploaded files. Content-type sniffed from extension, so an
    uploaded HTML/SVG runs in the victim's browser (stored XSS delivery)."""
    label("files.serve_upload", "xss_stored")
    target = os.path.join(Config.UPLOAD_DIR, name)
    if not os.path.isfile(target):
        abort(404)
    ctype = mimetypes.guess_type(target)[0] or "text/html"  # defaults to HTML
    with open(target, "rb") as fh:
        return Response(fh.read(), mimetype=ctype)
