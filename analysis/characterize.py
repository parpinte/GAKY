#!/usr/bin/env python3
"""
characterize.py -- dataset characterization (study A): the figures + tables that
describe the artifact for the paper's "Dataset" section.

Produces:
  * dataset_volume.png / dataset_inventory.csv   -- docs per dataset, by layer
  * activity_timeline.png                        -- events/min over the run,
                                                    stacked by telemetry layer
  * host_activity.png / host_inventory.csv       -- events per host, by domain
  * dept_activity.png                            -- Windows events per department
  * a printed + JSON composition summary

Inventory/timeline come from ES aggregations (full data, cheap); host/department
breakdowns come from the exported snapshot. Pass --since/--until to match a run.

Usage:  python3 characterize.py [--run data/benign-2026-11-25]
"""
from __future__ import annotations
import argparse, json, os
from collections import defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import esutil as E
import gakydata as G

# telemetry layer of each dataset (for colouring / composition)
LAYER = {}
for d in E.SECURITY:
    LAYER[d] = "host" if d.startswith(("system.", "windows.")) else "hids/app"
for d in ["system.auth", "system.syslog"]:
    LAYER[d] = "host"
for d in ["web.gaky_access"]:
    LAYER[d] = "app"
for d in ["wazuh.alerts"]:
    LAYER[d] = "hids"
for d in ["suricata.eve"]:
    LAYER[d] = "network"
for d in E.NETWORK:
    LAYER[d] = "network"
LAYER_COLOR = {"host": "#4C78A8", "network": "#54A24B", "app": "#F58518",
               "hids": "#E45756", "hids/app": "#B279A2"}


def layer_of(ds):
    return LAYER.get(ds, "host" if ds.startswith(("system.", "windows.")) else "network")


def inventory(since, until):
    body = {"size": 0, "query": E.range_filter(since, until),
            "aggs": {"ds": {"terms": {"field": "data_stream.dataset", "size": 200}}}}
    res = E.search("logs-*,metrics-*", body)
    rows = [{"dataset": b["key"], "count": b["doc_count"], "layer": layer_of(b["key"])}
            for b in res["aggregations"]["ds"]["buckets"]]
    return pd.DataFrame(rows).sort_values("count", ascending=False)


def fig_volume(inv, snap):
    core = inv[inv.dataset.isin(E.SECURITY + E.NETWORK)].sort_values("count")
    fig, ax = plt.subplots(figsize=(10, 11))
    ax.barh(core.dataset, core["count"],
            color=[LAYER_COLOR.get(l, "#BBB") for l in core.layer])
    ax.set_xscale("log")
    ax.set_xlabel("documents (log scale)")
    ax.set_title("A1. Core dataset volume by telemetry layer")
    import matplotlib.patches as mp
    ax.legend(handles=[mp.Patch(color=c, label=l) for l, c in LAYER_COLOR.items()
                       if l in set(core.layer)], loc="lower right")
    return G.savefig(fig, snap, "dataset_volume.png")


def fig_timeline(since, until, snap):
    # events/min per layer via date_histogram on a representative dataset per layer
    layers = {"host": ["system.security", "windows.sysmon_operational", "windows.powershell"],
              "network": ["zeek.connection", "zeek.http", "network_traffic.flow", "suricata.eve"],
              "app": ["web.gaky_access"], "hids": ["wazuh.alerts"]}
    fig, ax = plt.subplots(figsize=(13, 5.5))
    for layer, dss in layers.items():
        body = {"size": 0, "query": {"bool": {"filter": [
                    {"terms": {"data_stream.dataset": dss}}, E.range_filter(since, until)]}},
                "aggs": {"h": {"date_histogram": {"field": "@timestamp",
                               "fixed_interval": "10m", "min_doc_count": 0}}}}
        try:
            b = E.search("logs-*,metrics-*", body)["aggregations"]["h"]["buckets"]
        except E.ESError:
            continue
        t = [pd.to_datetime(x["key_as_string"]) for x in b]
        y = [x["doc_count"] / 10.0 for x in b]   # per-minute
        ax.plot(t, y, label=layer, color=LAYER_COLOR.get(layer, "#BBB"), lw=1.6)
    ax.set_yscale("log")
    ax.set_ylabel("events / minute (log)")
    ax.set_title("A2. Telemetry rate over the run, by layer")
    ax.legend()
    fig.autofmt_xdate()
    return G.savefig(fig, snap, "activity_timeline.png")


