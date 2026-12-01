#!/usr/bin/env python3
"""
GAKY relationship-driven traffic generator — dispatch engine (build phase 4).

This is the UPGRADE of the prototype 'Timeline' n8n workflow. Same skeleton
(schedule -> pick user -> pick dept -> pick action -> build -> dispatch) but:
  * deterministic due-queue instead of Math.random()  (reproducible)
  * reads gaky.identity/relationship (single source of truth) instead of a
    hardcoded Users code node
  * resolves user -> machine_id and COMPLETES the dispatch the prototype left empty
  * embeds a correlation token in-band and writes the pending->confirm ledger
  * curated per-department sites reused verbatim from the prototype

Run once per "tick" (later this becomes the n8n dispatch workflow). Determinism:
every action's UUID = uuid5(run_seed, sam, next_action_at) and the per-action RNG
is seeded from it, so a replay with the same run seed reproduces the sequence.

  ./.venv/bin/python engine.py --tick [--sam <persona>] [--limit N]
  ./.venv/bin/python engine.py --bootstrap [--seed N]     # init run + stagger due times
"""
import argparse, json, os, hashlib, uuid, datetime, urllib.request, urllib.error
import random as _random
import psycopg2, psycopg2.extras

HERE = os.path.dirname(os.path.abspath(__file__))
API = os.environ.get("GHOSTS_API", "http://10.12.100.10:5000").rstrip("/")
DB = dict(host="10.12.100.10", port=5432, user="ghosts", password="Scotty@@1!", dbname="ghosts")
NS = uuid.UUID("00000000-0000-0000-0000-00000000ca11")   # fixed namespace for reproducible action UUIDs
DNS_SERVER = "10.12.20.14"                                # DMZ BIND (sees the token beacon)

DEPT_SITES = json.load(open(os.path.join(HERE, "data/harvested/dept_sites.json")))
# map our department names -> the prototype's site-list keys
DEPT_ALIAS = {"Executive": "Exec", "Manufacturing": "Manufacturing", "Mobilia": "Mobilia",
              "Finance": "Finance", "HR": "HR", "IT": "IT", "Dev": "Dev", "SOC": "SOC"}


def db():
    c = psycopg2.connect(**DB)
    c.autocommit = False
    return c


def det_uuid(*parts):
    return uuid.uuid5(NS, "|".join(str(p) for p in parts))


def rng_for(action_uuid):
    return _random.Random(int(hashlib.sha256(str(action_uuid).encode()).hexdigest(), 16))


def host_of(url):
    return url.split("://", 1)[-1].split("/", 1)[0]


# ------------------------------------------------------------------ run setup
def bootstrap(seed):
    c = db(); cur = c.cursor()
    run_id = det_uuid("run", seed)
    cur.execute("""INSERT INTO gaky.run (run_id,seed,ad_snapshot,config_hash,workflow_sha,model_id,graph_drift)
                   VALUES (%s,%s,'roster-goad','v1','timeline-v2','qwen-instruct',false)
                   ON CONFLICT (run_id) DO NOTHING""", (str(run_id), seed))
    # stagger personas' first due time deterministically over the next ~10 min
    cur.execute("select sam, seed from gaky.identity where is_persona order by sam")
    now = datetime.datetime.utcnow()
    for sam, pseed in cur.fetchall():
        offset = (pseed % 600)            # 0..10 min, seeded
        cur.execute("update gaky.identity set next_action_at=%s where sam=%s",
                    (now + datetime.timedelta(seconds=offset), sam))
    c.commit()
    print(f"bootstrapped run {run_id} (seed={seed}); {cur.rowcount and ''}personas staggered.")
    c.close()
    return run_id


def current_run(cur):
    cur.execute("select run_id, seed from gaky.run order by started_utc desc limit 1")
    r = cur.fetchone()
    if not r:
        return (None, None)
    return (r["run_id"], r["seed"]) if isinstance(r, dict) else (r[0], r[1])


# ------------------------------------------------------------ action building
def choose_browse(persona, rng):
    dept = DEPT_ALIAS.get(persona["department"], "IT")
    sites = DEPT_SITES.get(dept) or DEPT_SITES["IT"]
    return rng.choice(sites)


