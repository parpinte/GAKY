#!/usr/bin/env python3
"""
collect_ghosts.py -- pull the GHOSTS generation-pipeline data for a snapshot.

The Model-D causal workflow (n8n) dispatches timelines to GHOSTS; the client
polls and executes them on the hosts. GHOSTS records the dispatch in
`machine_updates` (createdutc) and the execution in `history_timeline`
(createdutc), so the dispatch->execution latency is the pipeline's end-to-end
"workflow run -> action on the machine" delay. This helper pulls both tables
(+ the machine id->name map) from the GHOSTS postgres via the Proxmox guest
agent and writes ghosts_{updates,history,machines}.csv into the snapshot.

Credentials from the environment (never hard-code them):
    PVE_HOST, PVE_NODE (default proxmox02), PVE_USER, PVE_PASS
    GHOSTS_VMID (default 181)

Usage:  python3 collect_ghosts.py --run ../data/benign-2026-11-25 [--since 2026-11-25]
"""
from __future__ import annotations
import argparse, csv, os, ssl, json, time, urllib.request, urllib.parse

H = os.environ.get("PVE_HOST"); NODE = os.environ.get("PVE_NODE", "proxmox02")
U = os.environ.get("PVE_USER"); P = os.environ.get("PVE_PASS")
VMID = os.environ.get("GHOSTS_VMID", "181")
_ctx = ssl.create_default_context(); _ctx.check_hostname = False; _ctx.verify_mode = ssl.CERT_NONE


def _api(path, data=None, tok=None, csrf=None, doseq=False):
    d = urllib.parse.urlencode(data, doseq=doseq).encode() if data else None
    r = urllib.request.Request(H + "/api2/json" + path, data=d, method="POST" if d else "GET")
    if tok: r.add_header("Cookie", "PVEAuthCookie=" + tok)
    if csrf: r.add_header("CSRFPreventionToken", csrf)
    return json.load(urllib.request.urlopen(r, context=_ctx))


def guest_bash(cmd, timeout=120):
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
    ap.add_argument("--since", default="2026-11-25", help="createdutc lower bound (date or ts)")
    args = ap.parse_args()
    if not all([H, U, P]):
        raise SystemExit("set PVE_HOST / PVE_USER / PVE_PASS (+ optional PVE_NODE, GHOSTS_VMID)")
    since = args.since
    pg = "docker exec ghosts-postgres psql -U ghosts -d ghosts -tA -F'|' -c"
    cmd = (
        f'echo "#MACHINES"; {pg} "select id, name from machines;"; '
        f'echo "#UPDATES"; {pg} "select machineid, createdutc, status, type from machine_updates '
        f"where createdutc >= '{since}' order by createdutc;\"; "
        f'echo "#HISTORY"; {pg} "select machineid, createdutc, handler, '
        f"regexp_replace(left(command,120),E'[\\n\\r\\t]',' ','g') from history_timeline "
        f"where createdutc >= '{since}' order by createdutc;\"")
    out = guest_bash(cmd, timeout=150)

    sec = {"MACHINES": [], "UPDATES": [], "HISTORY": []}
    cur = None
    for line in out.splitlines():
        if line.startswith("#"):
            cur = line[1:]; continue
        if cur and "|" in line:
            sec[cur].append(line.split("|"))

    def write(name, rows, header):
        with open(os.path.join(args.run, name), "w", newline="") as f:
            w = csv.writer(f); w.writerow(header)
            for r in rows:
                w.writerow(r[:len(header)-1] + ["|".join(r[len(header)-1:])] if len(r) > len(header) else r)

    with open(os.path.join(args.run, "ghosts_machines.csv"), "w", newline="") as f:
        csv.writer(f).writerows([["id", "name"]] + [r[:2] for r in sec["MACHINES"] if len(r) >= 2])
    with open(os.path.join(args.run, "ghosts_updates.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["machineid", "createdutc", "status", "type"])
        w.writerows([r[:4] for r in sec["UPDATES"] if len(r) >= 4])
    with open(os.path.join(args.run, "ghosts_history.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["machineid", "createdutc", "handler", "command"])
        for r in sec["HISTORY"]:
            if len(r) >= 4:
                w.writerow([r[0], r[1], r[2], "|".join(r[3:])])
    print(f"wrote ghosts_{{machines,updates,history}}.csv to {args.run}: "
          f"{len(sec['MACHINES'])} machines, {len(sec['UPDATES'])} dispatches, {len(sec['HISTORY'])} executions")


if __name__ == "__main__":
    main()
