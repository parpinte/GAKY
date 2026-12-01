#!/usr/bin/env python3
"""
Fold the 56 rich persona profiles harvested from the prototype 'Timeline' workflow
into gaky.identity.persona_profile (jsonb). The static traits (hobbies, work_habits,
areas_of_expertise, age, job_role) are kept for the LLM prompt; the DYNAMIC fields
(frequent_contacts, recent_history) are dropped here because the upgraded engine
derives them live from gaky.relationship + gaky.ledger_action.

Emits idempotent SQL on stdout:
  ALTER TABLE ... ADD COLUMN IF NOT EXISTS persona_profile jsonb
  UPDATE gaky.identity SET persona_profile=... WHERE sam=...
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
personas = json.load(open(os.path.join(HERE, "data/harvested/personas.json")))
ids = json.load(open(os.path.join(HERE, "out/identities.json")))
sams = {r["sam"].lower() for r in ids}

DROP = {"frequent_contacts", "recent_history", "username", "first_name",
        "last_name", "email", "department"}   # dynamic or already-columns

def match(username):
    u = (username or "").lower()
    for c in (u, u.replace(".", ""), (u[0] + "." + u[1:] if len(u) > 1 else u)):
        if c in sams:
            return c
    return None

def s(v):
    return "'" + str(v).replace("'", "''") + "'"

out = sys.stdout
out.write("SET search_path TO gaky, public;\n")
out.write("ALTER TABLE gaky.identity ADD COLUMN IF NOT EXISTS persona_profile jsonb;\nBEGIN;\n")
matched, unmatched = 0, []
for p in personas:
    sam = match(p.get("username"))
    if not sam:
        unmatched.append(p.get("username")); continue
    profile = {k: v for k, v in p.items() if k not in DROP}
    out.write(f"UPDATE gaky.identity SET persona_profile={s(json.dumps(profile))}::jsonb "
              f"WHERE lower(sam)={s(sam)};\n")
    matched += 1
out.write("COMMIT;\n")
sys.stderr.write(f"\npersona profiles: {matched} matched into identities | "
                 f"unmatched usernames: {unmatched}\n")
