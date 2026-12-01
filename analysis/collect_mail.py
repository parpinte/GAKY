#!/usr/bin/env python3
"""
collect_mail.py -- build the email interaction edge list for a snapshot.

The mail server (docker-mailserver, VM 174) keeps its postfix log INSIDE the
container, so it is not in Elasticsearch. This helper pulls the postfix envelope
lines via the Proxmox guest agent, joins sender->recipient by queue id, and
writes <snapshot>/mail_edges.csv (columns: from, to, count) -- the input for the
email interaction graph in the analysis notebook.

Credentials come from the environment (never hard-code them in the repo):
    PVE_HOST   e.g. https://<proxmox-ip>:8006
    PVE_NODE   e.g. proxmox02
    PVE_USER   e.g. <user>@pam
    PVE_PASS   Proxmox password
    MAIL_VMID  mail VM id (default 174)

Usage:  python3 collect_mail.py --run ../data/benign-2026-11-25
"""
from __future__ import annotations
import argparse, csv, os, re, ssl, json, time, urllib.request, urllib.parse
from collections import defaultdict

H = os.environ.get("PVE_HOST"); NODE = os.environ.get("PVE_NODE", "proxmox02")
U = os.environ.get("PVE_USER"); P = os.environ.get("PVE_PASS")
VMID = os.environ.get("MAIL_VMID", "174")
_ctx = ssl.create_default_context(); _ctx.check_hostname = False; _ctx.verify_mode = ssl.CERT_NONE


def _api(path, data=None, tok=None, csrf=None, doseq=False):
    d = urllib.parse.urlencode(data, doseq=doseq).encode() if data else None
    r = urllib.request.Request(H + "/api2/json" + path, data=d, method="POST" if d else "GET")
    if tok: r.add_header("Cookie", "PVEAuthCookie=" + tok)
    if csrf: r.add_header("CSRFPreventionToken", csrf)
    return json.load(urllib.request.urlopen(r, context=_ctx))


def guest_bash(cmd, timeout=90):
    t = _api("/access/ticket", {"username": U, "password": P})["data"]
    tok, csrf = t["ticket"], t["CSRFPreventionToken"]
    data = [("command", "/bin/bash"), ("command", "-lc"), ("command", cmd)]
    pid = _api(f"/nodes/{NODE}/qemu/{VMID}/agent/exec", data, tok=tok, csrf=csrf, doseq=True)["data"]["pid"]
    for _ in range(timeout):
        s = _api(f"/nodes/{NODE}/qemu/{VMID}/agent/exec-status?pid={pid}", tok=tok)["data"]
        if s.get("exited"):
            return s.get("out-data", "") + s.get("err-data", "")
        time.sleep(1)
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--logs", default="mail.log mail.log.1",
                    help="postfix log files inside the container to scan")
    args = ap.parse_args()
    if not all([H, U, P]):
        raise SystemExit("set PVE_HOST / PVE_USER / PVE_PASS (and optionally PVE_NODE, MAIL_VMID)")

    cmd = ("c=$(docker ps --format '{{.Names}}' | grep -i mail | head -1); "
           f"docker exec \"$c\" sh -c 'cat {args.logs} 2>/dev/null' 2>/dev/null "
           r"| grep -hoE '[0-9A-F]{6,}: (from|to)=<[^>]*>'")
    out = guest_bash("cd /var/log/mail 2>/dev/null; " + cmd, timeout=120)

    qf, qt = {}, defaultdict(list)
    for line in out.splitlines():
        m = re.match(r"([0-9A-F]+): (from|to)=<([^>]*)>", line.strip())
        if not m:
            continue
        qid, kind, addr = m.groups()
        if not addr:
            continue
        (qf.__setitem__(qid, addr.lower()) if kind == "from" else qt[qid].append(addr.lower()))
    edges = defaultdict(int)
    for qid, frm in qf.items():
        for to in qt.get(qid, []):
            if frm != to:
                edges[(frm, to)] += 1
    outp = os.path.join(args.run, "mail_edges.csv")
    with open(outp, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["from", "to", "count"])
        for (a, b), n in sorted(edges.items(), key=lambda x: -x[1]):
            w.writerow([a, b, n])
    print(f"wrote {outp}: {len(edges)} edges, {sum(edges.values())} messages")


if __name__ == "__main__":
    main()
