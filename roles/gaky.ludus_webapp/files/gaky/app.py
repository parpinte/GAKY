"""
GAKY Furnishings — deliberately vulnerable B2B storefront + help desk.

FOR ISOLATED CYBER-RANGE USE ONLY. Every request is logged as a JSON line to
logs/gaky_access.log (and stdout) with a `gaky_endpoint_id` field that maps to
ground_truth.yaml, so attack traffic is self-labelling for your correlation
pipeline.
"""
import json
import logging
import os
import time
from logging.handlers import RotatingFileHandler

from flask import Flask, g, request, render_template, jsonify, Response

from config import Config
import db


# --------------------------------------------------------------------------- #
#  Structured access logging (ND-JSON -> Filebeat -> Elasticsearch)
# --------------------------------------------------------------------------- #
def _setup_access_logger():
    os.makedirs(Config.LOG_DIR, exist_ok=True)
    logger = logging.getLogger("gaky.access")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        fh = RotatingFileHandler(Config.ACCESS_LOG, maxBytes=20_000_000, backupCount=5)
        fh.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(fh)
        sh = logging.StreamHandler()
        sh.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(sh)
    return logger


ACCESS_LOG = _setup_access_logger()


def create_app():
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(Config)
    app.secret_key = Config.SECRET_KEY
    os.makedirs(Config.UPLOAD_DIR, exist_ok=True)

    app.teardown_appcontext(db.close_db)

    @app.template_filter("money")
    def _money(v):
        # Formats real prices; passes injected/non-numeric values through so a
        # SQLi UNION dump renders as data instead of throwing a 500.
        try:
            return "%.2f" % float(v)
        except (TypeError, ValueError):
            return v if v is not None else "—"

    # ---- request timing + JSON access log ----
    @app.before_request
    def _start_timer():
        g._t0 = time.time()
        # Cache the raw request body BEFORE any view consumes the form stream, so the
        # access log can record POST/PUT/PATCH payloads (e.g. command-injection / SSTI
        # strings). Reading with cache=True keeps request.form working in the views.
        if request.method in ("POST", "PUT", "PATCH"):
            try:
                g._raw_body = request.get_data(cache=True, as_text=True) or ""
            except Exception:
                g._raw_body = ""
        # populate g.user for templates/nav
        from blueprints.common import current_user
        current_user()

    @app.after_request
    def _log_request(resp):
        if request.path in ("/nginx_status", "/health", "/favicon.ico"):
            return resp
        try:
            body_preview = ""
            if request.method in ("POST", "PUT", "PATCH"):
                body_preview = (g.get("_raw_body") or "")[:512]
            record = {
                "@timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "src_ip": request.headers.get("X-Forwarded-For", request.remote_addr),
                "method": request.method,
                "path": request.path,
                "query": request.query_string.decode("utf-8", "replace")[:512],
                "body": body_preview,
                "status": resp.status_code,
                "user": (g.get("user") or {}).get("username") if g.get("user") else None,
                "session_id": request.cookies.get("session", "")[:16],
                "user_agent": request.headers.get("User-Agent", "")[:256],
                "referer": request.headers.get("Referer", "")[:256],
                "duration_ms": round((time.time() - g.get("_t0", time.time())) * 1000, 1),
                # label hook: routes set g.endpoint_id; falls back to Flask endpoint
                "gaky_endpoint_id": g.get("endpoint_id") or (request.endpoint or "unknown"),
                "gaky_vuln_class": g.get("vuln_class"),
            }
            ACCESS_LOG.info(json.dumps(record))
        except Exception:  # never let logging break the app
            pass

        # Missing security headers is itself a misconfig; we add none on purpose.
        # Verbose server banner (info disclosure):
        resp.headers["Server"] = "GAKY-web/1.4 (Werkzeug)"
        return resp

    # ---- verbose error handler (info disclosure; debug console handled by Flask) ----
    @app.errorhandler(500)
    def _err500(e):
        import traceback
        tb = traceback.format_exc()
        # Leak stack traces even outside debug mode.
        return render_template("error.html", code=500,
                               detail=tb if Config.DEBUG else str(e)), 500

    @app.errorhandler(404)
    def _err404(e):
        return render_template("error.html", code=404, detail=request.path), 404

    # ---- register blueprints ----
    from blueprints.storefront import bp as storefront_bp
    from blueprints.auth import bp as auth_bp
    from blueprints.tickets import bp as tickets_bp
    from blueprints.files import bp as files_bp
    from blueprints.admin import bp as admin_bp
    from blueprints.api import bp as api_bp
    from blueprints.b2b import bp as b2b_bp

    app.register_blueprint(storefront_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(tickets_bp)
    app.register_blueprint(files_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(api_bp, url_prefix="/api/v1")
    app.register_blueprint(b2b_bp, url_prefix="/b2b")

    # ---- top-level misc routes ----
    @app.route("/")
    def index():
        rows = db.query("SELECT * FROM products ORDER BY id LIMIT 6")
        return render_template("index.html", products=rows)

    @app.route("/robots.txt")
    def robots():
        # Leaks sensitive paths (recon aid / misconfig).
        return Response(
            "User-agent: *\nDisallow: /admin\nDisallow: /debug\n"
            "Disallow: /.git\nDisallow: /backup.sql\n",
            mimetype="text/plain",
        )

    @app.route("/debug")
    def debug_info():
        # Sensitive data / config exposure (A05/A02).
        return jsonify({
            "app": "GAKY", "version": "1.4",
            "internal_api_key": Config.INTERNAL_API_KEY,
            "supplier_feed_token": Config.SUPPLIER_FEED_TOKEN,
            "jwt_secret": Config.JWT_SECRET,
            "db": {"host": Config.DB_HOST, "user": Config.DB_USER,
                   "password": Config.DB_PASSWORD, "name": Config.DB_NAME},
            "debug_mode": Config.DEBUG,
        })

    @app.route("/backup.sql")
    def backup_leak():
        # Exposed DB backup (misconfig). Serves the live schema+seed.
        path = os.path.join(Config.BASE_DIR, "schema.sql")
        with open(path) as fh:
            return Response(fh.read(), mimetype="text/plain")

    @app.route("/.git/config")
    def git_leak():
        # Exposed VCS metadata (misconfig / recon).
        return Response(
            "[core]\n\trepositoryformatversion = 0\n"
            "[remote \"origin\"]\n\turl = git@git.gaky.lab:web/gaky-shop.git\n",
            mimetype="text/plain",
        )

    @app.route("/greeting")
    def greeting():
        # Server-Side Template Injection (A03 -> RCE): user input is concatenated
        # into a Jinja template string and rendered. e.g. ?name={{7*7}} -> 49,
        # ?name={{ cycler.__init__.__globals__.os.popen('id').read() }} -> RCE.
        from flask import render_template_string
        name = request.args.get("name", "guest")
        g.endpoint_id = "misc.greeting"
        g.vuln_class = "ssti"
        return render_template_string(
            "<h2>Welcome, " + name + "!</h2>"
            "<p>Thanks for visiting GAKY Furnishings.</p>")

    @app.route("/go")
    def go():
        # Open redirect (A01): the target is used verbatim with no allow-list,
        # so /go?url=https://evil.example phishes off a trusted gaky.eu link.
        from flask import redirect
        g.endpoint_id = "misc.go"
        g.vuln_class = "open_redirect"
        return redirect(request.args.get("url", "/"))

    return app


app = create_app()

if __name__ == "__main__":
    # debug=True keeps the Werkzeug interactive console (RCE) — intentional.
    # use_reloader=False: under systemd the reloader subprocess doesn't survive a
    # `systemctl restart`, which would leave the service dead. The debugger/console
    # (the actual vuln) is unaffected by disabling the reloader.
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG,
            use_reloader=False, threaded=True)
