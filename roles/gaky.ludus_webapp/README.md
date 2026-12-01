# gaky.ludus_webapp

Deploys the **GAKY Furnishings** deliberately-vulnerable Flask + MySQL web target
(from `gaky.zip`, embedded in `files/gaky/`) on the DMZ web box (M07, VLAN 20 .13)
via `docker compose`. It is a labeled attack surface: every request is written as
one JSON line to `logs/gaky_access.log` with `gaky_endpoint_id` + `gaky_vuln_class`,
which join to `ground_truth.yaml` for supervised dataset labeling.

## What it does
- Installs **docker-ce** (official repo, zstd-capable) + `apparmor`, restarts Docker.
- Copies the app to `{{ gaky_web_dir }}` (`/opt/gaky`), drops a compose override that
  runs both containers `apparmor=unconfined`, keeps `GAKY_DEBUG=1` and the `V_*`
  vuln toggles on, and `docker compose up -d --build`.
- Storefront listens on `:5000` (published on the host). Front it with
  `gaky.ludus_proxy` for `https://web.gaky.eu`.

## Telemetry
- `gaky.elastic_agent` with `log_profile: web_app` ships
  `/opt/gaky/logs/gaky_access.log` (NDJSON) to ELK as dataset `web.gaky_access`.
- Suricata sees the HTTP attacks once the box's tap is mirrored to the Suricata VM.

## Key vars (see defaults/main.yml)
- `gaky_web_dir` (default `/opt/gaky`)
- `gaky_web_port` (default `5000`)
- `gaky_web_debug` (default `"1"` — Werkzeug console RCE, intentional)
- `gaky_web_vuln_toggles` — per-OWASP toggles; set any to `"0"` for the hardened
  path to capture matched blocked-attack telemetry.

## Default app creds (LAB ONLY)
`admin` / `Password123!` · MySQL `gaky` / `gakypass` (root `rootpass`).

> Intentionally insecure across the OWASP Top 10. Isolated range use only.
