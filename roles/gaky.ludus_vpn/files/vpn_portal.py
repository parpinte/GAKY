#!/usr/bin/env python3
"""GAKY VPN self-service portal.

A user signs in with their VPN (== AD) credentials and downloads a ready-to-use
OpenVPN profile with their credentials embedded. Deliberately insecure (lab):
credentials are validated against the plaintext store and embedded into the .ovpn.
"""
import os
from flask import Flask, request, Response

CREDS = os.environ.get("VPN_CREDS", "/etc/openvpn/credentials")
PROFILE = os.environ.get("VPN_PROFILE", "/etc/openvpn/client/gaky.ovpn")
PORT = int(os.environ.get("VPN_PORTAL_PORT", "80"))

app = Flask(__name__)

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>GAKY VPN Portal</title>
<style>
body{font-family:system-ui,Arial,sans-serif;max-width:520px;margin:6vh auto;padding:0 1rem;color:#222}
h1{font-size:1.4rem} .card{border:1px solid #ddd;border-radius:10px;padding:1.5rem;box-shadow:0 1px 4px rgba(0,0,0,.06)}
label{display:block;margin:.6rem 0 .2rem;font-size:.9rem} input{width:100%;padding:.55rem;border:1px solid #ccc;border-radius:6px;box-sizing:border-box}
button{margin-top:1rem;width:100%;padding:.6rem;border:0;border-radius:6px;background:#0a7d33;color:#fff;font-size:1rem;cursor:pointer}
.err{color:#c00;margin:.5rem 0} .muted{color:#777;font-size:.85rem;margin-top:1rem}
</style></head>
<body><h1>GAKY Furnishings &mdash; Remote Access (VPN)</h1>
<div class="card"><p>Sign in with your GAKY account to download your personal VPN profile.</p>
{err}
<form method="post" action="/download">
<label>Username</label><input name="username" autofocus autocomplete="username">
<label>Password</label><input name="password" type="password" autocomplete="current-password">
<button type="submit">Download my VPN profile</button>
</form>
<p class="muted">Import the downloaded <code>.ovpn</code> into OpenVPN Connect, Tunnelblick, or <code>openvpn --config</code>.</p>
</div></body></html>"""


def check(user, pw):
    try:
        with open(CREDS) as f:
            for line in f:
                line = line.strip()
                if not line or ":" not in line:
                    continue
                cu, cp = line.split(":", 1)
                if cu == user and cp == pw:
                    return True
    except FileNotFoundError:
        pass
    return False


@app.route("/")
def index():
    return PAGE.replace("{err}", "")


@app.route("/download", methods=["POST"])
def download():
    user = (request.form.get("username") or "").strip()
    pw = request.form.get("password") or ""
    if not check(user, pw):
        return PAGE.replace("{err}", '<p class="err">Invalid username or password.</p>'), 401
    with open(PROFILE) as f:
        base = f.read()
    inline = "<auth-user-pass>\n%s\n%s\n</auth-user-pass>" % (user, pw)
    # Replace the bare `auth-user-pass` directive with an inline creds block so the
    # profile is ready to use without a separate credentials prompt/file.
    if "auth-user-pass\n" in base:
        prof = base.replace("auth-user-pass\n", inline + "\n", 1)
    else:
        prof = base.rstrip() + "\n" + inline + "\n"
    return Response(
        prof,
        mimetype="application/x-openvpn-profile",
        headers={"Content-Disposition": "attachment; filename=gaky-%s.ovpn" % user},
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)
