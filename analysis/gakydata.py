#!/usr/bin/env python3
"""
gakydata.py -- shared loaders for the exported snapshots + the GAKY roster.

Used by characterize / label_quality / realism / causality / social_graph. Reads
the gzipped NDJSON a `collect.py` run produced (so analysis is offline and
reproducible), and maps usernames -> department from the two roster CSVs.

Everything returns pandas DataFrames with flat, analysis-ready columns.
"""
from __future__ import annotations
import csv, glob, gzip, json, os
from datetime import datetime, timezone
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
DATA = os.path.join(PROJECT, "data")

# Department palette (stable, colour-blind-friendly-ish) for figures.
DEPT_COLORS = {
    "IT": "#4C78A8", "HR": "#F58518", "Finance": "#54A24B", "Dev": "#B279A2",
    "SOC": "#E45756", "Exec": "#72B7B2", "Management": "#72B7B2",
    "Helpdesk": "#9D755D", "Sales": "#EECA3B", "Operations": "#BAB0AC",
    "Legal": "#D67195", "Manufacturing": "#8C6D31", "Mobilia": "#637939",
    "Unknown": "#BBBBBB",
}


# ---------------------------------------------------------------------------
# snapshot discovery
# ---------------------------------------------------------------------------
def find_snapshot(label: str | None = None, run: str | None = None) -> str:
    if run:
        return run
    pat = os.path.join(DATA, f"{label}-*" if label else "*-*")
    cands = [d for d in glob.glob(pat) if os.path.isdir(d)
             and os.path.exists(os.path.join(d, "manifest.json"))]
    if not cands:
        raise FileNotFoundError(f"no snapshot under {DATA} (run collect.py first)")
    return sorted(cands)[-1]


def manifest(snap: str) -> dict:
    with open(os.path.join(snap, "manifest.json")) as f:
        return json.load(f)


def iter_ndjson(snap: str, dataset: str):
    path = os.path.join(snap, f"{dataset}.ndjson.gz")
    if not os.path.exists(path):
        return
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _ts(d):
    t = d.get("@timestamp")
    return pd.to_datetime(t, utc=True) if t else pd.NaT


# ---------------------------------------------------------------------------
# roster -> department map
# Authoritative source is relationship-gen/out/identities.json (all 65 users,
# every domain, + behavioural model). The two HQ CSVs are a fallback.
# ---------------------------------------------------------------------------
_DEPT_CACHE = None
_IDENT_CACHE = None

# normalise department synonyms onto the palette
_DEPT_NORM = {"Management": "Exec", "Executive": "Exec", "Design": "Mobilia"}


def identities() -> dict:
    """lower(sam) -> full identity record from identities.json (dept, title,
    seniority, manager_sam, ad_groups, latency, curve, domain, ...)."""
    global _IDENT_CACHE
    if _IDENT_CACHE is not None:
        return _IDENT_CACHE
    p = os.path.join(PROJECT, "relationship-gen", "out", "identities.json")
    m = {}
    if os.path.exists(p):
        for rec in json.load(open(p)):
            sam = (rec.get("sam") or "").strip().lower()
            if sam:
                m[sam] = rec
    _IDENT_CACHE = m
    return m


def relationships() -> list:
    """Parse the designed social graph from relationships.sql.
    Returns list of {src, dst, rel_type, weight}."""
    import re
    p = os.path.join(PROJECT, "relationship-gen", "out", "relationships.sql")
    out = []
    if not os.path.exists(p):
        return out
    rx = re.compile(r"VALUES\s*\('([^']+)','([^']+)','([^']+)',([0-9.]+)\)")
    for line in open(p):
        m = rx.search(line)
        if m:
            out.append({"src": m.group(1).lower(), "dst": m.group(2).lower(),
                        "rel_type": m.group(3), "weight": float(m.group(4))})
    return out


