#!/usr/bin/env python3
"""
sensors.py -- multi-sensor analysis of a GAKY run: network (Zeek + Suricata),
HIDS (Wazuh) and the ELK detection alerts. Complements the host/social analysis.

All stats come from Elasticsearch aggregations over the run window (full data,
fast), so this works on the live SIEM without exporting the big network datasets.
Six figures + a JSON summary:

  net_overview   connections by transport/direction, top internal/external talkers
  dns_overview   top queried names, query types, NXDOMAIN rate
  http_overview  methods, status codes, top virtual hosts
  suricata       event-type mix, top alert categories/signatures, attack-class vs noise
  wazuh          rule-level histogram, top rules, MITRE technique coverage, agents
  alerts         ELK detection alerts: top rules, severity, source, MITRE tactics, timeline

On the benign day this is the baseline; re-run on the attack day and the IDS /
HIDS / detection panels light up with the adversary's signal.

Usage:  python3 sensors.py [--run ../data/benign-2026-11-25] [--since now-18h]
"""
from __future__ import annotations
import argparse, json, os, re
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import esutil as E
import gakydata as G
import pubstyle

# attack-class Suricata signature categories (vs background noise)
ATTACK_SIG = re.compile(r"\b(EXPLOIT|WEB[_ ]?SERVER|WEB[_ ]?SPECIFIC|WEB[_ ]?CLIENT|SCAN|"
                        r"ATTACK[_ ]?RESPONSE|TROJAN|MALWARE|CNC|SHELLCODE|CVE|SQL|DOS|HUNTING)\b", re.I)


def terms(index, field, since, until, size=15, extra=None):
    flt = [E.range_filter(since, until)] + (extra or [])
    body = {"size": 0, "query": {"bool": {"filter": flt}},
            "aggs": {"t": {"terms": {"field": field, "size": size}}}}
    try:
        b = E.search(index, body)["aggregations"]["t"]["buckets"]
        return [(x["key"], x["doc_count"]) for x in b]
    except E.ESError:
        return []


def hist_over_time(index, since, until, interval="30m", extra=None):
    flt = [E.range_filter(since, until)] + (extra or [])
    body = {"size": 0, "query": {"bool": {"filter": flt}},
            "aggs": {"h": {"date_histogram": {"field": "@timestamp",
                     "fixed_interval": interval, "min_doc_count": 0}}}}
    try:
        b = E.search(index, body)["aggregations"]["h"]["buckets"]
        return [pd.to_datetime(x["key_as_string"]) for x in b], [x["doc_count"] for x in b]
    except E.ESError:
        return [], []


def barh(ax, pairs, title, color="#4C78A8", fmt=str):
    pairs = pairs[::-1]
    ax.barh([fmt(k) for k, _ in pairs], [v for _, v in pairs], color=color)
    ax.set_title(title)


# --------------------------------------------------------------------------
def fig_network(since, until, snap):
    idx = "logs-zeek.connection-*"
    fig, ax = plt.subplots(2, 2, figsize=(14, 10))
    tp = terms(idx, "network.transport", since, until, 8)
    ax[0, 0].bar([k for k, _ in tp], [v for _, v in tp], color="#54A24B")
    ax[0, 0].set_title("Connections by transport"); ax[0, 0].set_yscale("log")
    di = terms(idx, "network.direction", since, until, 8)
    ax[0, 1].bar([k for k, _ in di], [v for _, v in di], color="#72B7B2")
    ax[0, 1].set_title("Connections by direction")
    barh(ax[1, 0], terms(idx, "source.ip", since, until, 12), "Top source hosts", "#4C78A8")
    barh(ax[1, 1], terms(idx, "destination.ip", since, until, 12), "Top destination hosts", "#B279A2")
    fig.suptitle("Network layer (Zeek connections)", y=1.0)
    p = pubstyle.savefig(fig, *_fd(snap), "sensor_network")
    return p, {"transport": tp, "direction": di}


def fig_dns(since, until, snap):
    idx = "logs-zeek.dns-*"
    fig, ax = plt.subplots(1, 2, figsize=(14, 5.5))
    barh(ax[0], terms(idx, "dns.question.name", since, until, 14), "Top DNS queries", "#F58518")
    qt = terms(idx, "dns.question.type", since, until, 10)
    ax[1].bar([k for k, _ in qt], [v for _, v in qt], color="#54A24B")
    ax[1].set_title("DNS query types"); ax[1].set_yscale("log")
    fig.suptitle("DNS layer (Zeek)", y=1.02)
    p = pubstyle.savefig(fig, *_fd(snap), "sensor_dns")
    return p, {"qtypes": qt}


def fig_http(since, until, snap):
    idx = "logs-zeek.http-*"
    fig, ax = plt.subplots(1, 2, figsize=(14, 5.5))
    m = terms(idx, "http.request.method", since, until, 10)
    ax[0].bar([k for k, _ in m], [v for _, v in m], color="#4C78A8")
    ax[0].set_title("HTTP methods"); ax[0].set_yscale("log")
    barh(ax[1], terms(idx, "url.domain", since, until, 12), "Top HTTP hosts", "#B279A2")
    fig.suptitle("HTTP layer (Zeek)", y=1.02)
    p = pubstyle.savefig(fig, *_fd(snap), "sensor_http")
    return p, {"methods": m}


