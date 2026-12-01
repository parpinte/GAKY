#!/usr/bin/env python3
"""
Identity import for the GAKY relationship-driven traffic generator (build phase 1).

Reconciles the LIVE GHOSTS machine registry (ground truth for who is logged in and
generating activity) against the merged AD roster, derives department / seniority /
implicit-manager / persona parameters deterministically, and emits idempotent SQL
for gaky.identity.

Sources:
  data/roster.json        - 60 AD users from GAKY-credentials-GOAD.xlsx (groups + title)
  data/ad_overrides.json  - personas found only in LIVE AD (mobilia c.rizzo/r.galli/g.longo)
  GET {GHOSTS_API}/api/machines - live machines -> currentUsername -> machine_id

Determinism: every per-identity seed is a stable hash of the sam (no wall clock, no RNG).

Usage:
  python3 import_identities.py > out/identities.sql
  # then apply via docker exec psql -U ghosts -d ghosts -f out/identities.sql
"""
import json, os, sys, hashlib, urllib.request

API = os.environ.get("GHOSTS_API", "http://10.12.100.10:5000").rstrip("/")
HERE = os.path.dirname(os.path.abspath(__file__))


def load(p):
    return json.load(open(os.path.join(HERE, p)))


def stable_seed(s: str) -> int:
    """Deterministic 31-bit seed from a string (reproducible across machines/runs)."""
    return int(hashlib.sha256(s.encode()).hexdigest(), 16) % (2**31)


def sqlstr(v):
    if v is None:
        return "NULL"
    return "'" + str(v).replace("'", "''") + "'"


def sqlarr(items):
    if not items:
        return "'{}'"
    inner = ",".join('"' + str(i).replace('"', '\\"') + '"' for i in items)
    return "'{" + inner + "}'"


# --- derivation tables ------------------------------------------------------
DEPT_RULES = [  # (substring in a group name OR title, department) - first match wins
    ("finance", "Finance"), ("hr", "HR"), ("soc", "SOC"), ("dev", "Dev"),
    ("it_", "IT"), ("_it", "IT"), ("sales", "Sales"), ("executive", "Executive"),
    ("board", "Executive"), ("plant", "Manufacturing"), ("mfg", "Manufacturing"),
    ("erp", "Mobilia"), ("mobilia", "Mobilia"),
]
SENIORITY_RULES = [  # (rank, keywords) - highest matching rank wins
    (5, ["chief", "ceo", "managing director", "president"]),
    (4, ["director", "vp", "vice president", "head of", "board"]),
    (3, ["manager", "controller", "lead", "principal", "supervisor"]),
    (2, ["senior", "analyst", "administrator", "engineer", "officer",
         "coordinator", "specialist", "consultant", "advisor", "developer"]),
    (1, ["junior", "clerk", "operator", "technician", "assistant", "hand",
         "intern", "associate", "warehouse"]),
]


def derive_department(groups, title, domain):
    t = (title or "").lower()
    # C-level titles are Executive regardless of which committees/groups they sit on
    # (e.g. a CEO in GG_IT_Steering is not "IT"). Steering/governance groups are
    # cross-functional and must not drive the department classification.
    if any(k in t for k in ["chief", "ceo", "managing director", "president"]):
        return "Executive"
    hay = " ".join(g for g in groups if "steering" not in g.lower()).lower() + " " + t
    for needle, dept in DEPT_RULES:
        if needle in hay:
            return dept
    if domain and domain != "gaky.lab":
        return "Mobilia" if "mobilia" in domain else "Manufacturing"
    return "General"


def derive_seniority(title):
    t = (title or "").lower()
    for rank, kws in SENIORITY_RULES:
        if any(k in t for k in kws):
            return rank
    return 2


def persona_params(seniority, dept):
    # reading-latency lognormal (minutes): seniors triage slower
    mu = round(2.0 + 0.30 * seniority, 3)          # ln-minutes location
    latency = {"dist": "lognormal", "mu": mu, "sigma": 0.9, "min_min": 1, "max_min": 480}
    # idle weight: ops/manufacturing busier at the keyboard, execs more idle/meetings
    idle = {"Executive": 0.45, "Manufacturing": 0.20, "Mobilia": 0.25}.get(dept, 0.35)
    curve = {"tz": "Europe/Brussels", "work_start": "08:30", "work_end": "18:00",
             "lunch": "12:30-13:30", "idle_weight": idle,
             "peak_hours": [9, 10, 11, 14, 15, 16]}
    budget = {"Dev": 220, "Executive": 140, "Manufacturing": 180}.get(dept, 190)
    return latency, curve, budget


# --- load AD roster (roster + live-AD overrides) ----------------------------
roster = load("data/roster.json")
for sam, rec in load("data/ad_overrides.json").items():
    if sam.startswith("_"):
        continue
    roster[sam.lower()] = rec

# --- fetch live machines ----------------------------------------------------
machines = json.load(urllib.request.urlopen(API + "/api/machines", timeout=30))


def match_sam(username):
    u = (username or "").lower()
    for cand in (u, u.replace(".", ""), (u[0] + "." + u[1:] if len(u) > 1 else u)):
        if cand in roster:
            return cand
    return None


# machine assignment per sam (and synthetic dev locals for the 'developer' boxes)
machine_of = {}          # sam -> machine dict
dev_locals = []          # (synthetic_sam, machine dict)
for m in machines:
    un = m.get("currentUsername") or ""
    sam = match_sam(un)
    if sam:
        machine_of[sam] = m
    elif un.lower() == "developer":
        dev_locals.append(("dev_" + (m.get("name") or "").replace("-", "_"), m))
    # else: machine with an unmatched non-developer user -> reported below

