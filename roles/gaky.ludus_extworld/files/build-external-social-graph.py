#!/usr/bin/env python3
"""
build-external-social-graph.py — connect GAKY employees <-> external company contacts in the GHOSTS
social graph, so the directory reflects who deals with whom (customers, suppliers, recruiter, bank,
logistics). Bidirectional, typed, idempotent. Read-only except POST /api/npcs/{id}/connections.
  GHOSTS_API=http://localhost:5000 python3 build-external-social-graph.py
"""
import os, json, urllib.request, urllib.error

API = os.environ.get("GHOSTS_API", "http://localhost:5000").rstrip("/")

# which GAKY employees own each external relationship type (by local-part, must exist as NPCs)
TYPE_OWNERS = {
    "customer":  ["mwebb", "jberg", "irossi"],
    "dealer":    ["mwebb", "a.jelassi", "irossi"],
    "supplier":  ["nbensalah", "lmoreau", "ochaabane"],
    "recruiter": ["hfischer", "goconnor"],
    "finance":   ["nbensalah", "lmoreau", "irossi"],
    "logistics": ["mwebb", "ochaabane", "abelhaj"],
}

def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            raw = r.read().decode(); return r.status, (json.loads(raw) if raw.strip() and raw.strip()[0] in "[{" else raw)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:150]
    except Exception as e:
        return None, str(e)

# build email -> (id, attributes) map
by_email, ext = {}, []
for it in (api("GET", "/api/npcs/list")[1] or []):
    _, d = api("GET", f"/api/npcs/{it['id']}")
    p = (d or {}).get("npcProfile") or {}
    email = (p.get("email") or "").lower(); at = p.get("attributes") or {}
    if not email:
        continue
    by_email[email] = {"id": it["id"], "name": f"{(p.get('name') or {}).get('first','')} {(p.get('name') or {}).get('last','')}".strip(), "at": at}
    if at.get("external") == "true":
        ext.append(email)

def existing(nid):
    _, c = api("GET", f"/api/npcs/{nid}/connections")
    return {x.get("connectedNpcId") for x in c} if isinstance(c, list) else set()

def connect(a_id, b_id, label, done):
    if b_id in done:
        return 0
    api("POST", f"/api/npcs/{a_id}/connections", {"connectedNpcId": b_id, "name": label, "distance": "business", "relationshipStatus": 0.6})
    done.add(b_id); return 1

made = 0
for email in ext:
    rec = by_email[email]; at = rec["at"]; ctype = at.get("company_type", ""); company = at.get("company", "")
    owners = [o for o in TYPE_OWNERS.get(ctype, []) if (o + "@gaky.eu") in by_email][:2]
    if not owners:
        continue
    ext_done = existing(rec["id"])
    for o in owners:
        emp = by_email[o + "@gaky.eu"]
        emp_done = existing(emp["id"])
        made += connect(rec["id"], emp["id"], f"GAKY contact ({ctype})", ext_done)                 # external -> employee
        made += connect(emp["id"], rec["id"], f"{company} ({ctype}) — {rec['name']}", emp_done)      # employee -> external

print(f"social-graph connections created: {made} (external contacts: {len(ext)})")
