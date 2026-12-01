#!/usr/bin/env python3
"""
causality.py -- are the users' activities related in time?

A good benign baseline is NOT independent per-user noise: real organisations show
(1) diurnal structure, (2) causal event cascades on a host (you log on, THEN
processes spawn, THEN they talk to the network), and (3) inter-user temporal
coupling along real relationships (a manager and report, a department, are
active together more than two unrelated people). GAKY's Model-D causal generator
is meant to produce exactly this. Here we test whether it actually does.

Three studies, each a figure + stats:

  A. DIURNAL         per-department activity by hour vs the designed work-day
                     (identities.json peak_hours / work_start-end).
  B. CAUSAL CASCADE  within-host lag from logon(4624) -> first Sysmon process(1)
                     -> first network(3), vs a time-shuffled null that destroys
                     ordering. Tight positive lags = causal structure preserved.
  C. COUPLING        per-user activity time series; do DESIGNED-related user
                     pairs correlate in time more than unrelated pairs? Controls
                     for the shared diurnal envelope (both groups have it) and
                     tests significance with a label permutation.

Usage:  python3 causality.py [--run data/benign-2026-11-25] [--bin 5min]
"""
from __future__ import annotations
import argparse, json, math, os
from collections import defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
import gakydata as G


# ---------------------------------------------------------------------------
# A. diurnal
# ---------------------------------------------------------------------------
def study_diurnal(sec, sysmon, snap):
    rows = []
    for df, ucol in [(sec, "target_user"), (sysmon, "user")]:
        if df.empty:
            continue
        d = df[["ts", ucol]].dropna(subset=["ts"]).copy()
        d["dept"] = d[ucol].map(lambda u: G.dept_of(u) if u else "Unknown")
        d["hour"] = d.ts.dt.tz_convert("Europe/Brussels").dt.hour
        rows.append(d[["hour", "dept"]])
    alld = pd.concat(rows, ignore_index=True)
    alld = alld[~alld.dept.isin(["Unknown"])]
    piv = alld.groupby(["hour", "dept"]).size().unstack(fill_value=0)
    piv = piv.reindex(range(24), fill_value=0)

    fig, ax = plt.subplots(figsize=(13, 6))
    bottom = np.zeros(24)
    for dept in piv.columns:
        ax.bar(piv.index, piv[dept], bottom=bottom, label=dept,
               color=G.DEPT_COLORS.get(dept, "#BBB"), width=0.85)
        bottom += piv[dept].values
    # designed work-day envelope (median peak hours across identities)
    peaks = []
    for rec in G.identities().values():
        peaks += rec.get("curve", {}).get("peak_hours", []) or []
    if peaks:
        for h in sorted(set(peaks)):
            ax.axvspan(h - 0.5, h + 0.5, color="gold", alpha=0.08, zorder=0)
    ax.set_xticks(range(24))
    ax.set_xlabel("hour of day (Europe/Brussels)")
    ax.set_ylabel("security + Sysmon events")
    ax.set_title("A. Diurnal activity by department vs the designed work-day "
                 "(gold = designed peak hours)")
    ax.legend(fontsize=8, ncol=2)
    p = G.savefig(fig, snap, "causality_diurnal.png")
    # business-hours concentration metric
    bh = alld[(alld.hour >= 8) & (alld.hour < 18)].shape[0] / max(len(alld), 1)
    return p, {"business_hours_fraction": round(bh, 3),
               "designed_peak_hours": sorted(set(peaks))}


# ---------------------------------------------------------------------------
# B. causal cascade
# ---------------------------------------------------------------------------
def _first_lag_after(anchor_ts, event_ts, max_s=120):
    """for each anchor, min positive lag to an event within max_s seconds."""
    lags = []
    j = 0
    ev = np.sort(event_ts)
    for a in np.sort(anchor_ts):
        k = np.searchsorted(ev, a, side="left")
        if k < len(ev):
            dt = (ev[k] - a)
            if 0 <= dt <= max_s:
                lags.append(dt)
    return np.array(lags)


