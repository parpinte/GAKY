#!/usr/bin/env python3
"""
profile_baseline.py -- quality + baseline-profiling report for a GAKY run window.

This is the "is the dataset good?" gate you run BEFORE trusting a run. On the
benign day it establishes the clean reference the attack day is measured against;
on the attack day you re-run it to confirm collection stayed healthy.

Checks (each -> PASS / WARN / FAIL):
  1. INVENTORY   per-dataset volume, rate, time span
  2. COVERAGE    5-min histogram gaps = collection outages, per key dataset
  3. SKEW        @timestamp vs event.ingested > 300s  (the Sysmon/clock-sync fix)
  4. HOSTS       which live Windows/Linux boxes are NOT shipping security logs
  5. LABELS      web.gaky_access gaky_endpoint_id/_vuln_class fill ratio
  6. BENIGN      detection-alert + Wazuh/Suricata severity -- today should be quiet

Runs entirely off ES aggregations (cheap), so it does not need the exported
files. Writes <report>.json and <report>.md next to the data run (or ./ ).

Usage
-----
  python3 profile_baseline.py                       # today 00:00Z -> now
  python3 profile_baseline.py --since now-6h
  python3 profile_baseline.py --run data/benign-2026-11-25   # label + write there
  python3 profile_baseline.py --inventory-only      # just the dataset table
"""
from __future__ import annotations
import argparse, json, os, sys
from datetime import datetime, timezone
import esutil as E

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
MARK = {PASS: "✅", WARN: "⚠️ ", FAIL: "❌"}


def agg_inventory(since, until):
    body = {"size": 0, "query": E.range_filter(since, until),
            "aggs": {"ds": {"terms": {"field": "data_stream.dataset", "size": 200},
                            "aggs": {"mn": {"min": {"field": "@timestamp"}},
                                     "mx": {"max": {"field": "@timestamp"}}}}}}
    res = E.search("logs-*,metrics-*", body)
    rows = []
    for b in res["aggregations"]["ds"]["buckets"]:
        mn, mx = b["mn"]["value"], b["mx"]["value"]
        span_min = (mx - mn) / 60000.0 if (mn and mx) else 0
        rate = b["doc_count"] / span_min if span_min > 0 else 0
        rows.append({"dataset": b["key"], "count": b["doc_count"],
                     "min": b["mn"]["value_as_string"], "max": b["mx"]["value_as_string"],
                     "span_min": round(span_min, 1), "per_min": round(rate, 1)})
    rows.sort(key=lambda r: r["count"], reverse=True)
    return rows


def check_coverage(since, until, datasets, bucket="5m", max_gap_buckets=2):
    """date_histogram per dataset; flag runs of empty buckets (outages)."""
    out = []
    for ds in datasets:
        body = {"size": 0, "query": {"bool": {"filter": [
                    {"term": {"data_stream.dataset": ds}}, E.range_filter(since, until)]}},
                "aggs": {"h": {"date_histogram": {"field": "@timestamp",
                               "fixed_interval": bucket, "min_doc_count": 0}}}}
        try:
            res = E.search(E.dataset_index(ds), body)
        except E.ESError:
            continue
        buckets = res["aggregations"]["h"]["buckets"]
        if not buckets:
            out.append({"dataset": ds, "status": WARN, "note": "no data in window"})
            continue
        # ignore leading/trailing empties (window edges); find interior gaps
        nz = [i for i, b in enumerate(buckets) if b["doc_count"] > 0]
        if not nz:
            out.append({"dataset": ds, "status": WARN, "note": "no data in window"})
            continue
        interior = buckets[nz[0]:nz[-1] + 1]
        empties = [b["key_as_string"] for b in interior if b["doc_count"] == 0]
        # longest consecutive empty run
        longest, cur = 0, 0
        for b in interior:
            cur = cur + 1 if b["doc_count"] == 0 else 0
            longest = max(longest, cur)
        status = PASS if longest <= max_gap_buckets else (WARN if longest <= 6 else FAIL)
        out.append({"dataset": ds, "status": status,
                    "empty_buckets": len(empties),
                    "longest_gap_buckets": longest,
                    "note": f"{longest*5}min max gap" if longest else "continuous"})
    return out


