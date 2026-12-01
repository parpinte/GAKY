#!/usr/bin/env python3
"""
enrich-npcs.py — give every existing GHOSTS NPC a FULL Animator profile (photo, address, birthdate,
education, employment, family, finances, mentalHealth, motivationalProfile, insiderThreat, ...) WHILE
keeping its identity, attributes (job_role/department/personality/company/external/...), machine link,
knowledge ledger and connections.

Why in-place: there is no "update NPC" API, and POSTing a new NPC would mint a new id and orphan the
knowledge/connections/machineid. So we generate a throwaway rich NPC, overlay our identity+attributes
onto its profile, then WRITE the merged profile back into the SAME npcs.id via a Postgres UPDATE.

SAFE: updates existing NPCs in place by exact id; the only DELETEs are the throwaways THIS run just
generated (tracked by their exact ids). It never lists-and-deletes. Run on the ghosts box.
  GHOSTS_API=http://localhost:5000 PG_CONTAINER=ghosts-postgres python3 enrich-npcs.py
Options: FORCE=1 re-enrich even NPCs that already have a photo (default: skip already-enriched).
"""
import os, json, sys, subprocess, urllib.request, urllib.error, time

API = os.environ.get("GHOSTS_API", "http://localhost:5000").rstrip("/")
PG  = os.environ.get("PG_CONTAINER", "ghosts-postgres")
FORCE = os.environ.get("FORCE", "0") == "1"

def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode(); return r.status, (json.loads(raw) if raw.strip() and raw.strip()[0] in "[{" else raw)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:200]
    except Exception as e:
        return None, str(e)

def psql(sql):
    for pfx in (["sudo", "docker"], ["docker"]):
        try:
            p = subprocess.run(pfx + ["exec", "-i", PG, "psql", "-U", "ghosts", "-d", "ghosts", "-v", "ON_ERROR_STOP=1"],
                               input=sql.encode(), capture_output=True, timeout=120)
            if p.returncode == 0:
                return p.stdout.decode()
            sys.stderr.write(p.stderr.decode()[:300] + "\n")
        except FileNotFoundError:
            continue
    return None

st, lst = api("GET", "/api/npcs/list")
if st != 200 or not isinstance(lst, list):
    sys.exit(f"could not list NPCs: {st} {lst}")

stmts, enriched, skipped, failed = [], 0, 0, 0
for item in lst:
    nid = item.get("id")
    if not nid:
        continue
    _, det = api("GET", f"/api/npcs/{nid}")
    cur = (det or {}).get("npcProfile") or {}
    if not cur.get("email"):
        skipped += 1; continue
    if cur.get("photoLink") and not FORCE:           # already enriched
        skipped += 1; continue

    s2, gen = api("POST", "/api/npcsgenerate/one", {})
    rich = (gen or {}).get("npcProfile") if isinstance(gen, dict) else None
    tid = (gen or {}).get("id") if isinstance(gen, dict) else None
    if not rich:
        failed += 1
        print(f"  ! generate failed for {cur.get('email')}: {s2}")
        continue

    # overlay OUR identity + attributes onto the rich profile (ours win); keep rich demographics+photo
    rich["name"] = cur.get("name") or rich.get("name")
    rich["email"] = cur.get("email")
    if cur.get("password"):
        rich["password"] = cur["password"]
    if cur.get("workstation"):
        rich["workstation"] = cur["workstation"]
    merged_attrs = dict(rich.get("attributes") or {})
    merged_attrs.update(cur.get("attributes") or {})   # OUR attributes (job_role, personality, ...) win
    rich["attributes"] = merged_attrs

    if tid:                                            # remove the throwaway we just generated
        api("DELETE", f"/api/npcs/{tid}")

    pj = json.dumps(rich).replace("'", "''")
    stmts.append(f"UPDATE npcs SET npcprofile = '{pj}'::jsonb WHERE id = '{nid}';")
    enriched += 1
    print(f"  + {cur.get('email'):36} photo={'yes' if rich.get('photoLink') else 'no'}")

if stmts:
    out = psql("BEGIN;\n" + "\n".join(stmts) + "\nCOMMIT;")
    print(f"\nwrote enriched profiles for {enriched} NPCs" + (" (psql OK)" if out is not None else " (psql FAILED)"))
print(f"enriched={enriched} skipped(already/none)={skipped} failed={failed}")
