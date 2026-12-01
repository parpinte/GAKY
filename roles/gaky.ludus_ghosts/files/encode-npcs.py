#!/usr/bin/env python3
"""
encode-npcs.py — give the seeded GAKY NPCs their persona ATTRIBUTES + initial KNOWLEDGE.

import-ad-npcs.py only stamps identity (name/email/workstation). The Timeline v2 n8n
workflow also reads, per NPC:
  * npcProfile.attributes  — job_role / department / seniority / expertise / contacts /
    work_habits (the ONLY free-form, round-tripping profile field; a Dictionary<string,string>)
  * the /knowledge ledger   — recent "what this person has been doing" lines the LLM uses as
    context. With an EMPTY ledger the workflow has no context and stalls.

This script fills both from users.csv (department + title + description per persona), matching
each NPC by email (<sam>@gaky.eu). Attributes go in via a Postgres jsonb MERGE (the API drops
unknown profile keys; attributes is the exception and is written directly). Knowledge goes in via
the API (value MUST be an int; topic is capped at 200 chars by the GHOSTS schema).

Idempotent: attributes are overwritten each run; knowledge is only seeded when the NPC's ledger
is shorter than KNOWLEDGE_MIN, so re-runs don't pile up duplicates or clobber the self-updating
ledger the workflow maintains.

Env:
  GHOSTS_API      default http://localhost:5000
  USERS_CSV       default ./users.csv
  PG_CONTAINER    default ghosts-postgres   (docker container running the GHOSTS postgres)
  EMAIL_DOMAIN    default gaky.eu
"""
import os, csv, json, sys, subprocess, urllib.request, urllib.error, hashlib, time

API         = os.environ.get("GHOSTS_API", "http://localhost:5000").rstrip("/")
USERS_CSV   = os.environ.get("USERS_CSV", "users.csv")
PG          = os.environ.get("PG_CONTAINER", "ghosts-postgres")
EMAIL_DOMAIN= os.environ.get("EMAIL_DOMAIN", "gaky.eu")
KNOWLEDGE_MIN = int(os.environ.get("KNOWLEDGE_MIN", "5"))

def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{API}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")
    except Exception as e:
        return None, str(e)

def psql(sql):
    """Run SQL in the GHOSTS postgres via docker exec (sudo if needed)."""
    for pfx in (["sudo","docker"], ["docker"]):
        try:
            p = subprocess.run(pfx + ["exec","-i",PG,"psql","-U","ghosts","-d","ghosts","-v","ON_ERROR_STOP=1"],
                               input=sql.encode(), capture_output=True, timeout=60)
            if p.returncode == 0:
                return p.stdout.decode()
        except FileNotFoundError:
            continue
    sys.stderr.write("psql failed: " + (p.stderr.decode() if 'p' in dir() else "no docker") + "\n")
    return None

# --- persona derivations ---------------------------------------------------
def seniority(title):
    t = (title or "").lower()
    if any(w in t for w in ("ceo","chief","cfo","cto","ciso","vp","vice president","director","head of","president")):
        return ("executive", 5)
    if any(w in t for w in ("manager","lead","principal","architect","supervisor")):
        return ("senior", 4)
    if any(w in t for w in ("senior","sr.")):
        return ("senior", 4)
    if any(w in t for w in ("junior","jr.","intern","assistant","trainee")):
        return ("junior", 2)
    return ("mid", 3)

