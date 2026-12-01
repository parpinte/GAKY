#!/usr/bin/env python3
"""
social_graph.py -- the GAKY social graph, designed vs. observed.

Two graphs, and the relationship between them:

  DESIGNED  (relationship-gen/out/relationships.sql + identities.json)
    The organisational social graph the benign traffic was *generated* from:
    65 identities across 3 domains, typed weighted edges
    (reports_to / manages / same_dept / shared_group / cross_site).
    => the ground-truth "who relates to whom".

  OBSERVED  (this snapshot's Windows Security channel)
    A co-activity graph reconstructed purely from telemetry: two users linked
    when they touch the same hosts/shares (TF-IDF weighted so a DC everyone hits
    counts for little, a dept share counts for a lot).

We then measure:
  * does unsupervised community detection on the DESIGNED graph recover the real
    departments?  (modularity, ARI, NMI)
  * does the OBSERVED co-activity realise the DESIGNED relationships?
    (how many observed co-activity pairs are designed-related -> precision)

Outputs into the snapshot dir: figures/social_designed.png,
figures/social_observed.png, social_graph.graphml, tables/*.csv, summary JSON.

Usage:  python3 social_graph.py [--run data/benign-2026-11-25] [--label benign]
"""
from __future__ import annotations
import argparse, json, math, os
from collections import defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mp
import networkx as nx
import pandas as pd
import gakydata as G

REL_STYLE = {
    "reports_to": ("#111111", 2.2), "manages": ("#111111", 2.2),
    "same_dept": ("#4C78A8", 0.8), "shared_group": ("#9ecae1", 0.6),
    "cross_site": ("#E45756", 1.0),
}


# ---------------------------------------------------------------------------
# DESIGNED graph
# ---------------------------------------------------------------------------
def designed_graph():
    rels = G.relationships()
    ids = G.identities()
    D = nx.Graph()
    for sam, rec in ids.items():
        D.add_node(sam, dept=G.dept_of(sam), seniority=rec.get("seniority", 1),
                   title=rec.get("title", ""), domain=rec.get("domain", ""))
    # hierarchy as a directed overlay (for drawing arrows)
    H = nx.DiGraph()
    for r in rels:
        s, d, t, w = r["src"], r["dst"], r["rel_type"], r["weight"]
        if s not in D:
            D.add_node(s, dept=G.dept_of(s), seniority=1)
        if d not in D:
            D.add_node(d, dept=G.dept_of(d), seniority=1)
        if D.has_edge(s, d):
            if w > D[s][d]["weight"]:
                D[s][d].update(weight=w, rel_type=t)
        else:
            D.add_edge(s, d, weight=w, rel_type=t)
        if t in ("reports_to", "manages"):
            H.add_edge(s, d) if t == "reports_to" else H.add_edge(d, s)
    return D, H


def community_metrics(Graph, weight="weight"):
    from networkx.algorithms.community import greedy_modularity_communities
    from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score
    nodes = [n for n in Graph.nodes if Graph.degree(n) > 0]
    H = Graph.subgraph(nodes)
    if H.number_of_edges() == 0:
        return None
    comms = list(greedy_modularity_communities(H, weight=weight))
    comm_of = {n: ci for ci, c in enumerate(comms) for n in c}
    mod = nx.algorithms.community.modularity(H, comms, weight=weight)
    ns = list(H.nodes)
    dept = [G.dept_of(n) for n in ns]
    com = [comm_of[n] for n in ns]
    return {"n_communities": len(comms), "modularity": round(mod, 3),
            "ari_vs_dept": round(adjusted_rand_score(dept, com), 3),
            "nmi_vs_dept": round(normalized_mutual_info_score(dept, com), 3)}


def grouped_layout(D, ring=10.0):
    """Two-level layout: departments on a big ring, members spread around each
    department's centroid (via a local spring layout of the dept subgraph).
    Keeps clusters visually separated and labels readable."""
    depts = sorted({D.nodes[n]["dept"] for n in D.nodes})
    pos = {}
    k = len(depts)
    for di, dept in enumerate(depts):
        ang = 2 * math.pi * di / k
        cx, cy = ring * math.cos(ang), ring * math.sin(ang)
        members = [n for n in D.nodes if D.nodes[n]["dept"] == dept]
        sub = D.subgraph(members)
        r = 1.2 + 0.42 * len(members)          # local radius grows with headcount
        if sub.number_of_edges() > 0:
            local = nx.spring_layout(sub, seed=3, k=1.1, iterations=200)
        else:
            local = {n: (math.cos(2 * math.pi * i / max(len(members), 1)),
                         math.sin(2 * math.pi * i / max(len(members), 1)))
                     for i, n in enumerate(members)}
        for n, (x, y) in local.items():
            pos[n] = (cx + r * x, cy + r * y)
    return pos


