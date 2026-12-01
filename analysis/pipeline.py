#!/usr/bin/env python3
"""
pipeline.py -- end-to-end generation+collection timing for a GAKY run.

Combines two latencies into the full "workflow run -> SOC sees it" picture:

  * dispatch -> execution   (GHOSTS: machine_updates -> history_timeline), from
    collect_ghosts.py / gakydata.ghosts_latency  (agent poll delay).
  * execution -> ELK        (SIEM ingest latency, @timestamp -> event.ingested),
    measured per sensor directly in Elasticsearch.

Figures:
  sensor_ingest_latency   per-sensor ingest delay (host vs HIDS vs network)
  pipeline_waterfall      cumulative time from workflow dispatch to SOC visibility,
                          per sensor layer
and a telemetry-coverage check: what fraction of generated Command actions leave a
matching Sysmon process on the same host.

Usage:  python3 pipeline.py [--run ../data/benign-2026-11-25]
"""
from __future__ import annotations
import argparse, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import esutil as E
import gakydata as G
import pubstyle

SENSORS = [
    ("Sysmon (host)", "windows.sysmon_operational", "logs-windows.sysmon_operational-*", "#4C78A8"),
    ("Security (host)", "system.security", "logs-system.security-*", "#72B7B2"),
    ("Wazuh (HIDS)", "wazuh.alerts", "logs-wazuh.alerts-*", "#E45756"),
    ("Suricata (NIDS)", "suricata.eve", "logs-suricata.eve-*", "#F58518"),
    ("Zeek (network)", "zeek.connection", "logs-zeek.connection-*", "#54A24B"),
]


def ingest_samples(ds, idx, since, until, n=600):
    body = {"size": n, "query": {"bool": {"filter": [
                {"term": {"data_stream.dataset": ds}},
                {"range": {"@timestamp": {"gte": since, "lte": until}}},
                {"exists": {"field": "event.ingested"}}]}},
            "_source": ["@timestamp", "event.ingested"], "sort": [{"@timestamp": "desc"}]}
    try:
        hits = E.search(idx, body)["hits"]["hits"]
    except E.ESError:
        return pd.Series(dtype=float)
    d = []
    for x in hits:
        s = x["_source"]
        ts = pd.to_datetime(s["@timestamp"])
        ev = s.get("event", {})
        ing = pd.to_datetime(ev["ingested"] if isinstance(ev, dict) and "ingested" in ev
                             else s.get("event.ingested"))
        if pd.notna(ts) and pd.notna(ing):
            d.append((ing - ts).total_seconds())
    d = pd.Series(d)
    return d[(d > -5) & (d < 900)]


def fig_ingest(since, until, snap):
    data, labels, colors, stats = [], [], [], {}
    for name, ds, idx, col in SENSORS:
        s = ingest_samples(ds, idx, since, until)
        if len(s):
            data.append(s.values); labels.append(name); colors.append(col)
            stats[ds] = {"median": round(float(s.median()), 1), "p90": round(float(s.quantile(.9)), 1), "n": len(s)}
    fig, ax = plt.subplots(figsize=(12, 6))
    bp = ax.boxplot(data, vert=False, tick_labels=labels, showfliers=False, patch_artist=True, showmeans=True)
    for patch, c in zip(bp["boxes"], colors):
        patch.set_facecolor(c); patch.set_alpha(0.7)
    ax.set_xlabel(r"SIEM ingest latency: event $@timestamp \rightarrow$ event.ingested (s)")
    ax.set_title("Time from an event happening to the SOC indexing it, by sensor")
    ax.invert_yaxis()
    p = pubstyle.savefig(fig, G.ensure_outdirs(snap)[0], "sensor_ingest_latency")
    return p, stats


