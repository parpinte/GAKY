#!/usr/bin/env python3
"""
label_quality.py -- ground-truth label quality + the benign/attack separability
harness (study B). The paper's "are the labels trustworthy, and is there signal?"
section.

Parts:
  1. WEB LABELS   coverage + distribution of gaky_endpoint_id / gaky_vuln_class
                  on web.gaky_access (the labelled attack surface).
  2. ATK FP       benign-day false-positive rate of each GAKY-ATK-* detection
                  rule (from ES security alerts) -- precision baseline per rule.
  3. ATTACK MAP   MITRE tactic/technique coverage declared by the detection rule
                  set (roles/.../gaky-demo-scenario-rules.ndjson), if present.
  4. SEPARABILITY builds a benign REFERENCE fingerprint (per-dataset event-type
                  histograms). Re-run tomorrow with --compare <attack_run> to get
                  the Jensen-Shannon shift per feature = where the attack shows up.

Usage:
  python3 label_quality.py [--run data/benign-2026-11-25]
  python3 label_quality.py --run data/attack-2026-11-26 --compare data/benign-2026-11-25
"""
from __future__ import annotations
import argparse, glob, json, math, os
from collections import Counter, defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import esutil as E
import gakydata as G


# ---------------------------------------------------------------------------
# 1. web labels
# ---------------------------------------------------------------------------
def web_labels(snap):
    web = G.load_web(snap)
    if web.empty:
        return None, {"note": "no web.gaky_access"}
    total = len(web)
    labelled = web[(web.endpoint.notna()) & (web.endpoint != "unknown")]
    ep = web.endpoint.fillna("unknown").value_counts()
    vc = web.vuln_class.dropna()
    vc = vc[vc != ""].value_counts()
    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    ep.head(14).iloc[::-1].plot.barh(ax=axes[0], color="#F58518")
    axes[0].set_title("B1. web.gaky_access endpoints")
    if len(vc):
        vc.plot.bar(ax=axes[1], color="#E45756")
    axes[1].set_title("B1. vuln_class labels (endpoint vulnerability tags)")
    plt.setp(axes[1].get_xticklabels(), rotation=35, ha="right")
    p = G.savefig(fig, snap, "label_web.png")
    return p, {"total": total, "labelled": int(len(labelled)),
               "label_pct": round(100 * len(labelled) / total, 1),
               "endpoints": int(ep[ep.index != "unknown"].shape[0]),
               "vuln_classes": vc.to_dict()}


# ---------------------------------------------------------------------------
# 2. ATK false-positive baseline (ES)
# ---------------------------------------------------------------------------
def atk_fp(since, until, snap):
    try:
        body = {"size": 0, "query": E.range_filter(since, until),
                "aggs": {"r": {"terms": {"field": "kibana.alert.rule.name", "size": 300}}}}
        rules = E.search(E.ALERT_INDEX, body)["aggregations"]["r"]["buckets"]
    except E.ESError as e:
        return None, {"note": str(e)[:100]}
    atk = {b["key"]: b["doc_count"] for b in rules
           if b["key"] and b["key"].startswith("GAKY-ATK")}
    if not atk:
        return None, {"note": "no GAKY-ATK rules fired", "total_alerts": sum(b["doc_count"] for b in rules)}
    s = pd.Series(atk).sort_values()
    fig, ax = plt.subplots(figsize=(10, max(3, 0.5 * len(s))))
    ax.barh(s.index, s.values, color="#E45756")
    ax.set_xlabel("benign-day firings (false positives)")
    ax.set_title("B2. GAKY-ATK rule firings on the benign baseline (FP rate)")
    p = G.savefig(fig, snap, "label_atk_fp.png")
    return p, {"atk_rule_fp": dict(sorted(atk.items(), key=lambda x: -x[1])),
               "atk_fp_total": int(sum(atk.values()))}


# ---------------------------------------------------------------------------
# 3. ATT&CK coverage from the rule set
# ---------------------------------------------------------------------------
def attack_map():
    paths = glob.glob(os.path.join(G.PROJECT, "roles", "**", "*scenario-rules*.ndjson"),
                      recursive=True)
    tactics, techniques, rules = Counter(), Counter(), 0
    for path in paths:
        for line in open(path):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            rules += 1
            for th in r.get("threat", []) or []:
                tac = (th.get("tactic") or {}).get("name")
                if tac:
                    tactics[tac] += 1
                for tech in th.get("technique", []) or []:
                    if tech.get("id"):
                        techniques[f"{tech['id']} {tech.get('name','')}"] += 1
    return {"rule_files": [os.path.relpath(p, G.PROJECT) for p in paths],
            "rules": rules, "tactics": dict(tactics.most_common()),
            "techniques": dict(techniques.most_common())}