def draw_designed(D, H, snap, cinfo):
    fig, ax = plt.subplots(figsize=(16, 13))
    pos = grouped_layout(D)
    # edges by type
    for t, (color, w) in REL_STYLE.items():
        es = [(a, b) for a, b, dd in D.edges(data=True) if dd.get("rel_type") == t]
        if es:
            nx.draw_networkx_edges(D, pos, edgelist=es, edge_color=color,
                                   width=w, alpha=0.35, ax=ax)
    # hierarchy arrows (manager -> report)
    nx.draw_networkx_edges(H, pos, edge_color="#111111", width=1.4, alpha=0.6,
                           arrows=True, arrowsize=9, ax=ax, node_size=400)
    depts = sorted({D.nodes[n]["dept"] for n in D.nodes})
    colors = [G.DEPT_COLORS.get(D.nodes[n]["dept"], "#BBB") for n in D.nodes]
    sizes = [120 + 90 * (D.nodes[n].get("seniority", 1)) for n in D.nodes]
    nx.draw_networkx_nodes(D, pos, node_color=colors, node_size=sizes,
                           edgecolors="white", linewidths=0.6, ax=ax)
    nx.draw_networkx_labels(D, pos, font_size=7,
                            labels={n: n for n in D.nodes}, ax=ax)
    handles = [mp.Patch(color=G.DEPT_COLORS.get(d, "#BBB"), label=d) for d in depts]
    handles += [plt.Line2D([0], [0], color=REL_STYLE[t][0], lw=2, label=t)
                for t in ("reports_to", "same_dept", "cross_site")]
    ax.legend(handles=handles, loc="upper left", fontsize=8, ncol=2, frameon=True)
    sub = (f"modularity={cinfo['modularity']} · ARI(community,dept)={cinfo['ari_vs_dept']} · "
           f"NMI={cinfo['nmi_vs_dept']}" if cinfo else "")
    ax.set_title("GAKY designed social graph — 65 identities, 3 domains "
                 "(node colour=department, size=seniority)\n" + sub)
    ax.axis("off")
    return G.savefig(fig, snap, "social_designed.png")


# ---------------------------------------------------------------------------
# OBSERVED co-activity graph (telemetry)
# ---------------------------------------------------------------------------
def observed_graph(df):
    user_res = defaultdict(lambda: defaultdict(int))
    lg = df[(df.code == "4624") & df.target_user.notna()]
    for _, r in lg.iterrows():
        u = r.target_user
        if G.is_machine_or_system(u):
            continue
        # workstation/source machine is the dept-bearing resource, not the DC
        ws = r.workstation or r.host
        if ws:
            user_res[G.normalize_user(u)][f"ws:{str(ws).lower()}"] += 1
    sh = df[df.code.isin(["5140", "5145"]) & df.subject_user.notna()]
    for _, r in sh.iterrows():
        u = r.subject_user
        if G.is_machine_or_system(u) or not r.share or str(r.share).upper().endswith("IPC$"):
            continue
        user_res[G.normalize_user(u)][f"share:{r.share}"] += 1

    res_users = defaultdict(set)
    for u, rs in user_res.items():
        for res in rs:
            res_users[res].add(u)
    n = len(user_res) or 1
    idf = {res: math.log(1 + n / len(us)) for res, us in res_users.items()}
    U = nx.Graph()
    for u in user_res:
        U.add_node(u, dept=G.dept_of(u))
    pw = defaultdict(float)
    for res, us in res_users.items():
        us = sorted(us)
        for i in range(len(us)):
            for j in range(i + 1, len(us)):
                pw[(us[i], us[j])] += idf[res]
    for (a, b), w in pw.items():
        U.add_edge(a, b, weight=round(w, 3))
    return U, user_res


