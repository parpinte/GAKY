#!/usr/bin/env python3
"""
make_drawio.py -- render the GAKY communication graph as a native draw.io file,
styled like the notebook's designed-social-graph figure (cell 17): circular
department-coloured nodes laid out in radial department clusters, with all email
communication (internal + external-world) drawn as directed edges on top.

Node positions come from the SAME grouped-radial layout as the figure (departments
on a ring, members spread around each centroid), so the .drawio looks like the
figure but is fully editable in diagrams.net. External organisations sit in an
outer ring as diamonds.

Usage:  python3 make_drawio.py --run ../data/benign-2026-11-25 [--out file.drawio]
"""
from __future__ import annotations
import argparse, html, math, os
from collections import defaultdict
import networkx as nx
import gakydata as G

DEPT_FILL = dict(G.DEPT_COLORS); DEPT_FILL["External"] = "#D9D9D9"
REL_NONE = {}


def _font(fill):
    h = fill.lstrip("#"); r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return "#111111" if 0.299*r + 0.587*g + 0.114*b > 150 else "#FFFFFF"


def designed_layout():
    """Positions for all internal identities via the figure's grouped-radial
    layout (departments on a ring, members via a local spring layout)."""
    ids = G.identities()
    D = nx.Graph()
    for sam, rec in ids.items():
        D.add_node(sam, dept=G.dept_of(sam), seniority=rec.get("seniority", 1))
    for r in G.relationships():
        for x in (r["src"], r["dst"]):
            if x not in D:
                D.add_node(x, dept=G.dept_of(x), seniority=1)
        if not D.has_edge(r["src"], r["dst"]):
            D.add_edge(r["src"], r["dst"], weight=r["weight"])
    depts = sorted({D.nodes[n]["dept"] for n in D.nodes})
    pos, ring, GOLD = {}, 20.0, 2.399963229728653   # golden angle (phyllotaxis)
    for di, dept in enumerate(depts):
        ang = 2*math.pi*di/len(depts); cx, cy = ring*math.cos(ang), ring*math.sin(ang)
        members = sorted(n for n in D.nodes if D.nodes[n]["dept"] == dept)
        # phyllotaxis: even, non-overlapping spread around the department centroid
        for i, n in enumerate(members):
            r = 1.25*math.sqrt(i + 0.5); th = i*GOLD
            pos[n] = (cx + r*math.cos(th), cy + r*math.sin(th))
    return D, pos