def fig_suricata(since, until, snap):
    idx = "logs-suricata.eve-*"
    alert = [{"term": {"suricata.eve.event_type": "alert"}}]
    fig, ax = plt.subplots(2, 2, figsize=(14, 10))
    et = terms(idx, "suricata.eve.event_type", since, until, 12)
    barh(ax[0, 0], et, "Suricata event types", "#9D755D")
    cats = terms(idx, "suricata.eve.alert.category", since, until, 12, alert)
    barh(ax[0, 1], cats, "Top alert categories", "#E45756")
    sev = terms(idx, "suricata.eve.alert.severity", since, until, 6, alert)
    ax[1, 0].bar([str(k) for k, _ in sev], [v for _, v in sev], color="#F58518")
    ax[1, 0].set_title("Alert severity (1=high)")
    # attack-class vs noise over time
    t, y = hist_over_time(idx, since, until, "30m", alert)
    if t:
        ax[1, 1].plot(t, y, color="#888", label="all alerts")
    sigs = terms(idx, "suricata.eve.alert.signature", since, until, 50, alert)
    atk = sum(n for s, n in sigs if ATTACK_SIG.search(str(s)))
    ax[1, 1].set_title(f"Alert rate (attack-class sigs: {atk})"); ax[1, 1].legend(fontsize=8)
    fig.autofmt_xdate()
    fig.suptitle("Network IDS (Suricata)", y=1.0)
    p = pubstyle.savefig(fig, *_fd(snap), "sensor_suricata")
    return p, {"event_types": et, "top_categories": cats[:8], "attack_class_sigs": atk,
               "top_signatures": sigs[:10]}


def fig_wazuh(since, until, snap):
    idx = "logs-wazuh.alerts-*"
    fig, ax = plt.subplots(1, 3, figsize=(17, 5.5))
    lv = terms(idx, "rule.level", since, until, 16)
    lv = sorted(lv, key=lambda x: x[0])
    ax[0].bar([str(k) for k, _ in lv], [v for _, v in lv], color="#E45756")
    ax[0].set_title("Wazuh rule levels"); ax[0].set_yscale("log")
    barh(ax[1], terms(idx, "rule.description", since, until, 12), "Top Wazuh rules", "#4C78A8",
         fmt=lambda s: (str(s)[:38]))
    barh(ax[2], terms(idx, "rule.mitre.technique", since, until, 12), "MITRE techniques (Wazuh)", "#B279A2",
         fmt=lambda s: str(s)[:30])
    fig.suptitle("Host IDS (Wazuh)", y=1.02)
    p = pubstyle.savefig(fig, *_fd(snap), "sensor_wazuh")
    high = sum(v for k, v in lv if k >= 12)
    return p, {"levels": lv, "level_ge12": high}


def fig_alerts(since, until, snap):
    idx = E.ALERT_INDEX
    fig, ax = plt.subplots(2, 2, figsize=(14, 10))
    barh(ax[0, 0], terms(idx, "kibana.alert.rule.name", since, until, 12), "Top detection rules",
         "#E45756", fmt=lambda s: str(s)[:40])
    sev = terms(idx, "kibana.alert.severity", since, until, 6)
    order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    sev = sorted(sev, key=lambda x: order.get(x[0], 9))
    ax[0, 1].bar([k for k, _ in sev], [v for _, v in sev],
                 color=["#54A24B", "#F58518", "#E45756", "#7A0177"][:len(sev)])
    ax[0, 1].set_title("Alert severity")
    barh(ax[1, 0], terms(idx, "kibana.alert.original_event.dataset", since, until, 10),
         "Alert source dataset", "#4C78A8")
    t, y = hist_over_time(idx, since, until, "30m")
    if t:
        ax[1, 1].plot(t, y, color="#E45756")
    ax[1, 1].set_title("Detection-alert rate"); fig.autofmt_xdate()
    fig.suptitle("Detection alerts (ELK Security)", y=1.0)
    p = pubstyle.savefig(fig, *_fd(snap), "sensor_alerts")
    # GAKY-ATK split + MITRE tactics
    rules = terms(idx, "kibana.alert.rule.name", since, until, 300)
    atk = sum(n for r, n in rules if str(r).startswith("GAKY-ATK"))
    tac = terms(idx, "kibana.alert.rule.threat.tactic.name", since, until, 15)
    return p, {"severity": sev, "gaky_atk_firings": atk, "total_rules": len(rules),
               "tactics": tac}


def _fd(snap):
    fig, _ = G.ensure_outdirs(snap)
    return (fig,)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None); ap.add_argument("--label", default="benign")
    ap.add_argument("--since", default=None); ap.add_argument("--until", default="now")
    args = ap.parse_args()
    snap = G.find_snapshot(args.label, args.run)
    man = G.manifest(snap)
    since = args.since or man["since"]; until = args.until if args.since else man["until"]
    pubstyle.apply()
    print(f"snapshot: {snap}\nwindow: {since} -> {until}\n")

    out = {}
    for name, fn in [("network", fig_network), ("dns", fig_dns), ("http", fig_http),
                     ("suricata", fig_suricata), ("wazuh", fig_wazuh), ("alerts", fig_alerts)]:
        try:
            p, s = fn(since, until, snap)
            out[name] = s
            print(f"  [{name}] {os.path.basename(p)}")
        except Exception as e:
            print(f"  [{name}] FAILED: {e}")
    with open(os.path.join(snap, "sensors_summary.json"), "w") as f:
        json.dump(out, f, indent=2, default=str)
    print("\n=== highlights ===")
    print("  Suricata attack-class sigs:", out.get("suricata", {}).get("attack_class_sigs"))
    print("  Wazuh level>=12:", out.get("wazuh", {}).get("level_ge12"))
    print("  Detection rules fired:", out.get("alerts", {}).get("total_rules"),
          "| GAKY-ATK firings:", out.get("alerts", {}).get("gaky_atk_firings"))
    print("  Alert MITRE tactics:", [t for t, _ in out.get("alerts", {}).get("tactics", [])][:8])


if __name__ == "__main__":
    main()