def fig_waterfall(since, until, snap, ingest_stats, dispatch_med):
    """Cumulative time from workflow dispatch to SOC visibility, per sensor."""
    host = ingest_stats.get("windows.sysmon_operational", {}).get("median", 5)
    rows = [("Action executes on host", dispatch_med, "#9A9A9A")]
    for name, ds, _, col in SENSORS:
        ing = ingest_stats.get(ds, {}).get("median")
        if ing is not None:
            rows.append((f"Visible in {name}", dispatch_med + ing, col))
    rows.sort(key=lambda r: r[1])
    fig, ax = plt.subplots(figsize=(12, 6))
    y = np.arange(len(rows))
    ax.barh(y, [r[1] for r in rows], color=[r[2] for r in rows], alpha=0.85)
    ax.axvline(dispatch_med, color="#333", ls="--", lw=1,
               label=f"dispatch$\\rightarrow$execution ({dispatch_med:.0f}s)")
    for i, (lab, v, _) in enumerate(rows):
        ax.text(v + 1, i, f"{v:.0f}s", va="center", fontsize=9)
    ax.set_yticks(y); ax.set_yticklabels([r[0] for r in rows]); ax.invert_yaxis()
    ax.set_xlabel("cumulative time from workflow dispatch (s)")
    ax.set_title("End-to-end latency: workflow dispatch $\\rightarrow$ SOC visibility")
    ax.legend(loc="lower right")
    p = pubstyle.savefig(fig, G.ensure_outdirs(snap)[0], "pipeline_waterfall")
    return p, rows


def telemetry_coverage(snap, since, until, sample=60):
    """Fraction of recent Command executions with a matching Sysmon process on the
    same host within +-180s -- does a generated action leave host telemetry?"""
    up, hi = G.load_ghosts(snap)
    if hi.empty:
        return None
    cmds = hi[(hi.handler == "Command") & hi.machine.notna()].tail(sample)
    hit = 0; tested = 0
    for _, r in cmds.iterrows():
        host = str(r["machine"]).lower()
        cl = str(r["command"])
        # distinctive token: first long path/arg
        tok = next((w for w in cl.replace('"', " ").split() if len(w) > 10 and "/" not in w[:2]), None)
        t = pd.to_datetime(r["createdutc"])
        body = {"size": 0, "query": {"bool": {"filter": [
                    {"term": {"data_stream.dataset": "windows.sysmon_operational"}},
                    {"term": {"event.code": "1"}},
                    {"range": {"@timestamp": {"gte": str(t - pd.Timedelta(seconds=180)),
                                              "lte": str(t + pd.Timedelta(seconds=180))}}}],
                "should": [{"match_phrase": {"process.command_line": tok}}] if tok else [],
                "minimum_should_match": 1 if tok else 0}}}
        try:
            c = E.search("logs-windows.sysmon_operational-*", body)["hits"]["total"]["value"]
        except E.ESError:
            continue
        tested += 1; hit += 1 if c > 0 else 0
    return {"tested": tested, "with_sysmon": hit,
            "coverage": round(hit / tested, 3) if tested else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None); ap.add_argument("--label", default="benign")
    args = ap.parse_args()
    snap = G.find_snapshot(args.label, args.run)
    man = G.manifest(snap); since, until = man["since"], man["until"]
    pubstyle.apply()
    print(f"snapshot: {snap}\n")

    pi, stats = fig_ingest(since, until, snap)
    print("[ingest] per-sensor median/p90:")
    for ds, s in stats.items():
        print(f"   {ds:30} median {s['median']}s  p90 {s['p90']}s")
    up, hi = G.load_ghosts(snap)
    lat = G.ghosts_latency(up, hi)
    disp = float(lat.latency_s.median()) if not lat.empty else 59.0
    pw, rows = fig_waterfall(since, until, snap, stats, disp)
    print(f"\n[waterfall] dispatch->execution {disp:.0f}s; dispatch->SOC-visibility:")
    for lab, v, _ in rows:
        print(f"   {lab:28} {v:.0f}s")
    cov = telemetry_coverage(snap, since, until)
    print(f"\n[coverage] generated Command actions with matching Sysmon: {cov}")
    print(f"\nfigures: {pi}\n         {pw}")


if __name__ == "__main__":
    main()