def check_skew(since, until):
    """Fraction of docs whose @timestamp is >300s ahead of event.ingested."""
    out = []
    skew_q = {"script": {"script": {"source":
        "if(!doc.containsKey('event.ingested')||doc['event.ingested'].empty) return false;"
        "return doc['@timestamp'].value.toInstant().toEpochMilli()"
        " - doc['event.ingested'].value.toInstant().toEpochMilli() > 300000;"}}}
    for ds in E.SKEW_WATCH:
        base = [{"term": {"data_stream.dataset": ds}}, E.range_filter(since, until)]
        try:
            total = E.count(E.dataset_index(ds), {"bool": {"filter": base}})
            if total == 0:
                continue
            skewed = E.count(E.dataset_index(ds),
                             {"bool": {"filter": base, "must": [skew_q]}})
        except E.ESError as e:
            out.append({"dataset": ds, "status": WARN, "note": str(e)[:80]})
            continue
        pct = 100 * skewed / total
        status = PASS if pct < 0.1 else (WARN if pct < 2 else FAIL)
        out.append({"dataset": ds, "total": total, "skewed": skewed,
                    "pct": round(pct, 3), "status": status})
    return out


def _hosts(index, ds, since, until, size=100):
    body = {"size": 0, "query": {"bool": {"filter": [
                {"term": {"data_stream.dataset": ds}}, E.range_filter(since, until)]}},
            "aggs": {"h": {"terms": {"field": "host.name", "size": size}}}}
    try:
        res = E.search(index, body)
        return {b["key"] for b in res["aggregations"]["h"]["buckets"]}
    except E.ESError:
        return set()


def check_hosts(since, until):
    """Derive the live fleet from the metrics firehose, then flag any box that
    is alive but NOT shipping its Windows Security / Sysmon channel."""
    win_fleet = _hosts("metrics-windows.perfmon-*", "windows.perfmon", since, until)
    if not win_fleet:  # fallback
        win_fleet = _hosts("metrics-windows.service-*", "windows.service", since, until)
    lin_fleet = _hosts("metrics-system.cpu-*", "system.cpu", since, until)
    lin_fleet = {h for h in lin_fleet if h not in win_fleet}

    report = {"windows_fleet": sorted(win_fleet), "linux_fleet": sorted(lin_fleet),
              "checks": []}
    for ds, fleet in [("system.security", win_fleet),
                      ("windows.sysmon_operational", win_fleet)]:
        present = _hosts(E.dataset_index(ds), ds, since, until)
        missing = sorted(fleet - present)
        status = PASS if not missing else (WARN if len(missing) <= 1 else FAIL)
        report["checks"].append({"dataset": ds, "present": len(present & fleet),
                                 "fleet": len(fleet), "missing": missing,
                                 "status": status})
    # linux auth coverage (informational)
    la = _hosts(E.dataset_index("system.syslog"), "system.syslog", since, until)
    report["checks"].append({"dataset": "system.syslog", "present": len(la & lin_fleet),
                             "fleet": len(lin_fleet),
                             "missing": sorted(lin_fleet - la), "status": PASS})
    return report


def check_labels(since, until):
    ds = "web.gaky_access"
    base = [{"term": {"data_stream.dataset": ds}}, E.range_filter(since, until)]
    try:
        total = E.count(E.dataset_index(ds), {"bool": {"filter": base}})
    except E.ESError as e:
        return {"status": WARN, "note": str(e)[:80]}
    if total == 0:
        return {"status": WARN, "note": "no web.gaky_access docs"}
    # fill ratio of gaky_endpoint_id (not missing / not 'unknown')
    labelled = E.count(E.dataset_index(ds), {"bool": {"filter": base,
        "must": [{"exists": {"field": "gaky_endpoint_id"}}],
        "must_not": [{"term": {"gaky_endpoint_id": "unknown"}}]}})
    # endpoint id distribution
    body = {"size": 0, "query": {"bool": {"filter": base}},
            "aggs": {"e": {"terms": {"field": "gaky_endpoint_id", "size": 25}},
                     "v": {"terms": {"field": "gaky_vuln_class", "size": 25}}}}
    agg = E.search(E.dataset_index(ds), body)["aggregations"]
    pct = 100 * labelled / total
    status = PASS if pct >= 20 else WARN   # benign day is mostly nginx_status noise
    return {"status": status, "total": total, "labelled": labelled, "pct": round(pct, 1),
            "top_endpoints": [(b["key"], b["doc_count"]) for b in agg["e"]["buckets"][:10]],
            "vuln_classes": [(b["key"], b["doc_count"]) for b in agg["v"]["buckets"][:10]]}


