#!/usr/bin/env python3
"""
iris-alert-poller — license-free ELK -> DFIR-IRIS auto-ticketing.

Why this exists: the old design attached a Kibana .webhook connector to 228 high/critical
detection rules. Webhook connector *actions* require a Gold+ license; on the free Basic tier
they silently never fire. Detection rules still RUN and still write alerts to the security
alerts index on Basic — so instead of a connector, this poller reads that index directly and
creates IRIS alerts over the IRIS REST API. No license feature required.

Runs as a long-lived systemd service on the detect box. Config comes from an EnvironmentFile
(/etc/iris-poller/poller.env). Watermark + seen-uuid state persist under /var/lib/iris-poller.

IRIS severity ids are non-standard: 6=Critical 5=High 1=Medium 4=Low 3=Info 2=Unspecified.
alert_status_id 2 = New; alert_customer_id 1 = default customer.
"""
import json, os, ssl, sys, time, urllib.request, urllib.error
from collections import deque

ES_URL      = os.environ.get("ES_URL", "https://10.12.50.16:9200")
ES_USER     = os.environ.get("ES_USER", "elastic")
ES_PASS     = os.environ.get("ES_PASS", "changeme")
ES_INDEX    = os.environ.get("ES_INDEX", ".alerts-security.alerts-default")
IRIS_URL    = os.environ.get("IRIS_URL", "https://127.0.0.1")
IRIS_KEY    = os.environ.get("IRIS_KEY", "")
IRIS_CUST   = int(os.environ.get("IRIS_CUSTOMER_ID", "1"))
POLL_SECS   = int(os.environ.get("POLL_INTERVAL", "60"))
SEVERITIES  = [s.strip() for s in os.environ.get("SEVERITIES", "high,critical").split(",") if s.strip()]
STATE_DIR   = os.environ.get("STATE_DIR", "/var/lib/iris-poller")
WM_FILE     = os.path.join(STATE_DIR, "watermark")
SEEN_FILE   = os.path.join(STATE_DIR, "seen.json")
BATCH       = int(os.environ.get("BATCH_SIZE", "200"))

IRIS_SEV = {"critical": 6, "high": 5, "medium": 1, "low": 4, "informational": 3}

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE  # self-signed IRIS + ES certs in the lab


def log(*a):
    print("[iris-poller]", *a, flush=True)


def _req(url, data=None, headers=None, method=None):
    hdr = {"Content-Type": "application/json"}
    if headers:
        hdr.update(headers)
    body = json.dumps(data).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, headers=hdr, method=method or ("POST" if body else "GET"))
    with urllib.request.urlopen(r, context=CTX, timeout=30) as resp:
        return resp.status, json.loads(resp.read().decode() or "{}")


def _es_auth():
    import base64
    tok = base64.b64encode(f"{ES_USER}:{ES_PASS}".encode()).decode()
    return {"Authorization": f"Basic {tok}"}


def load_state():
    wm = "now-24h"
    seen = deque(maxlen=5000)
    try:
        wm = open(WM_FILE).read().strip() or wm
    except OSError:
        pass
    try:
        seen = deque(json.load(open(SEEN_FILE)), maxlen=5000)
    except (OSError, ValueError):
        pass
    return wm, seen


def save_state(wm, seen):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = WM_FILE + ".tmp"
    open(tmp, "w").write(wm)
    os.replace(tmp, WM_FILE)
    json.dump(list(seen), open(SEEN_FILE, "w"))


def query_alerts(wm):
    q = {
        "size": BATCH,
        "sort": [{"@timestamp": "asc"}],
        "query": {"bool": {"filter": [
            {"terms": {"kibana.alert.severity": SEVERITIES}},
            {"range": {"@timestamp": {"gte": wm}}},
        ]}},
    }
    status, res = _req(f"{ES_URL}/{ES_INDEX}/_search", data=q, headers=_es_auth())
    return res.get("hits", {}).get("hits", [])


def to_iris(src, uuid):
    sev = (src.get("kibana.alert.severity") or "high").lower()
    rule = src.get("kibana.alert.rule.name") or "Elastic detection"
    reason = src.get("kibana.alert.reason") or rule
    host = src.get("host.name") or (src.get("host") or {}).get("name") or ""
    return {
        "alert_title": f"[ELK] {rule}",
        "alert_description": reason,
        "alert_source": "Elastic SIEM",
        "alert_source_ref": uuid,                       # dedup key on the IRIS side
        "alert_source_link": "",
        "alert_severity_id": IRIS_SEV.get(sev, 5),
        "alert_status_id": 2,
        "alert_customer_id": IRIS_CUST,
        "alert_source_event_time": src.get("@timestamp", ""),
        "alert_note": "",
        "alert_tags": f"elk,{sev}" + (f",{host}" if host else ""),
        "alert_source_content": {k: v for k, v in src.items()
                                 if k.startswith("kibana.alert.") or k in ("host.name", "@timestamp")},
    }


def post_iris(payload):
    status, res = _req(f"{IRIS_URL}/alerts/add",
                       data=payload,
                       headers={"Authorization": f"Bearer {IRIS_KEY}"})
    return status, res


def tick():
    wm, seen = load_state()
    hits = query_alerts(wm)
    if not hits:
        return 0
    seen_set = set(seen)
    created = 0
    newest = wm
    for h in hits:
        uuid = h.get("_id") or (h.get("_source", {}).get("kibana.alert.uuid"))
        src = h.get("_source", {})
        ts = src.get("@timestamp", "")
        if ts:
            newest = ts
        if not uuid or uuid in seen_set:
            continue
        try:
            st, res = post_iris(to_iris(src, uuid))
            if st in (200, 201):
                created += 1
                seen.append(uuid); seen_set.add(uuid)
            else:
                log("IRIS non-2xx", st, str(res)[:200])
        except urllib.error.HTTPError as e:
            log("IRIS HTTPError", e.code, e.read()[:200])
        except Exception as e:  # noqa
            log("IRIS error", repr(e))
    # advance watermark to the newest seen (gte + seen-set dedup avoids same-ms loss)
    save_state(newest or wm, seen)
    if created:
        log(f"created {created} IRIS alert(s); watermark -> {newest}")
    return created


def main():
    if not IRIS_KEY:
        log("FATAL: IRIS_KEY empty — poller cannot authenticate. Exiting.")
        sys.exit(1)
    log(f"start: ES {ES_URL}/{ES_INDEX} sev={SEVERITIES} -> IRIS {IRIS_URL} every {POLL_SECS}s")
    while True:
        try:
            tick()
        except urllib.error.HTTPError as e:
            log("ES/IRIS HTTPError", e.code, e.read()[:200])
        except Exception as e:  # noqa
            log("tick error", repr(e))
        time.sleep(POLL_SECS)


if __name__ == "__main__":
    main()