def build(snap):
    me = G.load_mail_edges(snap)
    if me.empty:
        raise SystemExit("no mail_edges.csv (run collect_mail.py first)")
    internal = lambda e: str(e).endswith("@gaky.eu")
    nid = lambda e: (str(e).split("@")[0] if internal(e) else "ext:" + str(e).split("@")[-1])
    edges = defaultdict(int)
    for _, r in me.iterrows():
        edges[(nid(r["from"]), nid(r["to"]))] += int(r["count"])
    return edges


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None); ap.add_argument("--label", default="benign")
    ap.add_argument("--out", default=None)
    ap.add_argument("--external", choices=["group", "separate"], default="group",
                    help="group = one 'External world' node listing domains (default); "
                         "separate = one node per external org")
    args = ap.parse_args()
    snap = G.find_snapshot(args.label, args.run)
    D, pos = designed_layout()
    edges = build(snap)
    ids = G.identities()

    # nodes = all internal identities + any internal mail endpoint not in the roster + external orgs
    nodes = {}
    for sam in D.nodes:
        nodes[sam] = {"label": sam, "dept": G.dept_of(sam),
                      "sen": ids.get(sam, {}).get("seniority", 1), "ext": False}
    centroids = defaultdict(list)
    for sam, (x, y) in pos.items():
        centroids[G.dept_of(sam)].append((x, y))
    cen = {d: (sum(p[0] for p in v)/len(v), sum(p[1] for p in v)/len(v)) for d, v in centroids.items()}
    # weighted degree for sizing external + placing extras
    deg = defaultdict(int)
    for (a, b), c in edges.items():
        deg[a] += c; deg[b] += c
    externals = sorted({n for e in edges for n in e if n.startswith("ext:")})
    for a, b in edges:                                   # internal endpoints missing from roster
        for n in (a, b):
            if not n.startswith("ext:") and n not in nodes:
                d = G.dept_of(n); c = cen.get(d, (0, 0))
                pos[n] = (c[0] + 0.6, c[1] + 0.6)
                nodes[n] = {"label": n, "dept": d, "sen": 1, "ext": False}
    maxr = max((math.hypot(x, y) for x, y in pos.values()), default=12)
    if args.external == "group" and externals:
        # collapse every external org into ONE "External world" node; redirect edges
        EXT = "EXTWORLD"
        vol = defaultdict(int)
        for (a, b), c in edges.items():
            if a.startswith("ext:"): vol[a] += c
            if b.startswith("ext:"): vol[b] += c
        top = [e[4:] for e, _ in sorted(vol.items(), key=lambda x: -x[1])]
        shown = top[:6]
        label = "<b>External world</b><br>" + "<br>".join(shown)
        if len(top) > len(shown):
            label += f"<br>+{len(top)-len(shown)} more"
        new = defaultdict(int)
        for (a, b), c in edges.items():
            a2 = EXT if a.startswith("ext:") else a
            b2 = EXT if b.startswith("ext:") else b
            if a2 != b2:
                new[(a2, b2)] += c
        edges = new
        pos[EXT] = (maxr + 9, 0)
        nodes[EXT] = {"label": label, "dept": "External", "sen": 1, "ext": True,
                      "group": True, "ndom": len(top)}
    else:
        er = maxr + 4
        for i, ext in enumerate(externals):
            ang = 2*math.pi*i/max(len(externals), 1) + 0.2
            pos[ext] = (er*math.cos(ang), er*math.sin(ang))
            nodes[ext] = {"label": ext[4:], "dept": "External", "sen": 1, "ext": True}

    # scale layout -> drawio canvas (leave a left column for the legend)
    xs = [p[0] for p in pos.values()]; ys = [p[1] for p in pos.values()]
    minx, miny = min(xs), min(ys); SX = 60
    X = lambda x: 230 + (x-minx)*SX; Y = lambda y: 70 + (y-miny)*SX

    esc = lambda s: html.escape(str(s), quote=True)
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    # edges first (drawn under nodes)
    mx = max(edges.values()) if edges else 1
    for i, ((a, b), c) in enumerate(sorted(edges.items(), key=lambda x: x[1])):
        if a not in nodes or b not in nodes:
            continue
        w = 0.6 + 3.0*c/mx; op = 30 + int(45*c/mx)
        style = (f"endArrow=open;endSize=6;html=1;rounded=0;edgeStyle=none;curved=1;"
                 f"strokeColor=#9A9A9A;strokeWidth={w:.1f};opacity={op};")
        cells.append(f'<mxCell id="e{i}" style="{style}" edge="1" parent="1" '
                     f'source="{esc("n_"+a)}" target="{esc("n_"+b)}">'
                     f'<mxGeometry relative="1" as="geometry"/></mxCell>')
    # nodes
    for nid_, n in nodes.items():
        fill = DEPT_FILL.get(n["dept"], "#CCCCCC")
        x, y = pos[nid_]
        if n.get("group"):                     # the single aggregated External-world node
            w, h = 220, 40 + 18*(2 + n.get("ndom", 6) if n.get("ndom", 6) <= 6 else 8)
            style = ("shape=cloud;whiteSpace=wrap;html=1;fillColor=#ECECEC;strokeColor=#888888;"
                     "fontColor=#222222;fontSize=10;verticalAlign=middle;")
            cells.append(f'<mxCell id="{esc("n_"+nid_)}" value="{esc(n["label"])}" style="{style}" '
                         f'vertex="1" parent="1"><mxGeometry x="{X(x)-w/2:.0f}" y="{Y(y)-h/2:.0f}" '
                         f'width="{w}" height="{h}" as="geometry"/></mxCell>')
            continue
        if n["ext"]:
            d = 46
            style = (f"rhombus;whiteSpace=wrap;html=1;fillColor={fill};strokeColor=#666666;"
                     f"fontColor=#111111;fontSize=8;verticalLabelPosition=bottom;verticalAlign=top;")
        else:
            d = 34 + 9*int(n["sen"])          # size by seniority, like the figure
            style = (f"ellipse;whiteSpace=wrap;html=1;fillColor={fill};strokeColor=#FFFFFF;"
                     f"strokeWidth=1.5;fontColor={_font(fill)};fontSize=9;")
        cells.append(f'<mxCell id="{esc("n_"+nid_)}" value="{esc(n["label"])}" style="{style}" '
                     f'vertex="1" parent="1"><mxGeometry x="{X(x)-d/2:.0f}" y="{Y(y)-d/2:.0f}" '
                     f'width="{d}" height="{d}" as="geometry"/></mxCell>')
    # legend (top-left)
    ly = 70
    cells.append(f'<mxCell id="lt" value="Departments" style="text;html=1;fontSize=12;fontStyle=1;" '
                 f'vertex="1" parent="1"><mxGeometry x="20" y="40" width="160" height="20" as="geometry"/></mxCell>')
    present = sorted({n["dept"] for n in nodes.values()})
    for d in present:
        cells.append(f'<mxCell id="lg_{esc(d)}" value="" style="ellipse;fillColor={DEPT_FILL.get(d,"#ccc")};strokeColor=#fff;" '
                     f'vertex="1" parent="1"><mxGeometry x="20" y="{ly}" width="16" height="16" as="geometry"/></mxCell>')
        cells.append(f'<mxCell id="ll_{esc(d)}" value="{esc(d)}" style="text;html=1;fontSize=10;align=left;" '
                     f'vertex="1" parent="1"><mxGeometry x="44" y="{ly-2}" width="150" height="18" as="geometry"/></mxCell>')
        ly += 24

    body = "\n        ".join(cells)
    xml = (f'<mxfile host="app.diagrams.net" type="device">\n'
           f'  <diagram name="GAKY communication graph" id="gaky-comms">\n'
           f'    <mxGraphModel dx="1400" dy="900" grid="0" guides="1" tooltips="1" connect="1" '
           f'arrows="1" fold="1" page="1" pageScale="1" pageWidth="2000" pageHeight="1500" '
           f'math="0" shadow="0">\n      <root>\n        {body}\n      </root>\n'
           f'    </mxGraphModel>\n  </diagram>\n</mxfile>\n')
    out = args.out or os.path.join(snap, "social_communication.drawio")
    with open(out, "w") as f:
        f.write(xml)
    ni = sum(1 for n in nodes.values() if not n["ext"])
    ne = sum(1 for n in nodes.values() if n["ext"])
    print(f"wrote {out}\n  {ni} internal nodes, {ne} external orgs, {len(edges)} email edges, "
          f"{sum(edges.values())} messages (styled like the designed-graph figure)")


if __name__ == "__main__":
    main()
