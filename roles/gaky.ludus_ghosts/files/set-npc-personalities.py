#!/usr/bin/env python3
"""
set-npc-personalities.py — give every GHOSTS NPC a TEMPERAMENT/character (angry, annoying/pushy,
anxious, pedantic, blunt, cheerful, ...) so the n8n LLM writes email in that person's character.

SAFE BY DESIGN (an earlier cleanup that trusted the attribute-less /api/npcs/list wiped the internal
NPCs): this script ONLY merges two attribute keys (personality, personality_desc) into each NPC via a
Postgres jsonb merge, matched by EMAIL from per-NPC DETAIL. It NEVER deletes or recreates anything.

Deterministic: a curated map fixes key characters (incl. the angry/annoying ones); everyone else is
assigned by a stable hash of their email, so re-runs reproduce the same spread. Run on the ghosts box.
  GHOSTS_API=http://localhost:5000 PG_CONTAINER=ghosts-postgres python3 set-npc-personalities.py
"""
import os, json, hashlib, subprocess, sys, urllib.request, urllib.error

API = os.environ.get("GHOSTS_API", "http://localhost:5000").rstrip("/")
PG  = os.environ.get("PG_CONTAINER", "ghosts-postgres")

# temperament -> guidance the LLM uses to colour tone (kept short; it layers on top of role/style)
PERSONAS = {
 "friendly":          "warm and approachable; polite greetings and a courteous close",
 "formal":            "formal and reserved; proper salutations, precise, no slang",
 "blunt":             "blunt and curt; very short, no pleasantries, straight to the point",
 "angry":             "impatient and irritable; terse and visibly frustrated, pushes hard when things are late or wrong",
 "annoying":          "pushy and over-persistent; repeats the ask, chases again, mildly nagging ('as per my last email')",
 "anxious":           "anxious and worried; over-explains, asks for reassurance and confirmation, flags risks",
 "pedantic":          "meticulous and pedantic; cites exact figures, dates and reference numbers, corrects small details",
 "cheerful":          "cheerful and chatty; upbeat, a little friendly small talk before the business point",
 "passive_aggressive":"polite on the surface but passive-aggressive; subtle digs, 'I'm sure you simply forgot'",
 "easygoing":         "relaxed and easygoing; casual, flexible, low-pressure",
}

# curated characters (email -> temperament). External contacts + a spread of internal staff.
CURATED = {
 # --- external companies (incl. the angry / annoying ones requested) ---
 "paula.costa@meridian-logistics.eu": "angry",       # chases missing customs docs, irritated
 "stefan.novak@meridian-logistics.eu": "blunt",
 "marco.bruno@lazio-forniture.it": "annoying",        # over-eager pushy junior
 "claire.moreau@talentbridge-hr.eu": "annoying",      # relentless recruiter
 "david.okonkwo@talentbridge-hr.eu": "cheerful",
 "hans.weber@deskpro-supplies.de": "blunt",
 "lena.fischer@deskpro-supplies.de": "formal",
 "erik.lindqvist@nordic-oak.se": "formal",
 "sofia.berg@nordic-oak.se": "friendly",
 "marie.dubois@brussels-interiors.be": "pedantic",
 "giulia.ricci@lazio-forniture.it": "cheerful",
 "aino.makinen@timberline-wood.fi": "pedantic",
 "philippe.ledoux@fiduciaire-ledoux.be": "pedantic",
 "anne.laurent@fiduciaire-ledoux.be": "anxious",
 # --- internal GAKY staff: a deliberate spread incl. difficult characters ---
 "irossi@gaky.eu": "formal",            # CEO
 "mwebb@gaky.eu": "easygoing",
 "kbouazizi@gaky.eu": "blunt",          # IT manager
 "rmansour@gaky.eu": "angry",           # finance, impatient
 "goconnor@gaky.eu": "annoying",        # HR, over-persistent
 "dkim@gaky.eu": "anxious",
 "nbensalah@gaky.eu": "pedantic",       # finance
 "apetrov@gaky.eu": "blunt",            # dev lead
 "hfischer@gaky.eu": "friendly",
 "lhaddad@gaky.eu": "passive_aggressive",
 "mchen@gaky.eu": "cheerful",
}
KEYS = list(PERSONAS.keys())

def api(path):
    try:
        with urllib.request.urlopen(f"{API}{path}", timeout=30) as r:
            b = r.read().decode(); return json.loads(b) if b.strip() and b.strip()[0] in "[{" else None
    except Exception:
        return None

def psql(sql):
    for pfx in (["sudo","docker"], ["docker"]):
        try:
            p = subprocess.run(pfx + ["exec","-i",PG,"psql","-U","ghosts","-d","ghosts","-v","ON_ERROR_STOP=1"],
                               input=sql.encode(), capture_output=True, timeout=60)
            if p.returncode == 0: return p.stdout.decode()
        except FileNotFoundError:
            continue
    sys.stderr.write("psql failed\n"); return None

def pick(email):
    e = email.lower()
    if e in CURATED: return CURATED[e]
    h = int(hashlib.sha1(e.encode()).hexdigest(), 16)
    return KEYS[h % len(KEYS)]

lst = api("/api/npcs/list") or []
stmts, n = [], 0
for item in lst:
    nid = item.get("id") if isinstance(item, dict) else None
    if not nid: continue
    d = api(f"/api/npcs/{nid}") or {}
    email = ((d.get("npcProfile") or {}).get("email") or "").lower()
    if not email: continue
    p = pick(email)
    attrs = {"personality": p, "personality_desc": PERSONAS[p]}
    aj = json.dumps(attrs).replace("'", "''")
    stmts.append(
        f"UPDATE npcs SET npcprofile = jsonb_set(npcprofile, '{{attributes}}', "
        f"coalesce(npcprofile->'attributes','{{}}'::jsonb) || '{aj}'::jsonb) WHERE id = '{nid}';")
    n += 1

if stmts:
    out = psql("\n".join(stmts))
    print(f"personality set on {n} NPCs" + (" (psql OK)" if out is not None else " (psql FAILED)"))
else:
    print("no NPCs with email found")
