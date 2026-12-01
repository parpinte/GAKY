#!/usr/bin/env python3
"""GAKY inbox-reader — tiny HTTP helper the GHOSTS/n8n "reply to mail" flow calls to fetch a real
inbox email for a persona to reply to.

    GET /?user=<address>  ->  JSON {from_addr, from_name, subject, body, date, empty:false}
                              or  {empty:true}   when the inbox has nothing repliable

It reads the docker-mailserver maildirs directly (no IMAP auth needed) and returns a RANDOM
inbox message that is not itself a reply (skips "Re:" subjects, so replies don't loop). Listens
on :8899. Runs on the mail host; the maildir lives under the docker-mailserver mail-data mount.
"""
import os, json, random, re
from email.parser import BytesParser
from email import policy
from email.utils import parseaddr
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

MAILROOT = os.environ.get("GAKY_MAILROOT", "/opt/mailserver/dms/mail-data")

def _body(msg):
    try:
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition", "")):
                    return part.get_content()
            return ""
        return msg.get_content()
    except Exception:
        try:
            return (msg.get_payload(decode=True) or b"").decode("utf-8", "replace")
        except Exception:
            return ""

def pick_inbox(addr):
    local = addr.split("@")[0].strip().lower()
    domain = (addr.split("@")[1] if "@" in addr else "gaky.eu").strip().lower()
    base = os.path.join(MAILROOT, domain, local)
    files = []
    for sub in ("new", "cur"):
        d = os.path.join(base, sub)
        if os.path.isdir(d):
            files += [os.path.join(d, f) for f in os.listdir(d) if not f.startswith(".")]
    random.shuffle(files)
    for path in files:
        try:
            with open(path, "rb") as fh:
                msg = BytesParser(policy=policy.default).parse(fh)
        except Exception:
            continue
        subj = (msg.get("Subject") or "").strip()
        if re.match(r'^\s*re\s*:', subj, re.I):      # don't reply to replies -> avoid loops
            continue
        name, fromaddr = parseaddr(msg.get("From") or "")
        if not fromaddr:
            continue
        return {"from_addr": fromaddr, "from_name": (name or fromaddr.split("@")[0]),
                "subject": subj or "(no subject)", "date": (msg.get("Date") or ""),
                "body": (_body(msg) or "").strip()[:2000], "empty": False}
    return {"empty": True}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        user = (q.get("user", [""])[0] or "").strip()
        try:
            out = pick_inbox(user) if user else {"empty": True, "error": "no user"}
        except Exception as e:
            out = {"empty": True, "error": str(e)}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8899), Handler).serve_forever()
