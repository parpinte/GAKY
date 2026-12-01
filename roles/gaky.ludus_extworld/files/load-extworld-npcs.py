#!/usr/bin/env python3
# Register the external world as first-class GHOSTS NPCs + machines, with rich persona characters
# and descriptions (mirrors how the internal GAKY employees are modelled). Idempotent: machines
# keyed by name, NPCs by email. Reads external_personas.json next to this script.
#   load-extworld-npcs.py [api_base]   (default http://localhost:5000)
import json, os, sys, urllib.request, urllib.error

API = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5000").rstrip("/")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(HERE, "external_personas.json")))

def call(path, body=None, method="GET"):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(API + path, data=data, headers={"Content-Type": "application/json"}, method=method)
    try:
        x = urllib.request.urlopen(r, timeout=30); return x.status, x.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]
    except Exception as e:
        return "ERR", str(e)

def jget(path):
    s, b = call(path)
    try: return json.loads(b)
    except Exception: return []

# --- existing machines + npcs for idempotency ---
# NOTE: /api/npcs/list returns SUMMARIES WITHOUT email/attributes, so the email set MUST be built
# from per-NPC DETAIL (GET /api/npcs/{id}). This script NEVER deletes NPCs — an earlier version
# that "cleaned up" based on the attribute-less list matched and wiped the real internal NPCs.
machines = jget("/api/machines")
mach_by_name = {(m.get("name") or "").lower(): m["id"] for m in machines if isinstance(m, dict)}
npc_emails = set()
for n in jget("/api/npcs/list"):
    d = jget("/api/npcs/" + n["id"]) if isinstance(n, dict) and n.get("id") else {}
    prof = d.get("npcProfile") if isinstance(d, dict) else None
    e = ((prof or {}).get("email") or "").lower()
    if e:
        npc_emails.add(e)

# Design: ONE external-world machine (gaky-extworld) is controlled by GHOSTS via these NPCs; it
# sends mail as all the different companies. We do NOT create a machine per company — the NPCs are
# the "different clients". Reference the single external machine in each NPC's attributes.
ext_mid = ""
for m in machines:
    if isinstance(m, dict) and "extworld" in (m.get("name") or "").lower():
        ext_mid = m["id"]; break

created_n = skipped_n = 0
for co in DATA:
    gaky_targets = {"customer":"sales/exec (Webb, Rossi, Berg)","dealer":"Mobilia sales (Webb, Jelassi)",
                    "supplier":"procurement/finance (Ben Salah, Moreau)","recruiter":"HR (Fischer, O'Connor)",
                    "finance":"finance (Ben Salah, Moreau, Rossi)","logistics":"ops (Webb, Chaabane, Belhaj)"}.get(co["type"], "GAKY")
    for c in co["contacts"]:
        email = (c["local"] + "@" + co["domain"]).lower()
        if email in npc_emails:
            skipped_n += 1; continue
        attrs = {
            "email": email, "first_name": c["first"], "last_name": c["last"],
            "title": c["title"], "job_role": c["title"], "seniority": c["seniority"],
            "company": co["company"], "company_type": co["type"], "country": co.get("country", ""),
            "external": "true", "source_ip": co.get("source_ip", ""),
            "operates_from": "gaky-extworld", "machine_id": ext_mid,
            "description": c["description"], "work_habits": c["work_habits"],
            "areas_of_expertise": json.dumps(c.get("expertise", [])),
            "gaky_contacts": gaky_targets,
        }
        prof = {"name": {"first": c["first"], "last": c["last"]}, "email": email, "attributes": attrs}
        s, b = call("/api/npcs", prof, "POST")
        if s in (200, 201):
            created_n += 1; npc_emails.add(email)
        else:
            print("npc create FAILED", email, s, b[:120])

print(f"external machine: gaky-extworld ({ext_mid or 'not found'}). NPCs: +{created_n} created, {skipped_n} already existed (one machine, {len(DATA)} companies as NPCs).")