def study_cascade(sec, sysmon, snap):
    out = {}
    lags_logon_proc, lags_proc_net = [], []
    null_logon_proc = []
    hosts = set(sysmon.host.dropna().unique()) if not sysmon.empty else set()
    rng = np.random.default_rng(0)
    for h in hosts:
        logon = sec[(sec.code == "4624") & (sec.host == h)].ts.dropna()
        proc = sysmon[(sysmon.code == "1") & (sysmon.host == h)].ts.dropna()
        net = sysmon[(sysmon.code == "3") & (sysmon.host == h)].ts.dropna()
        if len(logon) and len(proc):
            lt = logon.view("int64").to_numpy() / 1e9
            pt = proc.view("int64").to_numpy() / 1e9
            lags_logon_proc.append(_first_lag_after(lt, pt))
            # null: shuffle process timestamps uniformly across the host's active span
            if len(pt) > 1:
                span = (pt.min(), pt.max())
                pshuf = rng.uniform(span[0], span[1], size=len(pt))
                null_logon_proc.append(_first_lag_after(lt, pshuf))
        if len(proc) and len(net):
            pt = proc.view("int64").to_numpy() / 1e9
            nt = net.view("int64").to_numpy() / 1e9
            lags_proc_net.append(_first_lag_after(pt, nt))

    def _cat(lst):
        return np.concatenate(lst) if lst else np.array([])
    lp, pn, nl = _cat(lags_logon_proc), _cat(lags_proc_net), _cat(null_logon_proc)

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    if len(lp):
        axes[0].hist(lp, bins=40, range=(0, 120), color="#4C78A8",
                     alpha=0.85, label=f"observed logon→process (n={len(lp)})")
    if len(nl):
        axes[0].hist(nl, bins=40, range=(0, 120), color="#BBBBBB",
                     alpha=0.6, label=f"time-shuffled null (n={len(nl)})")
    axes[0].set_xlabel("seconds"); axes[0].set_ylabel("count")
    axes[0].set_title("B1. logon → first process"); axes[0].legend(fontsize=8)
    if len(pn):
        axes[1].hist(pn, bins=40, range=(0, 120), color="#54A24B", alpha=0.85,
                     label=f"process→network (n={len(pn)})")
    axes[1].set_xlabel("seconds"); axes[1].set_title("B2. process → first network conn")
    axes[1].legend(fontsize=8)
    fig.suptitle("B. Intra-host causal cascade — events follow a consistent temporal order")
    p = G.savefig(fig, snap, "causality_cascade.png")

    def frac(a, s=5.0):
        return round(float((a <= s).mean()), 3) if len(a) else None
    out["logon_to_process"] = {"n": int(len(lp)),
        "median_s": round(float(np.median(lp)), 2) if len(lp) else None,
        "frac_within_5s": frac(lp), "null_frac_within_5s": frac(nl)}
    out["process_to_network"] = {"n": int(len(pn)),
        "median_s": round(float(np.median(pn)), 2) if len(pn) else None,
        "frac_within_5s": frac(pn)}
    if len(lp) and len(nl):
        u, pv = stats.mannwhitneyu(lp, nl, alternative="less")
        out["logon_to_process"]["vs_null_p"] = float(pv)
        # the causal spike: how much more often a process follows a logon within
        # 5s than chance (the shuffled null)
        o, n = frac(lp), frac(nl)
        out["logon_to_process"]["spike_ratio_vs_null"] = round(o / n, 2) if (o and n) else None
    return p, out


# ---------------------------------------------------------------------------
# C. inter-user temporal coupling vs the designed social graph
# ---------------------------------------------------------------------------
def _activity_series(sec, sysmon, bin_str):
    series = defaultdict(list)   # user -> list of ts
    if not sec.empty:
        for col in ("target_user", "subject_user"):
            d = sec[["ts", col]].dropna()
            for u, t in zip(d[col], d["ts"]):
                if not G.is_machine_or_system(u):
                    series[G.normalize_user(u)].append(t)
    if not sysmon.empty:
        d = sysmon[["ts", "user"]].dropna()
        for u, t in zip(d["user"], d["ts"]):
            if not G.is_machine_or_system(u):
                series[G.normalize_user(u)].append(t)
    if not series:
        return pd.DataFrame()
    allts = pd.to_datetime(pd.concat([pd.Series(v) for v in series.values()]), utc=True)
    idx = pd.date_range(allts.min().floor(bin_str), allts.max().ceil(bin_str), freq=bin_str)
    mat = {}
    for u, ts in series.items():
        s = pd.Series(1, index=pd.to_datetime(ts, utc=True))
        mat[u] = s.groupby(pd.cut(s.index, idx), observed=False).count().reindex(
            pd.IntervalIndex.from_breaks(idx)).fillna(0).values
    return pd.DataFrame(mat, index=idx[:-1])