def roster() -> dict:
    """lower(sam) -> {dept, title, first, last}. identities.json first, then the
    HQ CSVs (users.csv / employees.csv / ghosts users.csv)."""
    global _DEPT_CACHE
    if _DEPT_CACHE is not None:
        return _DEPT_CACHE
    m = {}
    for sam, rec in identities().items():
        dn = (rec.get("display_name") or "").split()
        m[sam] = {"dept": (rec.get("department") or "Unknown").strip(),
                  "title": rec.get("title", ""),
                  "first": dn[0] if dn else "", "last": dn[-1] if len(dn) > 1 else ""}
    for path, keys in [
        (os.path.join(PROJECT, "users.csv"), ("sam", "department", "title", "first_name", "last_name")),
        (os.path.join(PROJECT, "roles/gaky.ludus_ghosts/files/users.csv"),
         ("sam", "department", "title", "first_name", "last_name")),
        (os.path.join(PROJECT, "employees.csv"),
         ("SamAccountName", "Department", "Title", "FirstName", "LastName")),
    ]:
        if not os.path.exists(path):
            continue
        for r in csv.DictReader(open(path)):
            sam = (r.get(keys[0]) or "").strip().lower()
            if sam and sam not in m:
                m[sam] = {"dept": (r.get(keys[1]) or "Unknown").strip(),
                          "title": r.get(keys[2], ""), "first": r.get(keys[3], ""),
                          "last": r.get(keys[4], "")}
    _DEPT_CACHE = m
    return m


def dept_of(user: str) -> str:
    if not user:
        return "Unknown"
    info = roster().get(user.strip().lower())
    if info:
        d = info["dept"]
        return _DEPT_NORM.get(d, d)
    return "Unknown"


_BUILTIN = {"system", "local service", "network service", "anonymous logon", "-",
            "guest", "defaultaccount", "wdagutilityaccount", "localaccount",
            "localuser", "localservice", "networkservice", "administrators",
            "backup operators", "font driver host", "administrator", "iusr"}


def normalize_user(user: str) -> str:
    """Canonical sam: lowercased, domain stripped from both UPN (name@dom) and
    down-level (DOM\\name) forms. Keeps a trailing $ so machine accounts in UPN
    form are still detectable."""
    if not user:
        return ""
    u = user.strip().lower()
    if "\\" in u:
        u = u.split("\\")[-1]
    if "@" in u:
        u = u.split("@")[0]
    return u


def is_machine_or_system(user: str) -> bool:
    u = normalize_user(user)
    if not u:
        return True
    if u.endswith("$"):
        return True
    if u in _BUILTIN:
        return True
    if " " in u:                       # group-like ("backup operators") pseudo-users
        return True
    if u.startswith(("dwm-", "umfd-")):
        return True
    return False