def build_browse_timeline(url, token, dept):
    """Command handler: real DNS lookups of the target + a token beacon (cleartext,
    joinable in BIND/Zeek), then a fetch. Reliable on any online client."""
    beacon = f"gaky-{token}.{dept.lower()}.gaky.eu"
    events = [
        {"Command": f"nslookup {beacon} {DNS_SERVER}", "CommandArgs": [], "DelayBefore": 1000, "DelayAfter": 3000},
        {"Command": f"nslookup {host_of(url)}", "CommandArgs": [], "DelayBefore": 1000, "DelayAfter": 3000},
        {"Command": f"curl -s -m 15 -o NUL {url}", "CommandArgs": [], "DelayBefore": 1000, "DelayAfter": 2000},
    ]
    return {
        "Id": str(uuid.uuid4()),
        "Status": "Run",
        "TimeLineHandlers": [{
            "HandlerType": "Command", "Initial": "", "UtcTimeOn": "00:00:00",
            "UtcTimeOff": "24:00:00", "Loop": False, "TimeLineEvents": events,
        }],
    }, beacon


def post_timeline(machine_id, timeline):
    # TimelinePartial (=10) => the client runs this timeline immediately as a one-off.
    # Timeline (=0) instead REPLACES the standing timeline (applied on reload) and does
    # not execute right away — verified: a Timeline update was fetched but never ran.
    body = {"machineId": str(machine_id), "type": "TimelinePartial", "status": "Active",
            "activeUtc": datetime.datetime.utcnow().isoformat() + "Z", "update": timeline}
    req = urllib.request.Request(API + "/api/timelines", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status


# ------------------------------------------------------------------- one tick
def tick(sam=None, limit=5):
    c = db(); cur = c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    run_id, seed = current_run(cur)
    if not run_id:
        print("no run — run --bootstrap first"); return
    now = datetime.datetime.utcnow()
    if sam:
        cur.execute("select * from gaky.identity where sam=%s and is_persona", (sam,))
    else:
        cur.execute("""select * from gaky.identity where is_persona and machine_id is not null
                       and (next_action_at is null or next_action_at<=%s)
                       order by next_action_at nulls first limit %s""", (now, limit))
    due = cur.fetchall()
    if not due:
        print("nobody due."); c.close(); return
    for p in due:
        action_uuid = det_uuid(seed, p["sam"], p["next_action_at"] or now)
        rng = rng_for(action_uuid)
        token = str(action_uuid).split("-")[0] + str(action_uuid).split("-")[4][:4]
        url = choose_browse(p, rng)
        timeline, beacon = build_browse_timeline(url, token, p["department"])
        cmd_arg = beacon                       # the in-band correlation string (DNS name)
        try:
            status = post_timeline(p["machine_id"], timeline)
        except urllib.error.HTTPError as e:
            print(f"  DISPATCH FAIL {p['sam']}: {e.code} {e.read()[:120]}"); continue
        cur.execute("""insert into gaky.ledger_action
            (action_uuid,run_id,intent_id,owner_sam,machine_id,handler,command,command_arg,
             correlation_token,ghosts_timeline_id,dispatched_utc,state,channel,seed)
            values (%s,%s,null,%s,%s,'Command',%s,%s,%s,%s,%s,'pending','data',%s)
            on conflict (action_uuid) do nothing""",
            (str(action_uuid), run_id, p["sam"], p["machine_id"], f"browse {url}", cmd_arg,
             token, timeline["Id"], now, rng.randint(0, 2**31)))
        gap = 90 + rng.randint(0, 210)         # 1.5–5 min, seeded jitter
        cur.execute("update gaky.identity set next_action_at=%s where sam=%s",
                    (now + datetime.timedelta(seconds=gap), p["sam"]))
        c.commit()
        print(f"  DISPATCH ok  {p['sam']:14} -> {p['machine_name']:16} browse {host_of(url):28} "
              f"token={token} http={status}")
    c.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bootstrap", action="store_true")
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--sam")
    ap.add_argument("--limit", type=int, default=5)
    a = ap.parse_args()
    if a.bootstrap:
        bootstrap(a.seed)
    if a.tick:
        tick(sam=a.sam, limit=a.limit)
