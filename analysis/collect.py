#!/usr/bin/env python3
"""
collect.py -- export a time-bounded snapshot of the GAKY telemetry from ELK to
local gzipped NDJSON, one file per dataset, plus a manifest.

WHY: today's run is the BENIGN baseline; tomorrow's is the ATTACK run. Each is
exported to its own immutable, versioned directory so the two can be diffed and
carried to the LTN/analysis box offline -- independent of the range's wipe cycle
(the live indices get purged between experiments).

Export is done with a Point-In-Time + search_after cursor (stable pagination
over a moving index) sorted by @timestamp, so a file is a faithful, ordered
slice of the window even while new data streams in.

Examples
--------
  # default: the "core" group (security + network) for all of today (UTC), to
  #          data/benign-<date>/
  python3 collect.py

  # a specific window + label (tomorrow's attack run)
  python3 collect.py --label attack --since 2026-11-26T00:00:00Z --until now

  # just the security sources, capped to a 2h sample
  python3 collect.py --group security --since now-2h --max-per-dataset 200000

  # include the metrics firehose too (big!)
  python3 collect.py --group all
"""
from __future__ import annotations
import argparse, json, os, sys, time
from datetime import datetime, timezone
import esutil as E

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_ROOT = os.path.join(PROJECT_ROOT, "data")


def human(n: int) -> str:
    for unit in ("", "K", "M", "G"):
        if abs(n) < 1000:
            return f"{n:.0f}{unit}" if unit == "" else f"{n:.1f}{unit}"
        n /= 1000.0
    return f"{n:.1f}T"


def export_dataset(ds: str, since: str, until: str, outdir: str,
                   cap: int | None, page: int) -> dict:
    """PIT + search_after export of one dataset. Returns a per-dataset manifest."""
    index = E.dataset_index(ds)
    query = {"bool": {"filter": [
        {"term": {"data_stream.dataset": ds}},
        E.range_filter(since, until),
    ]}}

    # pre-count so we can show progress / skip empties
    try:
        total = E.count(index, query)
    except E.ESError as e:
        print(f"  ! {ds:34} skipped ({e})")
        return {"dataset": ds, "exported": 0, "error": str(e)}
    if total == 0:
        print(f"    {ds:34} 0 docs -- skipped")
        return {"dataset": ds, "available": 0, "exported": 0}

    target = min(total, cap) if cap else total
    # open a PIT over the dataset's indices
    pit_id = E._req(f"/{index}/_pit?keep_alive=3m", method="POST").get("id")
    out = E.NdjsonGz(os.path.join(outdir, f"{ds}.ndjson.gz"))
    search_after = None
    t0 = time.time()
    incomplete = None
    try:
        while out.n < target:
            size = min(page, target - out.n)
            body = {
                "size": size,
                "query": query,
                "sort": [{"@timestamp": "asc"}, {"_shard_doc": "asc"}],
                "pit": {"id": pit_id, "keep_alive": "5m"},
                "track_total_hits": False,
            }
            if search_after:
                body["search_after"] = search_after
            # resilient page fetch: retry a transient blip a few times before giving up
            res, last_err = None, None
            for attempt in range(4):
                try:
                    res = E._req("/_search", body, timeout=180)
                    break
                except E.ESError as e:
                    last_err = e
                    time.sleep(2 * (attempt + 1))
            if res is None:
                incomplete = f"stopped at {out.n}/{target}: {last_err}"
                print(f"\r    {ds:34} ! {incomplete}")
                break
            hits = res["hits"]["hits"]
            if not hits:
                break
            for h in hits:
                src = h.get("_source", {})
                src["_id"] = h["_id"]          # keep provenance so docs stay joinable
                src["_index"] = h["_index"]
                out.write(src)
                if out.n >= target:
                    break
            search_after = hits[-1]["sort"]
            pit_id = res.get("pit_id", pit_id)
            if out.n % (page * 10) == 0 or out.n >= target:
                pct = 100 * out.n / target
                print(f"\r    {ds:34} {human(out.n)}/{human(target)} ({pct:4.0f}%)",
                      end="", flush=True)
    except Exception as e:
        incomplete = f"stopped at {out.n}/{target}: {e}"
        print(f"\r    {ds:34} ! {incomplete}")
    finally:
        out.close()
        try:
            E._req("/_pit", {"id": pit_id}, method="DELETE")
        except Exception:
            pass
    dt = time.time() - t0
    size_mb = os.path.getsize(out.path) / 1e6
    if not incomplete:
        print(f"\r    {ds:34} {human(out.n):>8} docs  {size_mb:7.1f} MB  {dt:5.1f}s"
              + (" (capped)" if cap and total > cap else "") + " " * 8)
    return {"dataset": ds, "available": total, "exported": out.n,
            "file": os.path.basename(out.path), "bytes": os.path.getsize(out.path),
            "capped": bool(cap and total > cap), "incomplete": incomplete}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group", default="core",
                    help="dataset group: core|security|network|metrics|monitoring|all (default core)")
    ap.add_argument("--datasets", default="",
                    help="comma-separated dataset names, overrides --group")
    ap.add_argument("--since", default=None, help="ISO or now-expr (default: today 00:00 UTC)")
    ap.add_argument("--until", default="now", help="ISO or 'now' (default now)")
    ap.add_argument("--label", default="benign", help="run label prefix (default benign)")
    ap.add_argument("--max-per-dataset", type=int, default=0,
                    help="cap docs per dataset (0 = no cap)")
    ap.add_argument("--page", type=int, default=5000, help="page size (default 5000)")
    ap.add_argument("--outdir", default=None, help="override output directory")
    args = ap.parse_args()

    since = args.since or E.today_start_iso()
    until = args.until
    cap = args.max_per_dataset or None

    if args.datasets:
        datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    else:
        datasets = E.resolve_group(args.group)

    # sanity: reach ES
    try:
        info = E.ping()
    except E.ESError as e:
        sys.exit(f"ERROR: {e}")

    run = args.outdir or os.path.join(DATA_ROOT, f"{args.label}-{E.slugify_window(since, until)}")
    os.makedirs(run, exist_ok=True)
    print(f"ES       : {E.ES_URL}  (v{info['version']['number']})")
    print(f"window   : {since}  ->  {until}")
    print(f"group    : {args.group if not args.datasets else 'custom'}  ({len(datasets)} datasets)")
    print(f"out dir  : {run}")
    print(f"cap      : {cap or 'none'}\n")

    manifest = {
        "label": args.label, "group": args.group,
        "since": since, "until": until,
        "es_url": E.ES_URL, "es_version": info["version"]["number"],
        "collected_at": E.now_iso(), "cap_per_dataset": cap,
        "datasets": [],
    }
    t0 = time.time()
    for ds in datasets:
        manifest["datasets"].append(
            export_dataset(ds, since, until, run, cap, args.page))

    total_docs = sum(d.get("exported", 0) for d in manifest["datasets"])
    total_bytes = sum(d.get("bytes", 0) for d in manifest["datasets"])
    manifest["total_exported"] = total_docs
    manifest["total_bytes"] = total_bytes
    with open(os.path.join(run, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)

    print(f"\nDONE  {human(total_docs)} docs  {total_bytes/1e6:.1f} MB  "
          f"in {time.time()-t0:.0f}s")
    print(f"manifest: {os.path.join(run, 'manifest.json')}")


if __name__ == "__main__":
    main()