EXPERTISE = {
    "IT": ["windows administration","active directory","networking","powershell","endpoint management"],
    "Helpdesk": ["ticketing","user support","password resets","software install","imaging"],
    "HR": ["recruiting","payroll","employee records","onboarding","benefits"],
    "Finance": ["accounting","invoicing","budgeting","financial reporting","erp"],
    "Dev": ["python","ci/cd","code review","git","containers"],
    "SOC": ["siem","incident response","log analysis","threat hunting","detection rules"],
    "Management": ["strategy","budget approval","reporting","stakeholder management","planning"],
    "Executive": ["strategy","governance","investor relations","mergers","board reporting"],
}
HABITS = {
    "IT": "9-17, heavy RDP/SSH + admin tooling, patch windows after hours",
    "Helpdesk": "9-17, Outlook + ticket queue, frequent short browsing",
    "HR": "9-17, Office docs + webmail + HR portals",
    "Finance": "8-18, Excel + ERP + banking portals, month-end spikes",
    "Dev": "flexible, IDE + Git + browser + containers",
    "SOC": "shift-based, SIEM dashboards + terminals, long sessions",
    "Management": "9-18, email + documents + meetings",
    "Executive": "variable, email + reports + travel sites",
}
def knowledge_lines(first, dept, title):
    d = dept or "Staff"
    base = [
        f"{first} works in {d} as {title}",
        f"Reviewed routine {d} items and cleared the morning email backlog",
        f"Used the usual {d} applications and internal portals today",
        f"Followed up with colleagues in {d} on in-progress work",
        f"Normal working day, no incidents reported",
    ]
    return [b[:200] for b in base]

# --- map NPCs (by email) -> id --------------------------------------------
st, lst = api("GET", "/api/npcs/list")
if st != 200 or not isinstance(lst, list):
    sys.exit(f"could not list NPCs (status {st}): {lst}")
by_email = {}
for item in lst:
    nid = item.get("id")
    s2, rec = api("GET", f"/api/npcs/{nid}")
    email = ((rec or {}).get("npcProfile") or {}).get("email") or ""
    if email:
        by_email[email.lower()] = nid
print(f"NPCs in GHOSTS: {len(lst)}; with email: {len(by_email)}")

# --- per-persona encode ----------------------------------------------------
with open(USERS_CSV, newline="") as f:
    rows = list(csv.DictReader(f))

attr_sql = []
seeded = enc = 0
for row in rows:
    sam = (row.get("sam") or "").strip()
    email = f"{sam}@{EMAIL_DOMAIN}".lower()
    nid = by_email.get(email)
    if not nid:
        continue
    dept  = (row.get("department") or "").strip()
    title = (row.get("title") or row.get("description") or "").strip()
    first = (row.get("first_name") or "").strip()
    last  = (row.get("last_name") or "").strip()
    sen, lvl = seniority(title)
    contacts = [f"{r['first_name']} {r['last_name']} <{r['sam']}@{EMAIL_DOMAIN}>"
                for r in rows if (r.get("department")== row.get("department")) and r.get("sam") and r.get("sam")!=sam][:4]
    attrs = {
        "gaky_managed": "true", "gaky_username": sam,
        "first_name": first, "last_name": last, "email": f"{sam}@{EMAIL_DOMAIN}",
        "job_role": title, "title": title, "department": dept,
        "seniority": sen, "seniority_level": str(lvl),
        "work_habits": HABITS.get(dept, "9-17 office hours, email + documents + browsing"),
        "areas_of_expertise": json.dumps(EXPERTISE.get(dept, ["general office tasks"])),
        "frequent_contacts": json.dumps(contacts),
    }
    # jsonb MERGE into attributes (keep any existing keys, overwrite ours)
    aj = json.dumps(attrs).replace("'", "''")
    attr_sql.append(
        f"UPDATE npcs SET npcprofile = jsonb_set(npcprofile, '{{attributes}}', "
        f"coalesce(npcprofile->'attributes','{{}}'::jsonb) || '{aj}'::jsonb) WHERE id = '{nid}';")
    enc += 1
    # seed knowledge only if the ledger is short
    sk, kn = api("GET", f"/api/npcs/{nid}/knowledge")
    have = len(kn) if isinstance(kn, list) else 0
    if have < KNOWLEDGE_MIN:
        for i, line in enumerate(knowledge_lines(first, dept, title), start=1):
            api("POST", f"/api/npcs/{nid}/knowledge",
                {"toNpcId": nid, "fromNpcId": nid, "topic": line, "step": i, "value": 1})
        seeded += 1

if attr_sql:
    out = psql("\n".join(attr_sql))
    print(f"attributes written for {enc} NPCs" + (" (psql OK)" if out is not None else " (psql FAILED)"))
print(f"knowledge seeded for {seeded} NPCs (ledger < {KNOWLEDGE_MIN})")
print("done.")