# ---------------------------------------------------------------------------
# 4. separability fingerprint + compare
# ---------------------------------------------------------------------------
FP_DATASETS = ["system.security", "windows.sysmon_operational", "suricata.eve",
               "web.gaky_access"]


def _hist(counter):
    tot = sum(counter.values()) or 1
    return {k: v / tot for k, v in counter.items()}


def fingerprint(snap):
    """Per-dataset categorical histograms that an attack would perturb."""
    fp = {}
    sec = G.load_security(snap)
    if not sec.empty:
        fp["system.security:event_code"] = _hist(Counter(sec.code.dropna()))
        fp["system.security:logon_type"] = _hist(Counter(sec[sec.code == "4624"].logon_type.dropna().astype(str)))
    sysm = G.load_sysmon(snap)
    if not sysm.empty:
        fp["sysmon:event_code"] = _hist(Counter(sysm.code.dropna()))
        imgs = sysm.image.dropna().map(lambda s: os.path.basename(str(s)).lower())
        fp["sysmon:image"] = _hist(Counter(imgs))
    web = G.load_web(snap)
    if not web.empty:
        fp["web:endpoint"] = _hist(Counter(web.endpoint.dropna()))
        fp["web:vuln_class"] = _hist(Counter(web.vuln_class.dropna()))
    return fp


def js_divergence(p, q):
    keys = set(p) | set(q)
    pv = np.array([p.get(k, 0) for k in keys])
    qv = np.array([q.get(k, 0) for k in keys])
    pv = pv / (pv.sum() or 1); qv = qv / (qv.sum() or 1)
    m = 0.5 * (pv + qv)

    def _kl(a, b):
        mask = a > 0
        return float(np.sum(a[mask] * np.log2(a[mask] / b[mask])))
    return 0.5 * _kl(pv, m) + 0.5 * _kl(qv, m)


def compare(snap, benign_run, snap_fp):
    bfp = fingerprint(G.find_snapshot(run=benign_run))
    rows = []
    for feat, dist in snap_fp.items():
        if feat in bfp:
            d = js_divergence(bfp[feat], dist)
            # new categories absent from benign = candidate attack indicators
            new = sorted(set(dist) - set(bfp[feat]),
                         key=lambda k: -dist[k])[:8]
            rows.append({"feature": feat, "js_divergence": round(d, 4),
                         "new_categories": new})
    rows.sort(key=lambda r: -r["js_divergence"])
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None)
    ap.add_argument("--label", default="benign")
    ap.add_argument("--compare", default=None,
                    help="benign reference run dir; diff THIS run against it")
    args = ap.parse_args()
    snap = G.find_snapshot(args.label, args.run)
    man = G.manifest(snap)
    since, until = man["since"], man["until"]
    _, tabdir = G.ensure_outdirs(snap)
    print(f"snapshot: {snap}")

    f1, r1 = web_labels(snap)
    f2, r2 = atk_fp(since, until, snap)
    amap = attack_map()
    fp = fingerprint(snap)
    with open(os.path.join(snap, "fingerprint.json"), "w") as f:
        json.dump(fp, f, indent=2)

    summary = {"web_labels": r1, "atk_fp": r2, "attack_map": amap}
    if args.compare:
        diff = compare(snap, args.compare, fp)
        summary["separability_vs_benign"] = diff
        pd.DataFrame(diff).to_csv(os.path.join(tabdir, "separability.csv"), index=False)

    with open(os.path.join(snap, "label_quality_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)

    print("\n=== 1. web labels ===")
    print(f"  {r1}")
    print("\n=== 2. ATK benign FP ===")
    print(f"  {r2}")
    print("\n=== 3. ATT&CK coverage (rule set) ===")
    print(f"  rules={amap['rules']} tactics={list(amap['tactics'])}")
    print(f"  techniques={list(amap['techniques'])[:10]}")
    if args.compare:
        print("\n=== 4. separability vs benign (top shifted features) ===")
        for r in summary["separability_vs_benign"][:8]:
            print(f"  {r['feature']:34} JS={r['js_divergence']}  new={r['new_categories'][:4]}")
    else:
        print("\n=== 4. benign fingerprint saved (re-run with --compare on the attack run) ===")
    print(f"\nfigures: {f1}\n         {f2}")


if __name__ == "__main__":
    main()
