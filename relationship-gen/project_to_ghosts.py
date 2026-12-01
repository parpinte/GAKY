#!/usr/bin/env python3
"""
Project the derived GAKY relationship graph into the GHOSTS NPC social graph.

Phase 1 of "make the social graph useful": GHOSTS' npc_social_connections currently
holds a uniform complete graph (every edge relationshipStatus = 0.85), which carries
zero information -- neither as a driver for recipient selection nor as ground truth.

This maps the weighted, AD-derived graph from derive_relationships.py onto the 13
machine-backed NPCs. Design decision: keep the FULL MESH (so no persona is ever
isolated and stops generating traffic) but replace the flat weight with

  - the derived base_weight where derive_relationships.py emitted an edge
    (manages / reports_to / shared_group / same_dept / cross_site), else
  - a structural floor from domain + department, so unlinked pairs still differ
    in a way that reflects the org.

Only 14 of the 156 possible ordered pairs have a derived edge: the roster's real
ties for these 13 people mostly point at identities with no workstation. Without
the floor, 5 personas (mchen, dcohen, mwebb, goconnor, a.jelassi) would have no
edge to any other persona at all.

Weights stay deterministic: the jitter is a hash of (src, dst, salt), the same
approach derive_relationships.py uses, so re-running produces identical output.

The rel_type label is written to the `distance` column (a free varchar GHOSTS
does not otherwise use) so the edge provenance survives in the DB and in
GET /api/social -- that is the ground-truth label for the dataset.

Usage:
  python3 project_to_ghosts.py            > out/ghosts_social_graph.sql
  python3 project_to_ghosts.py --report   # distribution only, no SQL
"""
import json, os, re, sys, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
SALT = "gaky-base-graph-v1"        # same salt as derive_relationships.py
JITTER = 0.15                      # +/- fraction applied to floors

# structural floors for pairs with no derived edge
F_SAME_DEPT   = 0.30               # same domain, same department
F_SAME_DOMAIN = 0.20               # same domain, different department
F_CROSS_SENIOR= 0.25               # different domain, both senior (>=4): leadership bridge
F_CROSS       = 0.10               # different domain, everyone else

MIN_W, MAX_W = 0.05, 1.0

# NPC uuid -> roster sam, keyed to the MACHINE's currentUsername (the workflow keys
# personas the same way, so this is the authoritative link).
# Updated 2026-11-22: the roster was re-created with UUIDv7 ids (01a1b0db-*). hq-ws-exec01
# is now a proper r.beckers (CEO) NPC and lhaddad was delinked -- so lhaddad is OUT of the
# connected set and r.beckers is IN. (Before, 7dd295e6 held hq-ws-exec01 and claimed r.beckers/CEO
# while the profile/workstation/mailbox were Leila Haddad; resolved to lhaddad 2026-08-21, then a
# real r.beckers NPC was added + linked here.) Keep these ids in sync with the live roster
# (GET /api/npcs -> npcProfile.attributes.gaky_username) or the CEO drops out of the graph again.
NPCS = {
    "01a1b0db-eb36-7f83-a285-b2de5153bd08": "a.jelassi",
    "01a1b0db-eafc-72a3-adb1-f2b7fff693d6": "apetrov",
    "01a1b0db-eb3f-751f-b7d9-fb2decdea35d": "c.rizzo",
    "01a1b0db-eb18-7f4e-9847-beaa083a8df6": "dcohen",
    "01a1b0db-eb3b-76fc-973a-e01471979f77": "d.ricci",
    "01a1b0db-eb4b-75dc-bb3a-aca5afee1afe": "g.longo",
    "01a1b0db-ead8-7e99-b02f-413013ad3f64": "goconnor",
    "01a1b0db-eb0b-78b5-a47f-36113afd5fb7": "ikacem",
    "01a1b0db-eaf2-71b2-9315-c11d2ced57b1": "mchen",
    "01a1b0db-eab9-766e-8ef8-5e0e4e22a8c2": "mwebb",
    "01a1b0db-eb01-7bc7-b5f2-132aabda6d41": "psharma",
    "01a1b0db-eb31-7eb8-b858-38c8c8da3a4b": "r.beckers",
    "01a1b0db-eb45-7d1c-aeac-478352bef2fd": "r.galli",
}


