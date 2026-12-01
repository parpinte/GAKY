# GAKY dataset analysis

Tooling to **snapshot** the range's telemetry out of ELK and **profile** each run
for quality. Built around the two-day experiment shape:

| day | run | what it is |
|---|---|---|
| today | **benign** baseline | normal AD / user / web activity only |
| tomorrow | **attack** run | benign + the adversary scenario on top |

Each run is exported to its own immutable, versioned directory so the two can be
diffed and carried to the LTN/ML box offline — independent of the range's wipe
cycle (the live ELK indices get purged between experiments).

Everything here is **stdlib-only Python 3** — no `pip install` needed to collect
or profile. (The optional pandas/sklearn layer in `requirements.txt` is only for
deeper offline analysis.)

## Connection

The scripts talk to the live ELK box (VMID 178, `10.12.50.16:9200`). From the
analyst Mac this works **over the WireGuard tunnel** (the range's `10.12.0.0/16`
is routed down a `utun` interface). Confirm with:

```bash
curl -s -u elastic:changeme http://10.12.50.16:9200 | grep cluster_name
```

Override the target with env vars if needed:
`GAKY_ES_URL`, `GAKY_ES_USER`, `GAKY_ES_PASS`.

## Files

| file | role |
|---|---|
| `esutil.py` | shared ES client (urllib) + the dataset taxonomy (`SECURITY` / `NETWORK` / `METRICS` / `MONITORING` groups) |
| `collect.py` | PIT + `search_after` export → `data/<label>-<date>/<dataset>.ndjson.gz` + `manifest.json` |
| `profile_baseline.py` | quality + baseline-profiling report → `baseline_report.{md,json}` |
| `requirements.txt` | optional deps for the pandas/ML layer |

`data/` is git-ignored (large, regenerated from ELK). The code here **is** tracked.

## 1. Collect today's benign snapshot

```bash
# core = security + network sources, all of today (UTC), skips the metrics firehose
python3 collect.py --group core --label benign

# tomorrow, same command with the attack label + window
python3 collect.py --group core --label attack --since 2026-11-26T00:00:00Z

# other knobs
python3 collect.py --group security --since now-2h          # just the security sources, last 2h
python3 collect.py --datasets suricata.eve,zeek.http        # explicit datasets
python3 collect.py --group all                              # include windows.perfmon etc. (huge)
python3 collect.py --max-per-dataset 200000                 # cap a sample
```

Output: `data/benign-2026-11-25/` with one `*.ndjson.gz` per dataset (each doc
keeps its `_id`/`_index` for provenance) and a `manifest.json` recording the
exact window, ES version, per-dataset available-vs-exported counts, and sizes.

### Dataset groups

- **security** — `system.security/system/application/auth/syslog`, `windows.sysmon_operational`, `windows.powershell*`, `web.gaky_access`, `wazuh.alerts`, `suricata.eve`
- **network** — all `zeek.*`, `network_traffic.*`, `nginx.*`
- **core** — security + network (the default; the dataset-relevant sources)
- **metrics** — `windows.perfmon/service`, `system.cpu/memory/process/...` (the firehose; excluded by default)
- **monitoring** — `elastic_agent.*`, `fleet_server.*` (agent self-telemetry; not part of the dataset)

## 2. Profile a run (the "tests")

```bash
# profile today's window and write the report into the run dir
python3 profile_baseline.py --label benign --run data/benign-2026-11-25

# ad-hoc, e.g. the last 6 hours, report to ./
python3 profile_baseline.py --since now-6h

# just the dataset inventory table (counts/rates/time span)
python3 profile_baseline.py --inventory-only
```

The report has six checks, each **PASS / WARN / FAIL**:

| # | check | what it catches |
|---|---|---|
| 1 | **Inventory** | per-dataset volume, docs/min, time span |
| 2 | **Coverage** | gaps in 5-min histograms = collection outages (agent died / box down) |
| 3 | **Skew** | `@timestamp` vs `event.ingested` > 300 s — validates the Sysmon/clock-sync fix is holding |
| 4 | **Hosts** | derives the live fleet from the metrics firehose, flags any box **not** shipping its Security/Sysmon channel |
| 5 | **Labels** | `web.gaky_access` `gaky_endpoint_id` / `gaky_vuln_class` fill ratio + distribution |
| 6 | **Benign** | genuine attack evidence on the wire — **fails only on Suricata attack-class signatures or Wazuh level ≥12** |

### Reading the benign day

This range **intentionally** runs paired ATK/BEN detection rules that fire on
GHOSTS benign *twins*. So on the benign day you *expect*:

- a non-zero Kibana detection-alert count (logon/logoff/share-access twins) — **not** an attack;
- `web.gaky_access` carrying `vuln_class` labels (they describe the *endpoint's* vuln class, not that the request was malicious);
- a handful of `GAKY-ATK-*` rules firing on benign traffic.

Section 6 reports that last number as the **benign false-positive rate of each
ATK rule** — the baseline to subtract/know before tomorrow. The gate only turns
red on real network/HIDS attack evidence, so a clean benign day reads
`coverage/skew/hosts ✅, labels/benign ⚠️`.

On the **attack day**, re-run the profiler: checks 2–4 (collection health) must
stay green, while 5–6 are expected to light up — section 6's Suricata
attack-class count becomes the network-IOC ground truth.

## 3. Deeper analysis / ML (optional)

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
```

Then load the gzipped NDJSON snapshots with pandas (`pd.read_json(path,
lines=True)`), or convert to Parquet for the LTN box. The benign snapshot is the
training/reference distribution; the attack snapshot is the labelled test set.