def fig_hosts(snap):
    sec = G.load_security(snap)
    sysm = G.load_sysmon(snap)
    cnt = defaultdict(int)
    for df in (sec, sysm):
        if not df.empty:
            for h, n in df.host.value_counts().items():
                if h:
                    cnt[h] += int(n)
    s = pd.Series(cnt).sort_values()

    def domain(h):
        h = (h or "").lower()
        if h.startswith("mfg") or "mfg" in h:
            return "mfg.gaky.lab"
        if h.startswith("mob") or "mob" in h:
            return "mobilia.lab"
        return "gaky.lab"
    dcolor = {"gaky.lab": "#4C78A8", "mfg.gaky.lab": "#8C6D31", "mobilia.lab": "#637939"}
    fig, ax = plt.subplots(figsize=(10, max(4, 0.35 * len(s))))
    ax.barh(s.index, s.values, color=[dcolor[domain(h)] for h in s.index])
    ax.set_xlabel("security + Sysmon events")
    ax.set_title("A3. Events per host (colour = AD domain)")
    import matplotlib.patches as mp
    ax.legend(handles=[mp.Patch(color=c, label=d) for d, c in dcolor.items()])
    p = G.savefig(fig, snap, "host_activity.png")
    s.rename("events").rename_axis("host").reset_index().to_csv(
        os.path.join(G.ensure_outdirs(snap)[1], "host_inventory.csv"), index=False)
    return p, s


def fig_dept(snap):
    sec = G.load_security(snap)
    if sec.empty:
        return None
    u = sec[["target_user"]].dropna()
    u = u[~u.target_user.map(G.is_machine_or_system)]
    dept = u.target_user.map(G.dept_of).value_counts()
    dept = dept[dept.index != "Unknown"]
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.bar(dept.index, dept.values, color=[G.DEPT_COLORS.get(d, "#BBB") for d in dept.index])
    ax.set_ylabel("logon/auth events (4624 target user)")
    ax.set_title("A4. Windows authentication activity per department")
    plt.xticks(rotation=35, ha="right")
    return G.savefig(fig, snap, "dept_activity.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None)
    ap.add_argument("--label", default="benign")
    args = ap.parse_args()
    snap = G.find_snapshot(args.label, args.run)
    man = G.manifest(snap)
    since, until = man["since"], man["until"]
    _, tabdir = G.ensure_outdirs(snap)
    print(f"snapshot: {snap}\nwindow: {since} -> {until}")

    inv = inventory(since, until)
    inv.to_csv(os.path.join(tabdir, "dataset_inventory.csv"), index=False)
    f1 = fig_volume(inv, snap)
    f2 = fig_timeline(since, until, snap)
    f3, hosts = fig_hosts(snap)
    f4 = fig_dept(snap)

    comp = inv.groupby("layer")["count"].sum().sort_values(ascending=False)
    summary = {"window": [since, until],
               "total_docs_es": int(inv["count"].sum()),
               "datasets": int(len(inv)),
               "by_layer": comp.to_dict(),
               "hosts_reporting": int((hosts > 0).sum()),
               "figures": [f1, f2, f3, f4]}
    with open(os.path.join(snap, "characterize_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    print("\n=== composition by layer ===")
    for l, c in comp.items():
        print(f"  {l:10} {c:>12,}")
    print(f"total datasets={summary['datasets']}  hosts reporting={summary['hosts_reporting']}")
    print(f"figures: {f1}\n         {f2}\n         {f3}\n         {f4}")


if __name__ == "__main__":
    main()
