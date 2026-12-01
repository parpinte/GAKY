#!/usr/bin/env python3
"""
Sync the weighted social graph into an n8n Data Table `social_edges`.

WHY: reading the graph over the GHOSTS API (GET /api/npcs/connections, 53KB) made the workflow depend
on ghosts-api, which leaks Postgres connections and intermittently 500s. An n8n Data Table lives in
n8n's OWN sqlite, so recipient selection keeps working even when ghosts-api (or ghosts-postgres) is
saturated -- and the weights become hand-editable in the n8n UI.

Source of truth stays `npc_social_connections` (produced by relationship-gen/project_to_ghosts.py).
RE-RUN THIS after any change to the graph.

Columns: src_sam, dst_sam, rel_type (string), weight (number)

Usage (on the ghosts box):  python3 sync_social_edges.py
Needs /tmp/n8n_key_dt = an n8n API key WITH dataTable:* scopes (the provisioner key has none).
"""
import json, subprocess, urllib.request, sys

API = "http://localhost:5678/api/v1"
KEY = open("/tmp/n8n_key_dt").read().strip()
TABLE = "social_edges"
# live table id (2026-08-21): wBHmUA5AHoimu4t2

# Updated 2026-11-22 to the current UUIDv7 roster: lhaddad was delinked from hq-ws-exec01 and a
# real r.beckers (CEO) NPC now holds it, so r.beckers is IN and lhaddad is OUT. Keep in sync with
# project_to_ghosts.py NPCS and the live roster (GET /api/npcs) or the CEO drops out of the graph.
ID2SAM = {
    "01a1b0db-eb36-7f83-a285-b2de5153bd08": "a.jelassi", "01a1b0db-eafc-72a3-adb1-f2b7fff693d6": "apetrov",
    "01a1b0db-eb3f-751f-b7d9-fb2decdea35d": "c.rizzo", "01a1b0db-eb18-7f4e-9847-beaa083a8df6": "dcohen",
    "01a1b0db-eb3b-76fc-973a-e01471979f77": "d.ricci", "01a1b0db-eb4b-75dc-bb3a-aca5afee1afe": "g.longo",
    "01a1b0db-ead8-7e99-b02f-413013ad3f64": "goconnor", "01a1b0db-eb0b-78b5-a47f-36113afd5fb7": "ikacem",
    "01a1b0db-eb31-7eb8-b858-38c8c8da3a4b": "r.beckers", "01a1b0db-eaf2-71b2-9315-c11d2ced57b1": "mchen",
    "01a1b0db-eab9-766e-8ef8-5e0e4e22a8c2": "mwebb", "01a1b0db-eb01-7bc7-b5f2-132aabda6d41": "psharma",
    "01a1b0db-eb45-7d1c-aeac-478352bef2fd": "r.galli",
}


def req(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    r = urllib.request.Request(API + path, data=data, method=method,
                               headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=90) as resp:
        body = resp.read()
        return json.loads(body) if body else {}


# ---- 1. read the canonical graph out of ghosts-postgres ----
sql = ("select npcid, connectednpcid, coalesce(distance,''), relationshipstatus "
       "from npc_social_connections;")
out = subprocess.run(
    ["docker", "exec", "-e", "PGPASSWORD=Scotty@@1!", "ghosts-postgres",
     "psql", "-U", "ghosts", "-d", "ghosts", "-tA", "-F", "|", "-c", sql],
    capture_output=True, text=True)
if out.returncode != 0:
    sys.exit("psql failed: " + out.stderr[:300])

rows = []
skipped = 0
for line in out.stdout.strip().splitlines():
    parts = line.split("|")
    if len(parts) != 4:
        continue
    src, dst, rel, w = parts
    s, d = ID2SAM.get(src.strip()), ID2SAM.get(dst.strip())
    if not s or not d:
        skipped += 1
        continue
    rows.append({"src_sam": s, "dst_sam": d, "rel_type": rel.strip() or "unknown",
                 "weight": float(w)})
print(f"read {len(rows)} edges from npc_social_connections (skipped {skipped} unmapped)")
if not rows:
    sys.exit("no edges -- aborting")

# ---- 2. (re)create the data table ----
existing = req("GET", "/data-tables")
existing = existing.get("data", existing) if isinstance(existing, dict) else existing
tid = next((t["id"] for t in existing if t["name"] == TABLE), None)
if tid:
    print(f"{TABLE} exists ({tid}) -- deleting for a clean resync")
    req("DELETE", f"/data-tables/{tid}")
created = req("POST", "/data-tables", {
    "name": TABLE,
    "columns": [{"name": "src_sam", "type": "string"}, {"name": "dst_sam", "type": "string"},
                {"name": "rel_type", "type": "string"}, {"name": "weight", "type": "number"}],
})
tid = created.get("id") or created.get("data", {}).get("id")
print(f"created {TABLE} id={tid}")

# ---- 3. insert rows (chunked) ----
n = 0
for i in range(0, len(rows), 50):
    chunk = rows[i:i + 50]
    req("POST", f"/data-tables/{tid}/rows", {"data": chunk})
    n += len(chunk)
print(f"inserted {n} rows")

check = req("GET", f"/data-tables/{tid}/rows?limit=1")
total = check.get("count", check.get("total", "?")) if isinstance(check, dict) else "?"
print(f"VERIFY: table {TABLE} id={tid} rows={total}")
print(f"\nDATA_TABLE_ID={tid}")
