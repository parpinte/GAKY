#!/usr/bin/env python3
"""
pubstyle.py -- publication (LaTeX-like) styling for the GAKY article figures.

No system LaTeX required: uses matplotlib's STIX math font set + a Times-like
serif family, so titles/labels/legends render in a Computer-Modern/Times look
and export as crisp vector PDF. Use mathtext ($...$) in titles/labels for Greek,
subscripts, arrows, etc. and it matches the body text.
"""
import os
import matplotlib as mpl


def apply():
    mpl.rcParams.update({
        # LaTeX-like serif + STIX math (bundled with matplotlib, no install)
        "font.family": "serif",
        "font.serif": ["STIX Two Text", "STIXGeneral", "Times New Roman", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "axes.unicode_minus": False,
        # sizes tuned for a two-column article figure
        "font.size": 12,
        "axes.titlesize": 14,
        "axes.titleweight": "normal",
        "axes.labelsize": 12.5,
        "xtick.labelsize": 10.5,
        "ytick.labelsize": 10.5,
        "legend.fontsize": 10,
        "legend.title_fontsize": 10.5,
        # clean frame
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 0.9,
        "axes.titlepad": 10,
        "axes.labelpad": 5,
        # subtle grid behind data
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": "0.90",
        "grid.linewidth": 0.8,
        "axes.axisbelow": True,
        # legend box
        "legend.frameon": True,
        "legend.framealpha": 0.92,
        "legend.edgecolor": "0.80",
        "legend.borderpad": 0.5,
        # white background + crisp export
        "figure.facecolor": "white",
        "savefig.facecolor": "white",
        "savefig.dpi": 200,
        "figure.dpi": 110,
        "pdf.fonttype": 42,        # embed TrueType so the PDF is portable
        "ps.fonttype": 42,
    })


def savefig(fig, figdir, name, formats=("pdf", "png")):
    """Save <name> (no extension needed) as vector PDF (into figdir/article/) +
    PNG preview (into figdir/). Returns the PNG path for inline display."""
    base = os.path.splitext(name)[0]
    artdir = os.path.join(figdir, "article")
    os.makedirs(artdir, exist_ok=True)
    png = os.path.join(figdir, base + ".png")
    for ext in formats:
        out = os.path.join(artdir, base + "." + ext) if ext == "pdf" else png
        fig.savefig(out, bbox_inches="tight")
    return png