# Suricata signature-class regex: these categories are "an actual attack was
# seen on the wire" (as opposed to STREAM/INFO/protocol-anomaly noise, which is
# normal background on a benign day). On the benign day these must be ~0; on the
# attack day they are the ground-truth network IOCs.
import re
_ATTACK_SIG = re.compile(
    r"\b(EXPLOIT|WEB_SERVER|WEB_SPECIFIC_APPS|WEB_CLIENT|SCAN|ATTACK_RESPONSE|"
    r"TROJAN|MALWARE|CNC|COINMINER|SHELLCODE|USER_AGENTS|CVE|SQL[ _]?INJECTION|"
    r"ET ACTIVE|DOS|ET WORM|ET MOBILE_MALWARE|ET HUNTING)\b", re.I)


def check_benign(since, until):
    """On the benign day this is a 'nothing attacker-like leaked in' gate. It is
    tuned for THIS range, which *intentionally* fires detection rules on GHOSTS
    benign twins -- so a non-zero detection-alert count is expected and does not
    fail the gate. What fails it is genuine attack evidence: Suricata exploit/
    scan/CNC signatures, or a high-severity Wazuh storm."""
    out = {}
    # 1. Kibana security detection alerts -- EXPECTED non-zero here (benign twins
    #    + prebuilt rules on background traffic). Report count + top rules.
    try:
        out["detection_alerts"] = E.count(E.ALERT_INDEX, E.range_filter(since, until))
        body = {"size": 0, "query": E.range_filter(since, until),
                "aggs": {"r": {"terms": {"field": "kibana.alert.rule.name", "size": 200}},
                         "sev": {"terms": {"field": "kibana.alert.severity", "size": 5}}}}
        ar = E.search(E.ALERT_INDEX, body)["aggregations"]
        all_rules = [(b["key"], b["doc_count"]) for b in ar["r"]["buckets"]]
        out["alert_top_rules"] = all_rules[:15]
        out["alert_severity"] = [(b["key"], b["doc_count"]) for b in ar["sev"]["buckets"]]
        out["alert_high"] = sum(b["doc_count"] for b in ar["sev"]["buckets"]
                                if b["key"] in ("high", "critical"))
        # benign-day FALSE POSITIVES of our own GAKY-ATK-* demo rules: how often
        # each attack-labelled rule fires on purely benign background traffic.
        # This is the FP baseline to subtract/know before the attack day.
        fp = {}
        for rule, n in all_rules:
            if rule and rule.startswith("GAKY-ATK"):
                fp[rule] = n
        out["atk_rule_fp"] = sorted(fp.items(), key=lambda x: -x[1])
        out["atk_rule_fp_total"] = sum(fp.values())
    except E.ESError:
        out["detection_alerts"] = None
        out["alert_top_rules"] = out["alert_severity"] = None
        out["alert_high"] = 0
        out["atk_rule_fp"] = []; out["atk_rule_fp_total"] = 0
    # 2. Wazuh alert level distribution; "high" = level >= 12 (0-15 scale)
    try:
        body = {"size": 0, "query": {"bool": {"filter": [
                    {"term": {"data_stream.dataset": "wazuh.alerts"}}, E.range_filter(since, until)]}},
                "aggs": {"lvl": {"terms": {"field": "rule.level", "size": 20,
                                           "order": {"_key": "desc"}}}}}
        wa = E.search(E.dataset_index("wazuh.alerts"), body)["aggregations"]["lvl"]["buckets"]
        out["wazuh_levels"] = [(b["key"], b["doc_count"]) for b in wa]
        out["wazuh_high"] = sum(b["doc_count"] for b in wa if b["key"] >= 12)
    except E.ESError:
        out["wazuh_levels"] = None
        out["wazuh_high"] = 0
    # 3. Suricata alert signatures, split attack-class vs background noise
    try:
        body = {"size": 0, "query": {"bool": {"filter": [
                    {"term": {"data_stream.dataset": "suricata.eve"}},
                    {"term": {"suricata.eve.event_type": "alert"}}, E.range_filter(since, until)]}},
                "track_total_hits": True,
                "aggs": {"sig": {"terms": {"field": "suricata.eve.alert.signature", "size": 50}}}}
        sr = E.search(E.dataset_index("suricata.eve"), body)
        out["suricata_alert_total"] = sr["hits"]["total"]["value"]
        sigs = [(b["key"], b["doc_count"]) for b in sr["aggregations"]["sig"]["buckets"]]
        attack = [(s, n) for s, n in sigs if _ATTACK_SIG.search(s)]
        out["suricata_attack_sigs"] = attack
        out["suricata_attack_total"] = sum(n for _, n in attack)
        out["suricata_top_sigs"] = sigs[:12]
    except E.ESError:
        out["suricata_top_sigs"] = out["suricata_attack_sigs"] = None
        out["suricata_attack_total"] = 0
    # verdict: FAIL only on genuine wire/HIDS attack evidence (Suricata attack-
    # class sigs, or Wazuh level >=12). Kibana detection alerts -- even high-sev
    # GAKY-ATK rules -- are the detection layer reacting to benign twins BY
    # DESIGN here, so they warn + get reported (FP baseline), never fail the gate.
    attack_evidence = (out.get("suricata_attack_total") or 0) + (out.get("wazuh_high") or 0)
    if attack_evidence > 0:
        out["status"] = FAIL
    elif out.get("detection_alerts"):
        out["status"] = WARN   # expected: benign-twin / FP detections present
    else:
        out["status"] = PASS
    out["note"] = ("benign twins fire detection rules by design; the gate FAILs "
                   "only on Suricata attack-class sigs or Wazuh level>=12. "
                   "GAKY-ATK rule firings today = their benign false-positive rate.")
    return out