# --- build identity rows ----------------------------------------------------
rows = []          # dict per identity
persona_sams = set()

for sam, rec in roster.items():
    groups = rec.get("groups", []) or []
    title = rec.get("title")
    domain = rec.get("domain") or "gaky.lab"
    dept = derive_department(groups, title, domain)
    sen = derive_seniority(title)
    lat, curve, budget = persona_params(sen, dept)
    m = machine_of.get(sam)
    is_persona = m is not None
    if is_persona:
        persona_sams.add(sam)
    first = rec.get("first") or ""
    surname = rec.get("surname") or ""
    rows.append({
        "sam": rec.get("sam") or sam, "domain": domain,
        "upn": f"{rec.get('sam') or sam}@{domain}",
        "display_name": (first + " " + surname).strip() or (rec.get("sam") or sam),
        "department": dept, "title": title, "seniority": sen,
        "ad_groups": groups,
        "machine_id": m.get("id") if m else None,
        "machine_name": m.get("name") if m else None,
        "current_username": m.get("currentUsername") if m else None,
        "is_persona": is_persona,
        "latency": lat, "curve": curve, "budget": budget,
        "seed": stable_seed(rec.get("sam") or sam),
    })

# synthetic Linux dev locals (no AD identity, machine-backed persona)
for synth_sam, m in dev_locals:
    lat, curve, budget = persona_params(2, "Dev")
    persona_sams.add(synth_sam)
    rows.append({
        "sam": synth_sam, "domain": "local", "upn": None,
        "display_name": "Developer (" + (m.get("name") or "") + ")",
        "department": "Dev", "title": "Developer", "seniority": 2, "ad_groups": [],
        "machine_id": m.get("id"), "machine_name": m.get("name"),
        "current_username": m.get("currentUsername"), "is_persona": True,
        "latency": lat, "curve": curve, "budget": budget,
        "seed": stable_seed(synth_sam),
    })

# --- implicit manager: highest-seniority member of same (domain, department) -
by_dept = {}
for r in rows:
    by_dept.setdefault((r["domain"], r["department"]), []).append(r)
manager_of = {}
for (dom, dept), members in by_dept.items():
    top = sorted(members, key=lambda r: (-r["seniority"], r["sam"]))[0]
    for r in members:
        if r["sam"] != top["sam"] and r["seniority"] < top["seniority"]:
            manager_of[r["sam"]] = top["sam"]
for r in rows:
    r["manager_sam"] = manager_of.get(r["sam"])

# --- snapshot for downstream stages (relationship derivation reads this) -----
with open(os.path.join(HERE, "out", "identities.json"), "w") as fh:
    json.dump(rows, fh, indent=1)

# --- emit SQL ---------------------------------------------------------------
out = sys.stdout
out.write("-- gaky.identity import (generated by import_identities.py)\n")
out.write("SET search_path TO gaky, public;\nBEGIN;\n")
out.write("SET CONSTRAINTS ALL DEFERRED;\n")
for r in rows:
    out.write(
        "INSERT INTO gaky.identity (sam,domain,upn,display_name,department,title,seniority,"
        "ad_groups,machine_id,machine_name,current_username,is_persona,latency_dist,activity_curve,"
        "daily_budget,seed) VALUES (" +
        ",".join([
            sqlstr(r["sam"]), sqlstr(r["domain"]), sqlstr(r["upn"]), sqlstr(r["display_name"]),
            sqlstr(r["department"]), sqlstr(r["title"]), str(r["seniority"]),
            sqlarr(r["ad_groups"]),
            sqlstr(r["machine_id"]), sqlstr(r["machine_name"]), sqlstr(r["current_username"]),
            "true" if r["is_persona"] else "false",
            sqlstr(json.dumps(r["latency"])) + "::jsonb",
            sqlstr(json.dumps(r["curve"])) + "::jsonb",
            str(r["budget"]), str(r["seed"]),
        ]) +
        ") ON CONFLICT (sam) DO UPDATE SET domain=EXCLUDED.domain,display_name=EXCLUDED.display_name,"
        "department=EXCLUDED.department,title=EXCLUDED.title,seniority=EXCLUDED.seniority,"
        "ad_groups=EXCLUDED.ad_groups,machine_id=EXCLUDED.machine_id,machine_name=EXCLUDED.machine_name,"
        "current_username=EXCLUDED.current_username,is_persona=EXCLUDED.is_persona,"
        "latency_dist=EXCLUDED.latency_dist,activity_curve=EXCLUDED.activity_curve,"
        "daily_budget=EXCLUDED.daily_budget,seed=EXCLUDED.seed;\n")
for sam, mgr in sorted(manager_of.items()):
    out.write(f"UPDATE gaky.identity SET manager_sam={sqlstr(mgr)} WHERE sam={sqlstr(sam)};\n")
out.write("COMMIT;\n")

# --- human-readable summary to stderr ---------------------------------------
unmatched = [ (m.get("name"), m.get("currentUsername")) for m in machines
              if (m.get("currentUsername") or "").lower() != "developer"
              and match_sam(m.get("currentUsername")) is None ]
sys.stderr.write(
    f"\nidentities: {len(rows)} total | personas (machine-backed): {len(persona_sams)} "
    f"| managers derived: {len(manager_of)}\n"
    f"machines: {len(machines)} | dev locals: {len(dev_locals)} "
    f"| unmatched non-dev machines: {unmatched}\n")
