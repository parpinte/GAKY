#!/usr/bin/env python3
# ext-sendmail.py — send a message AS an external company contact TO a GAKY employee.
# Invoked by the GHOSTS/n8n "External World" timeline (Bash handler) so the whole external
# world is driven through GHOSTS. Connects DIRECTLY to GAKY's mail server (the final
# destination for gaky.eu), so GAKY/SOC sees a genuine inbound SMTP transaction from an
# external sender domain. Optionally binds a per-company source IP (Phase 2 IP variety);
# falls back to the default egress (router SNAT makes it look internet-sourced) if the IP
# is not a local alias.
#
# Args (base64 for subject/body/name to avoid shell-quoting issues, like gaky-linux-sendmail):
#   ext-sendmail.py <from_addr> <from_name_b64> <to_addr> <subject_b64> <body_b64> [source_ip] [in_reply_to]
import sys, base64, smtplib, socket, uuid, time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, formataddr

CONF = "/opt/gaky/extworld.conf"
def load_conf():
    c = {"GAKY_MX": "10.12.20.11", "GAKY_MX_PORT": "25"}
    try:
        for ln in open(CONF):
            ln = ln.strip()
            if ln and "=" in ln and not ln.startswith("#"):
                k, v = ln.split("=", 1); c[k.strip()] = v.strip()
    except Exception:
        pass
    return c

def b64d(s):
    if not s:
        return ""
    try:
        return base64.b64decode(s).decode("utf-8", "replace")
    except Exception:
        return s

def main():
    if len(sys.argv) < 6:
        print("usage: ext-sendmail.py from_addr from_name_b64 to_addr subject_b64 body_b64 [src_ip] [in_reply_to]")
        return 2
    from_addr = sys.argv[1]
    from_name = b64d(sys.argv[2])
    to_addr   = sys.argv[3]
    subject   = b64d(sys.argv[4]) or "(no subject)"
    body      = b64d(sys.argv[5]) or ""
    src_ip    = sys.argv[6] if len(sys.argv) > 6 and sys.argv[6] not in ("", "-") else None
    in_reply  = sys.argv[7] if len(sys.argv) > 7 and sys.argv[7] not in ("", "-") else None
    conf = load_conf()
    domain = from_addr.split("@", 1)[-1]

    msg = EmailMessage()
    msg["From"] = formataddr((from_name or from_addr, from_addr))
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=domain)
    if in_reply:
        msg["In-Reply-To"] = in_reply
        msg["References"] = in_reply
    msg.set_content(body)

    # Optional per-company source IP (Phase 2). Only bind if it is a local alias; else default.
    source_address = None
    if src_ip:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind((src_ip, 0)); s.close()
            source_address = (src_ip, 0)
        except OSError:
            source_address = None

    host = conf.get("GAKY_MX", "10.12.20.11"); port = int(conf.get("GAKY_MX_PORT", "25"))
    last = None
    for attempt in range(3):
        try:
            smtp = smtplib.SMTP(host, port, timeout=30, source_address=source_address)
            smtp.ehlo(domain)                      # HELO as the company's own domain
            smtp.send_message(msg)
            smtp.quit()
            print(f"sent from={from_addr} to={to_addr} via={host}:{port} src={src_ip or 'default'}")
            return 0
        except Exception as e:
            last = e; time.sleep(2)
    print(f"FAILED from={from_addr} to={to_addr}: {last}")
    return 1

if __name__ == "__main__":
    sys.exit(main())
