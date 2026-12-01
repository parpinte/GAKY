"""
GAKY Furnishings — configuration.

Everything a real app should keep secret is deliberately visible here so the
app is realistically misconfigurable. In a LAB ONLY.

Vulnerability toggles: each VULNS[...] flag = True means the vulnerable code
path is active. Flip to False to serve the hardened path for the subset of
endpoints that implement one (useful for generating "attack blocked" telemetry
to contrast against "attack succeeded").
"""
import os


def _env(key, default):
    return os.environ.get(key, default)


class Config:
    # ---- Flask ----
    # debug=True is itself a vuln (Werkzeug console -> RCE). Controlled below.
    SECRET_KEY = _env("GAKY_SECRET_KEY", "gaky-dev-not-secret-123")  # weak, hardcoded
    DEBUG = _env("GAKY_DEBUG", "1") == "1"
    HOST = _env("GAKY_HOST", "0.0.0.0")
    PORT = int(_env("GAKY_PORT", "5000"))

    # ---- Database (MySQL / MariaDB) ----
    DB_HOST = _env("GAKY_DB_HOST", "127.0.0.1")
    DB_PORT = int(_env("GAKY_DB_PORT", "3306"))
    DB_USER = _env("GAKY_DB_USER", "gaky")
    DB_PASSWORD = _env("GAKY_DB_PASSWORD", "gakypass")
    DB_NAME = _env("GAKY_DB_NAME", "gaky")
    # If set, connect over a unix socket instead of TCP (used for local tests).
    DB_SOCKET = _env("GAKY_DB_SOCKET", "")

    # ---- Paths ----
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
    LOG_DIR = os.path.join(BASE_DIR, "logs")
    ACCESS_LOG = os.path.join(LOG_DIR, "gaky_access.log")
    VPN_OVPN_PATH = _env("GAKY_VPN_OVPN_PATH", os.path.join(BASE_DIR, "data", "gaky.ovpn"))

    # ---- "Secrets" a real B2B app might hold (sensitive data exposure targets) ----
    INTERNAL_API_KEY = "gaky_internal_5f3a9c2e"          # leaked via /debug and comments
    SUPPLIER_FEED_TOKEN = "SUP-TOKEN-0091-XY"
    JWT_SECRET = "jwtsecret"                              # trivially weak HMAC secret

    # ---- Vulnerability toggles ----
    # True  = vulnerable path active
    # False = hardened path (only implemented for the flagged core set; others
    #         remain vulnerable regardless — this is a target box by design).
    VULNS = {
        "sqli_login":        os.environ.get("V_SQLI_LOGIN", "1") == "1",
        "sqli_search":       os.environ.get("V_SQLI_SEARCH", "1") == "1",
        "cmd_injection":     os.environ.get("V_CMDI", "1") == "1",
        "path_traversal":    os.environ.get("V_LFI", "1") == "1",
        "unrestricted_upload": os.environ.get("V_UPLOAD", "1") == "1",
        "ssrf":              os.environ.get("V_SSRF", "1") == "1",
        "idor":              os.environ.get("V_IDOR", "1") == "1",
        "vpn_sqli":          os.environ.get("V_VPN_SQLI", "1") == "1",
        "vpn_idor":          os.environ.get("V_VPN_IDOR", "1") == "1",
        "vpn_open":          os.environ.get("V_VPN_OPEN", "1") == "1",
    }


def is_vuln(name: str) -> bool:
    """Return True if the vulnerable path for `name` is active."""
    return Config.VULNS.get(name, True)