# ---------------------------------------------------------------------------
def render_md(r) -> str:
    L = []
    L.append(f"# GAKY baseline profile — {r['label']}")
    L.append(f"\n**Window:** `{r['since']}` → `{r['until']}`  ·  "
             f"**Generated:** {r['generated_at']}  ·  **ES:** {r['es_url']}\n")
    # overall
    worst = FAIL if any(s == FAIL for s in r["statuses"]) else (
            WARN if any(s == WARN for s in r["statuses"]) else PASS)
    L.append(f"**Overall: {MARK[worst]} {worst}**\n")

    L.append("## 1. Inventory\n")
    L.append("| dataset | docs | docs/min | span (min) | first | last |")
    L.append("|---|--:|--:|--:|---|---|")
    for row in r["inventory"][:60]:
        L.append(f"| {row['dataset']} | {row['count']:,} | {row['per_min']} | "
                 f"{row['span_min']} | {row['min']} | {row['max']} |")

    L.append(f"\n## 2. Coverage (collection continuity) — {MARK[r['coverage_status']]}\n")
    L.append("| dataset | status | longest gap | empty 5-min buckets |")
    L.append("|---|:--:|---|--:|")
    for c in r["coverage"]:
        L.append(f"| {c['dataset']} | {MARK[c['status']]} | {c.get('note','')} | {c.get('empty_buckets','-')} |")

    L.append(f"\n## 3. Clock skew (@timestamp vs event.ingested >300s) — {MARK[r['skew_status']]}\n")
    L.append("| dataset | docs | skewed | % |")
    L.append("|---|--:|--:|--:|")
    for c in r["skew"]:
        L.append(f"| {c['dataset']} | {c.get('total','-')} | {c.get('skewed','-')} | {c.get('pct','-')} {MARK[c['status']]} |")

    L.append(f"\n## 4. Host coverage — {MARK[r['hosts']['status']]}\n")
    L.append(f"- **Windows fleet ({len(r['hosts']['windows_fleet'])}):** "
             f"{', '.join(r['hosts']['windows_fleet'])}")
    L.append(f"- **Linux fleet ({len(r['hosts']['linux_fleet'])}):** "
             f"{', '.join(r['hosts']['linux_fleet'])}\n")
    L.append("| security dataset | shipping / fleet | missing boxes | status |")
    L.append("|---|--:|---|:--:|")
    for c in r["hosts"]["checks"]:
        miss = ", ".join(c["missing"]) if c["missing"] else "—"
        L.append(f"| {c['dataset']} | {c['present']}/{c['fleet']} | {miss} | {MARK[c['status']]} |")

    lab = r["labels"]
    L.append(f"\n## 5. Web label coverage — {MARK[lab['status']]}\n")
    if "total" in lab:
        L.append(f"- `gaky_endpoint_id` filled on **{lab['labelled']:,}/{lab['total']:,}** "
                 f"({lab['pct']}%) web requests (rest = `/nginx_status` + unmatched noise)")
        L.append(f"- top endpoints: {lab['top_endpoints']}")
        L.append(f"- vuln classes: {lab['vuln_classes']}")
    else:
        L.append(f"- {lab.get('note','')}")

    b = r["benign"]
    L.append(f"\n## 6. Benign sanity — {MARK[b['status']]}\n")
    L.append(f"> {b.get('note','')}\n")
    L.append(f"- **Suricata attack-class signatures (the real benign-day gate): "
             f"{b.get('suricata_attack_total', 0)}** "
             f"of {b.get('suricata_alert_total','?')} total alerts")
    if b.get("suricata_attack_sigs"):
        L.append(f"    - ⚠️ attack-class seen: {b['suricata_attack_sigs']}")
    L.append(f"- Kibana detection alerts (expected non-zero from benign twins): "
             f"**{b['detection_alerts']}**, high/critical = {b.get('alert_high',0)}")
    if b.get("alert_top_rules"):
        L.append(f"    - top rules: {b['alert_top_rules'][:8]}")
    L.append(f"- **GAKY-ATK rule firings on the benign baseline (false-positive rate "
             f"to know before the attack day): {b.get('atk_rule_fp_total',0)}**")
    if b.get("atk_rule_fp"):
        for rule, n in b["atk_rule_fp"]:
            L.append(f"    - `{rule}` → {n}")
    L.append(f"- Wazuh level histogram (level ≥12 = {b.get('wazuh_high','?')}): {b.get('wazuh_levels')}")
    L.append(f"- Suricata top signatures (incl. noise): {b.get('suricata_top_sigs')}")
    L.append("\n---\n*Re-run this on the attack day: items 2–4 (collection health) "
             "must stay green, while items 5–6 are expected to light up — section 6's "
             "Suricata attack-class count becomes the network IOC ground truth.*")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default=None, help="ISO or now-expr (default today 00:00Z)")
    ap.add_argument("--until", default="now")
    ap.add_argument("--label", default="benign")
    ap.add_argument("--run", default=None, help="data run dir to write the report into")
    ap.add_argument("--inventory-only", action="store_true")
    args = ap.parse_args()

    since = args.since or E.today_start_iso()
    until = args.until
    try:
        info = E.ping()
    except E.ESError as e:
        sys.exit(f"ERROR: {e}")

    print(f"profiling {E.ES_URL} (v{info['version']['number']})  {since} -> {until}\n")
    inv = agg_inventory(since, until)
    if args.inventory_only:
        print(f"{'dataset':40} {'count':>12} {'per_min':>9}  {'first':24} {'last':24}")
        for row in inv:
            print(f"{row['dataset']:40} {row['count']:>12,} {row['per_min']:>9}  "
                  f"{row['min']:24} {row['max']:24}")
        return

    # which datasets to coverage-check: the core set that actually has data
    present = {r["dataset"] for r in inv}
    cov_targets = [d for d in E.SECURITY + ["zeek.connection", "zeek.http",
                   "network_traffic.flow", "nginx.access"] if d in present]

    print("running checks: coverage, skew, hosts, labels, benign ...")
    coverage = check_coverage(since, until, cov_targets)
    skew = check_skew(since, until)
    hosts = check_hosts(since, until)
    labels = check_labels(since, until)
    benign = check_benign(since, until)

    cov_status = FAIL if any(c["status"] == FAIL for c in coverage) else (
                 WARN if any(c["status"] == WARN for c in coverage) else PASS)
    skew_status = FAIL if any(c["status"] == FAIL for c in skew) else (
                  WARN if any(c["status"] == WARN for c in skew) else PASS)
    hosts["status"] = FAIL if any(c["status"] == FAIL for c in hosts["checks"]) else (
                      WARN if any(c["status"] == WARN for c in hosts["checks"]) else PASS)

    report = {
        "label": args.label, "since": since, "until": until,
        "generated_at": E.now_iso(), "es_url": E.ES_URL,
        "inventory": inv, "coverage": coverage, "coverage_status": cov_status,
        "skew": skew, "skew_status": skew_status, "hosts": hosts,
        "labels": labels, "benign": benign,
        "statuses": [cov_status, skew_status, hosts["status"],
                     labels["status"], benign["status"]],
    }

    outdir = args.run or "."
    os.makedirs(outdir, exist_ok=True)
    jp = os.path.join(outdir, "baseline_report.json")
    mp = os.path.join(outdir, "baseline_report.md")
    with open(jp, "w") as f:
        json.dump(report, f, indent=2)
    md = render_md(report)
    with open(mp, "w") as f:
        f.write(md)

    # console summary
    print("\n" + "=" * 64)
    for name, st in [("coverage", cov_status), ("skew", skew_status),
                     ("hosts", hosts["status"]), ("labels", labels["status"]),
                     ("benign", benign["status"])]:
        print(f"  {MARK[st]} {name}")
    print("=" * 64)
    print(f"report: {mp}\n        {jp}")


if __name__ == "__main__":
    main()
