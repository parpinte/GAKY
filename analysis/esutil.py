#!/usr/bin/env python3
"""
esutil.py -- shared Elasticsearch helpers + dataset taxonomy for the GAKY
dataset-analysis tooling.

Stdlib-only (urllib) on purpose: `collect.py` and `profile_baseline.py` must run
on a bare Python 3 with no `pip install`, whether on the analyst's Mac (reaching
the range over WireGuard) or on an in-range box.

Connection defaults target the live ELK box (VMID 178, 10.12.50.16:9200). These
are the lab's documented defaults (elastic/changeme) -- override with env vars:
    GAKY_ES_URL   (default http://10.12.50.16:9200)
    GAKY_ES_USER  (default elastic)
    GAKY_ES_PASS  (default changeme)
"""
from __future__ import annotations
import base64, gzip, json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone

ES_URL  = os.environ.get("GAKY_ES_URL",  "http://10.12.50.16:9200").rstrip("/")
ES_USER = os.environ.get("GAKY_ES_USER", "elastic")
ES_PASS = os.environ.get("GAKY_ES_PASS", "changeme")
_AUTH   = "Basic " + base64.b64encode(f"{ES_USER}:{ES_PASS}".encode()).decode()

# ---------------------------------------------------------------------------
# Dataset taxonomy. Groups are how `collect.py` decides what to pull and how
# `profile_baseline.py` decides what to check. Keep these in sync with reality
# via:  python3 profile_baseline.py --inventory-only
# ---------------------------------------------------------------------------

# Core security-relevant event sources -- the labelled dataset's backbone.
SECURITY = [
    "system.security",            # Windows Security channel (logon/AD/object-access)
    "system.system",
    "system.application",
    "windows.sysmon_operational", # Sysmon (process/net/dns/file/registry)
    "windows.powershell",
    "windows.powershell_operational",
    "web.gaky_access",            # labelled web attack surface (gaky_endpoint_id/_vuln_class)
    "wazuh.alerts",               # Wazuh HIDS alerts
    "suricata.eve",               # NIDS
    "system.auth",                # Linux auth (ssh/sudo)
    "system.syslog",              # Linux syslog
]

# Network-layer visibility (Zeek on the sensor + Packetbeat on the DMZ).
NETWORK = [
    "zeek.connection", "zeek.http", "zeek.dns", "zeek.ssl", "zeek.dce_rpc",
    "zeek.kerberos", "zeek.ntlm", "zeek.smb_mapping", "zeek.smb_files",
    "zeek.files", "zeek.weird", "zeek.smtp", "zeek.ssh", "zeek.notice",
    "zeek.software", "zeek.ntp", "zeek.known_services", "zeek.known_hosts",
    "network_traffic.flow", "network_traffic.http", "network_traffic.dns",
    "network_traffic.tls", "network_traffic.mysql", "network_traffic.icmp",
    "nginx.access", "nginx.stubstatus",
]

# High-volume host metrics -- the telemetry firehose. Excluded by default
# (windows.perfmon alone is tens of millions of docs/day); pull explicitly with
# --group metrics / --group all only when you actually need them.
METRICS = [
    "windows.perfmon", "windows.service",
    "system.process", "system.process.summary", "system.cpu", "system.memory",
    "system.network", "system.diskio", "system.filesystem", "system.fsstat",
    "system.load", "system.uptime", "system.socket_summary",
]

# Agent/fleet self-telemetry -- infrastructure, not part of the dataset.
MONITORING = [
    "elastic_agent", "elastic_agent.elastic_agent", "elastic_agent.filebeat",
    "elastic_agent.filebeat_input", "elastic_agent.metricbeat",
    "elastic_agent.packetbeat", "elastic_agent.fleet_server",
    "fleet_server.agent_status", "fleet_server.agent_versions",
]

GROUPS = {
    "security":   SECURITY,
    "network":    NETWORK,
    "metrics":    METRICS,
    "monitoring": MONITORING,
    "core":       SECURITY + NETWORK,          # default: the dataset-relevant sources
    "all":        SECURITY + NETWORK + METRICS + MONITORING,
}

# Windows datasets whose @timestamp has historically skewed (the Sysmon /
# clock-sync saga). Skew = @timestamp far ahead of event.ingested.
SKEW_WATCH = [
    "windows.sysmon_operational", "windows.powershell",
    "windows.powershell_operational", "system.security",
    "system.system", "system.application",
]

# Detection-alert indices (Kibana security alerts). Checked for the benign
# baseline: today these should be ~empty.
ALERT_INDEX = ".internal.alerts-security.alerts-default-*"


def resolve_group(name: str) -> list[str]:
    if name not in GROUPS:
        sys.exit(f"unknown group '{name}'. choose from: {', '.join(GROUPS)}")
    # de-dup, preserve order
    seen, out = set(), []
    for d in GROUPS[name]:
        if d not in seen:
            seen.add(d); out.append(d)
    return out


# ---------------------------------------------------------------------------
# Thin ES client
# ---------------------------------------------------------------------------
class ESError(RuntimeError):
    pass


def _req(path: str, body=None, method="GET", timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        ES_URL + path, data=data, method=method,
        headers={"Authorization": _AUTH, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        raise ESError(f"HTTP {e.code} on {method} {path}: {e.read()[:400].decode(errors='replace')}")
    except urllib.error.URLError as e:
        raise ESError(f"cannot reach {ES_URL} ({e.reason}). "
                      f"On the Mac this needs the WireGuard tunnel up (utun -> 10.12/16).")


def ping() -> dict:
    return _req("/")


def count(index: str, query: dict | None = None) -> int:
    body = {"query": query} if query else None
    return _req(f"/{index}/_count", body)["count"]


def search(index: str, body: dict, timeout=60) -> dict:
    return _req(f"/{index}/_search", body, timeout=timeout)


def dataset_index(ds: str) -> str:
    """Index pattern for a data_stream dataset."""
    # logs-* for everything we touch except pure metrics datasets.
    typ = "metrics" if (ds in METRICS or ds.startswith(("system.", "windows.perfmon",
                        "windows.service")) and ds not in SECURITY) else "logs"
    # system.* split across logs (security/syslog/auth/application/system) and
    # metrics (cpu/memory/...). Query both to be safe.
    return f"logs-{ds}-*,metrics-{ds}-*"


def range_filter(since: str, until: str) -> dict:
    return {"range": {"@timestamp": {"gte": since, "lte": until}}}


# ---- time helpers ---------------------------------------------------------
def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_start_iso() -> str:
    d = datetime.now(timezone.utc)
    return d.strftime("%Y-%m-%dT00:00:00Z")


def slugify_window(since: str, until: str) -> str:
    """A filesystem-safe label for a run directory, e.g. benign-2026-11-25."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return day


# ---- gzip NDJSON writer ---------------------------------------------------
class NdjsonGz:
    def __init__(self, path: str):
        self.path = path
        self.fh = gzip.open(path, "wt", encoding="utf-8")
        self.n = 0

    def write(self, doc: dict):
        self.fh.write(json.dumps(doc, separators=(",", ":")))
        self.fh.write("\n")
        self.n += 1

    def close(self):
        self.fh.close()