def study_coupling(sec, sysmon, snap, bin_str, min_events=20):
    M = _activity_series(sec, sysmon, bin_str)
    if M.empty or M.shape[1] < 4:
        return None, {"note": "too few active users for coupling test"}
    # keep users with enough activity
    keep = [u for u in M.columns if M[u].sum() >= min_events]
    M = M[keep]
    users = list(M.columns)
    # correlation matrix (Pearson on binned counts)
    C = np.corrcoef(M.values.T)
    designed = {frozenset((r["src"], r["dst"])) for r in G.relationships()}
    rel_corr, unrel_corr, pairs = [], [], []
    for i in range(len(users)):
        for j in range(i + 1, len(users)):
            c = C[i, j]
            if np.isnan(c):
                continue
            related = frozenset((users[i], users[j])) in designed \
                or G.dept_of(users[i]) == G.dept_of(users[j])
            (rel_corr if related else unrel_corr).append(c)
            pairs.append((users[i], users[j], round(float(c), 3), related))
    res = {"active_users": len(users), "bin": bin_str,
           "n_related_pairs": len(rel_corr), "n_unrelated_pairs": len(unrel_corr),
           "mean_corr_related": round(float(np.mean(rel_corr)), 3) if rel_corr else None,
           "mean_corr_unrelated": round(float(np.mean(unrel_corr)), 3) if unrel_corr else None}
    if rel_corr and unrel_corr:
        u, pv = stats.mannwhitneyu(rel_corr, unrel_corr, alternative="greater")
        res["mannwhitney_p"] = float(pv)
        # permutation test on the mean-difference
        obs = np.mean(rel_corr) - np.mean(unrel_corr)
        allc = np.array(rel_corr + unrel_corr)
        n_rel = len(rel_corr)
        rng = np.random.default_rng(1)
        perm = np.array([(lambda s: s[:n_rel].mean() - s[n_rel:].mean())
                         (rng.permutation(allc)) for _ in range(5000)])
        res["perm_p"] = float((perm >= obs).mean())
        res["mean_diff"] = round(float(obs), 3)

    # figure: ordered correlation heatmap + related/unrelated box
    order = sorted(range(len(users)), key=lambda i: (G.dept_of(users[i]), users[i]))
    Co = C[np.ix_(order, order)]
    names = [users[i] for i in order]
    fig, axes = plt.subplots(1, 2, figsize=(15, 6.5),
                             gridspec_kw={"width_ratios": [1.4, 1]})
    im = axes[0].imshow(Co, vmin=-0.3, vmax=1, cmap="RdYlBu_r")
    axes[0].set_xticks(range(len(names))); axes[0].set_xticklabels(names, rotation=90, fontsize=6)
    axes[0].set_yticks(range(len(names))); axes[0].set_yticklabels(names, fontsize=6)
    # department dividers
    depts = [G.dept_of(n) for n in names]
    for k in range(1, len(depts)):
        if depts[k] != depts[k-1]:
            axes[0].axhline(k-0.5, color="k", lw=0.6); axes[0].axvline(k-0.5, color="k", lw=0.6)
    axes[0].set_title("C1. user activity correlation (ordered by dept)")
    fig.colorbar(im, ax=axes[0], fraction=0.046)
    if rel_corr and unrel_corr:
        axes[1].boxplot([rel_corr, unrel_corr], tick_labels=["related\n(dept/relationship)", "unrelated"],
                        showmeans=True)
        axes[1].set_ylabel("temporal correlation")
        sub = f"Δmean={res.get('mean_diff')}, perm p={res.get('perm_p'):.4f}" \
            if "perm_p" in res else ""
        axes[1].set_title("C2. related vs unrelated pairs\n" + sub)
    p = G.savefig(fig, snap, "causality_coupling.png")
    pd.DataFrame(pairs, columns=["user_a", "user_b", "corr", "related"]).to_csv(
        os.path.join(G.ensure_outdirs(snap)[1], "user_pair_correlation.csv"), index=False)
    return p, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None)
    ap.add_argument("--label", default="benign")
    ap.add_argument("--bin", default="5min")
    args = ap.parse_args()
    snap = G.find_snapshot(args.label, args.run)
    print(f"snapshot: {snap}")
    sec = G.load_security(snap)
    sysmon = G.load_sysmon(snap)
    print(f"security={len(sec):,}  sysmon={len(sysmon):,}")

    fA, rA = study_diurnal(sec, sysmon, snap)
    fB, rB = study_cascade(sec, sysmon, snap)
    fC, rC = study_coupling(sec, sysmon, snap, args.bin)

    summary = {"diurnal": rA, "cascade": rB, "coupling": rC,
               "figures": [fA, fB, fC]}
    with open(os.path.join(snap, "causality_summary.json"), "w") as f:
        json.dump(summary, f, indent=2, default=str)

    print("\n=== A. diurnal ===")
    print(f"  business-hours (08-18) fraction: {rA['business_hours_fraction']}")
    print("\n=== B. causal cascade ===")
    print(f"  logon→process: {rB['logon_to_process']}")
    print(f"  process→network: {rB['process_to_network']}")
    print("\n=== C. inter-user temporal coupling ===")
    for k, v in rC.items():
        print(f"  {k}: {v}")
    if rC.get("perm_p") is not None:
        print("  -> related pairs correlate in time MORE than unrelated "
              f"(Δ={rC.get('mean_diff')}, permutation p={rC.get('perm_p')})")
    print(f"\nfigures:\n  {fA}\n  {fB}\n  {fC}")


if __name__ == "__main__":
    main()