def jitter(src, dst, value):
    """Deterministic +/-JITTER around value, keyed on the pair."""
    h = hashlib.sha256(f"{SALT}|{src}|{dst}".encode()).hexdigest()
    frac = int(h[:8], 16) / 0xFFFFFFFF          # 0.0 .. 1.0
    return value * (1.0 + JITTER * (frac * 2 - 1))


def load_identities():
    path = os.path.join(HERE, "out", "identities.json")
    return {i["sam"]: i for i in json.load(open(path))}


def load_derived():
    """Parse out/relationships.sql -> {(src,dst): (rel_type, base_weight)} keeping the strongest."""
    path = os.path.join(HERE, "out", "relationships.sql")
    edges = {}
    pat = re.compile(r"VALUES \('([^']+)','([^']+)','([^']+)',([0-9.]+)\)")
    for m in pat.finditer(open(path).read()):
        src, dst, rel, w = m.group(1), m.group(2), m.group(3), float(m.group(4))
        if (src, dst) not in edges or w > edges[(src, dst)][1]:
            edges[(src, dst)] = (rel, w)
    return edges


def floor_for(a, b, ids):
    """Structural weight + label for a pair with no derived edge."""
    ia, ib = ids[a], ids[b]
    if ia["domain"] == ib["domain"]:
        if ia["department"] == ib["department"]:
            return F_SAME_DEPT, "same_dept_floor"
        return F_SAME_DOMAIN, "same_domain_floor"
    if ia.get("seniority", 0) >= 4 and ib.get("seniority", 0) >= 4:
        return F_CROSS_SENIOR, "cross_site_floor"
    return F_CROSS, "cross_site_floor"


def build():
    ids, derived = load_identities(), load_derived()
    rows = []
    for src_id, src in NPCS.items():
        for dst_id, dst in NPCS.items():
            if src_id == dst_id:
                continue
            if (src, dst) in derived:
                rel, base = derived[(src, dst)]
                source = "derived"
            else:
                base, rel = floor_for(src, dst, ids)
                source = "floor"
            w = max(MIN_W, min(MAX_W, jitter(src, dst, base)))
            rows.append(dict(src_id=src_id, dst_id=dst_id, src=src, dst=dst,
                             rel=rel, weight=round(w, 4), source=source))
    return rows


def report(rows):
    import collections
    out = sys.stderr
    d = [r for r in rows if r["source"] == "derived"]
    f = [r for r in rows if r["source"] == "floor"]
    print(f"edges: {len(rows)} total | {len(d)} derived | {len(f)} structural floor", file=out)
    print(f"weight range: {min(r['weight'] for r in rows):.4f} .. "
          f"{max(r['weight'] for r in rows):.4f} "
          f"(was: all 156 edges = 0.8500)", file=out)
    print("\nrel_type mix:", file=out)
    for rel, n in collections.Counter(r["rel"] for r in rows).most_common():
        ws = [r["weight"] for r in rows if r["rel"] == rel]
        print(f"  {rel:20} n={n:4}  {min(ws):.3f} .. {max(ws):.3f}", file=out)
    print("\nstrongest ties (derived):", file=out)
    for r in sorted(d, key=lambda x: -x["weight"])[:10]:
        print(f"  {r['src']:10} -> {r['dst']:10} {r['rel']:14} {r['weight']:.4f}", file=out)
    print("\nper-persona mean out-weight (mail volume proxy):", file=out)
    agg = collections.defaultdict(list)
    for r in rows:
        agg[r["src"]].append(r["weight"])
    for sam in sorted(agg, key=lambda s: -sum(agg[s]) / len(agg[s])):
        ws = agg[sam]
        top = max((r for r in rows if r["src"] == sam), key=lambda x: x["weight"])
        print(f"  {sam:10} mean={sum(ws)/len(ws):.3f}  max={max(ws):.3f} -> {top['dst']}", file=out)


def emit_sql(rows):
    print("-- GHOSTS npc_social_connections weights, projected from the derived GAKY graph")
    print("-- generated by relationship-gen/project_to_ghosts.py -- re-runnable, deterministic")
    print("BEGIN;")
    for r in rows:
        print(f"UPDATE npc_social_connections SET relationshipstatus={r['weight']}, "
              f"distance='{r['rel']}', updatedutc=now() "
              f"WHERE npcid='{r['src_id']}' AND connectednpcid='{r['dst_id']}';")
    print("COMMIT;")


if __name__ == "__main__":
    rows = build()
    report(rows)
    if "--report" not in sys.argv:
        emit_sql(rows)
