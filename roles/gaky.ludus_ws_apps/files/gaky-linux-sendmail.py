#!/usr/bin/env python3
"""gaky-linux-sendmail.py — headless mail sender for the Linux persona boxes.

GHOSTS' Linux email path used `thunderbird -compose`, which only opens a draft window and never
sends. This sends a real, well-formed message over SMTP submission (:587) as the persona, so mail
actually transmits (and shows in postfix / on the wire from the Linux box).

    gaky-linux-sendmail.py <to> <subject_b64> <body_b64>

The sender address + password are read from /opt/gaky/mail.conf (EMAIL=, PASSWORD=).
"""
import sys, smtplib, base64
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

def b64d(s):
    try:
        return base64.b64decode(s).decode("utf-8", "replace")
    except Exception:
        return s

def load_conf(path="/opt/gaky/mail.conf"):
    c = {}
    try:
        for line in open(path):
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1); c[k.strip()] = v.strip()
    except Exception:
        pass
    return c

def main():
    if len(sys.argv) < 3:
        return
    to = sys.argv[1].strip()
    subject = b64d(sys.argv[2]) if len(sys.argv) > 2 else ""
    body = b64d(sys.argv[3]) if len(sys.argv) > 3 else ""
    conf = load_conf()
    frm = conf.get("EMAIL"); pw = conf.get("PASSWORD")
    host = conf.get("HOST", "10.12.20.11"); port = int(conf.get("PORT", "587"))
    if not frm or not to:
        return
    m = EmailMessage()
    m["From"] = frm; m["To"] = to
    m["Subject"] = subject or "(no subject)"
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=frm.split("@")[-1])
    m.set_content(body or "")
    try:
        s = smtplib.SMTP(host, port, timeout=25)
        s.ehlo()
        try: s.starttls(); s.ehlo()          # opportunistic (server is STARTTLS-capable)
        except Exception: pass
        if pw:
            try: s.login(frm, pw)             # authenticated submission (like a real client)
            except Exception: pass            # fall back to permit_mynetworks relay if auth unsupported
        s.send_message(m)
        s.quit()
    except Exception:
        pass

if __name__ == "__main__":
    main()