# ---------------------------------------------------------------------------
# typed loaders
# ---------------------------------------------------------------------------
def load_security(snap: str) -> pd.DataFrame:
    """Windows Security channel, flattened. One row per event with the fields
    the auth/share graph + causality need."""
    rows = []
    for d in iter_ndjson(snap, "system.security"):
        ev = d.get("event", {}) or {}
        wl = d.get("winlog", {}) or {}
        ed = wl.get("event_data", {}) or {}
        host = (d.get("host", {}) or {}).get("name")
        rows.append({
            "ts": d.get("@timestamp"),
            "code": str(ev.get("code") or wl.get("event_id") or ""),
            "host": host,
            "target_user": ed.get("TargetUserName"),
            "subject_user": ed.get("SubjectUserName"),
            "logon_type": ed.get("LogonType"),
            "src_ip": ed.get("IpAddress"),
            "workstation": ed.get("WorkstationName"),
            "target_domain": ed.get("TargetDomainName"),
            "share": ed.get("ShareName"),
            "rel_target": ed.get("RelativeTargetName"),
            "service": ed.get("ServiceName"),
            "process": ed.get("ProcessName"),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df


def load_sysmon(snap: str) -> pd.DataFrame:
    """Sysmon, flattened. The managed integration normalises to ECS
    (process.executable, user.name, destination.ip, ...); we read those with a
    fallback to the raw winlog.event_data names."""
    rows = []
    for d in iter_ndjson(snap, "windows.sysmon_operational"):
        ev = d.get("event", {}) or {}
        proc = d.get("process", {}) or {}
        parent = proc.get("parent", {}) or {}
        usr = d.get("user", {}) or {}
        dest = d.get("destination", {}) or {}
        dns = d.get("dns", {}) or {}
        ed = (d.get("winlog", {}) or {}).get("event_data", {}) or {}
        rows.append({
            "ts": d.get("@timestamp"),
            "code": str(ev.get("code") or ""),
            "host": (d.get("host", {}) or {}).get("name"),
            "user": (usr.get("name") if isinstance(usr, dict) else None) or ed.get("User"),
            "image": proc.get("executable") or ed.get("Image"),
            "process_name": proc.get("name"),
            "parent_image": parent.get("executable") or ed.get("ParentImage"),
            "cmdline": proc.get("command_line") or ed.get("CommandLine"),
            "dest_ip": dest.get("ip") or ed.get("DestinationIp"),
            "dest_port": dest.get("port") or ed.get("DestinationPort"),
            "query": (dns.get("question", {}) or {}).get("name") or ed.get("QueryName"),
            "target_filename": (d.get("file", {}) or {}).get("path") or ed.get("TargetFilename"),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df


def load_web(snap: str) -> pd.DataFrame:
    rows = []
    for d in iter_ndjson(snap, "web.gaky_access"):
        rows.append({
            "ts": d.get("@timestamp"),
            "src_ip": d.get("src_ip"),
            "method": d.get("method"),
            "path": d.get("path"),
            "endpoint": d.get("gaky_endpoint_id"),
            "vuln_class": d.get("gaky_vuln_class"),
            "status": (d.get("http", {}) or {}).get("response", {}).get("status_code")
                      if isinstance(d.get("http"), dict) else d.get("status"),
            "session": d.get("session_id"),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df


def load_mail_edges(snap: str) -> pd.DataFrame:
    """Email sender->recipient edges (from the mail box postfix log, written by
    collect_mail.py as mail_edges.csv). Columns: from, to, count."""
    p = os.path.join(snap, "mail_edges.csv")
    if not os.path.exists(p):
        return pd.DataFrame(columns=["from", "to", "count"])
    return pd.read_csv(p)


def load_ghosts(snap: str):
    """GHOSTS pipeline data written by collect_ghosts.py. Returns
    (updates, history) DataFrames with parsed `createdutc` and a `machine` name
    column, or empty frames if absent."""
    mp = os.path.join(snap, "ghosts_machines.csv")
    machines = {}
    if os.path.exists(mp):
        machines = {r["id"]: r["name"] for r in csv.DictReader(open(mp))}
    def _load(fn, cols):
        p = os.path.join(snap, fn)
        if not os.path.exists(p):
            return pd.DataFrame(columns=cols + ["machine"])
        df = pd.read_csv(p)
        df["createdutc"] = pd.to_datetime(df["createdutc"], format="ISO8601")
        df["machine"] = df["machineid"].map(machines)
        return df
    return (_load("ghosts_updates.csv", ["machineid", "createdutc", "status", "type"]),
            _load("ghosts_history.csv", ["machineid", "createdutc", "handler", "command"]))


def ghosts_latency(updates, history, max_s=1800):
    """For each dispatch, the first execution on the same machine before the next
    dispatch there. Returns a DataFrame (machine, handler, dispatch, exec, latency_s)."""
    rows = []
    if updates.empty or history.empty:
        return pd.DataFrame(columns=["machine", "handler", "dispatch", "exec", "latency_s"])
    for m, g in updates.sort_values("createdutc").groupby("machineid"):
        times = g["createdutc"].tolist()
        h = history[history.machineid == m].sort_values("createdutc")
        for i, t0 in enumerate(times):
            t1 = times[i + 1] if i + 1 < len(times) else pd.Timestamp.max
            nxt = h[(h.createdutc >= t0) & (h.createdutc < t1)]
            if len(nxt):
                e = nxt.iloc[0]
                rows.append({"machine": g.iloc[0].get("machine"), "handler": e["handler"],
                             "dispatch": t0, "exec": e["createdutc"],
                             "latency_s": (e["createdutc"] - t0).total_seconds()})
    df = pd.DataFrame(rows)
    return df[(df.latency_s >= 0) & (df.latency_s < max_s)] if not df.empty else df


def ensure_outdirs(snap: str):
    for sub in ("figures", "tables"):
        os.makedirs(os.path.join(snap, sub), exist_ok=True)
    return os.path.join(snap, "figures"), os.path.join(snap, "tables")


def savefig(fig, snap, name):
    figdir, _ = ensure_outdirs(snap)
    p = os.path.join(figdir, name)
    fig.savefig(p, dpi=140, bbox_inches="tight")
    return p