def draw_observed(U, snap, overlap):
    fig, ax = plt.subplots(figsize=(11, 9))
    nodes = [n for n in U.nodes if U.degree(n) > 0]
    H = U.subgraph(nodes)
    if H.number_of_edges() == 0:
        plt.close(fig); return None
    pos = nx.spring_layout(H, seed=11, weight="weight", iterations=150, k=0.7)
    ews = [H[a][b]["weight"] for a, b in H.edges]
    mx = max(ews) or 1
    nx.draw_networkx_edges(H, pos, alpha=0.3, ax=ax,
                           width=[0.3 + 3 * w / mx for w in ews])
    colors = [G.DEPT_COLORS.get(G.dept_of(n), "#BBB") for n in H.nodes]
    nx.draw_networkx_nodes(H, pos, node_color=colors, node_size=650,
                           edgecolors="white", linewidths=1, ax=ax)
    nx.draw_networkx_labels(H, pos, font_size=8, ax=ax)
    depts = sorted({G.dept_of(n) for n in H.nodes})
    ax.legend(handles=[mp.Patch(color=G.DEPT_COLORS.get(d, "#BBB"), label=d) for d in depts],
              loc="upper left", fontsize=8, ncol=2, frameon=True)
    ax.set_title("GAKY observed co-activity graph (telemetry: shared workstation/share, "
                 f"TF-IDF)\n{overlap.get('note','')}")
    ax.axis("off")
    return G.savefig(fig, snap, "social_observed.png")


def realization(U, D):
    """Of observed co-activity pairs, how many are designed-related."""
    designed = {frozenset((a, b)) for a, b in D.edges}
    obs = [(a, b, d["weight"]) for a, b, d in U.edges(data=True)]
    if not obs:
        return {"note": "no observed co-activity edges", "observed_pairs": 0}
    hit = sum(1 for a, b, _ in obs if frozenset((a, b)) in designed)
    # same-department fraction (another realism signal)
    same_dept = sum(1 for a, b, _ in obs if G.dept_of(a) == G.dept_of(b))
    prec = hit / len(obs)
    return {"observed_pairs": len(obs), "designed_hit": hit,
            "precision_vs_designed": round(prec, 3),
            "same_dept_fraction": round(same_dept / len(obs), 3),
            "note": f"{hit}/{len(obs)} observed co-activity pairs are designed-related "
                    f"({prec:.0%}); {same_dept/len(obs):.0%} same-department"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None)
    ap.add_argument("--label", default="benign")
    args = ap.parse_args()
    snap = G.find_snapshot(args.label, args.run)
    _, tabdir = G.ensure_outdirs(snap)
    print(f"snapshot: {snap}")

    D, Hdir = designed_graph()
    cinfo = community_metrics(D)
    f1 = draw_designed(D, Hdir, snap, cinfo)
    nx.write_graphml(D, os.path.join(snap, "social_graph.graphml"))

    df = G.load_security(snap)
    U, user_res = observed_graph(df)
    overlap = realization(U, D)
    f2 = draw_observed(U, snap, overlap)

    # tables
    pd.DataFrame([(a, b, d["rel_type"], d["weight"]) for a, b, d in D.edges(data=True)],
                 columns=["src", "dst", "rel_type", "weight"]).to_csv(
        os.path.join(tabdir, "designed_edges.csv"), index=False)
    cen = nx.degree_centrality(D)
    pd.DataFrame(sorted(((u, round(c, 3), G.dept_of(u), D.nodes[u].get("title", ""))
                 for u, c in cen.items()), key=lambda x: -x[1]),
                 columns=["user", "degree_centrality", "dept", "title"]).to_csv(
        os.path.join(tabdir, "designed_centrality.csv"), index=False)

    summary = {
        "designed": {"nodes": D.number_of_nodes(), "edges": D.number_of_edges(),
                     "rel_types": pd.Series([d["rel_type"] for _, _, d in D.edges(data=True)]
                                            ).value_counts().to_dict(),
                     "community": cinfo},
        "observed": {"active_users": len(user_res), "coactivity_edges": U.number_of_edges()},
        "realization": overlap,
        "figures": [f1, f2],
    }
    with open(os.path.join(snap, "social_graph_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)

    print("\n=== DESIGNED social graph ===")
    print(f"nodes={D.number_of_nodes()} edges={D.number_of_edges()} "
          f"types={summary['designed']['rel_types']}")
    if cinfo:
        print(f"community detection: modularity={cinfo['modularity']} "
              f"ARI(community,dept)={cinfo['ari_vs_dept']} NMI={cinfo['nmi_vs_dept']}")
        print("  -> high ARI = the org's departments are recoverable from the social graph alone")
    print("\n=== OBSERVED co-activity (telemetry) ===")
    print(f"active users={len(user_res)} edges={U.number_of_edges()}")
    print(f"  realization: {overlap['note']}")
    print(f"\nfigures: {f1}\n         {f2}")


if __name__ == "__main__":
    main()
