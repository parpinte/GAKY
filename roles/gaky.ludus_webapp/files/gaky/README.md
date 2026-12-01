# GAKY Furnishings — deliberately vulnerable B2B web target

A fake office-furniture B2B storefront + help desk, built as a **labeled attack
target** for the GAKY cyber range. It exists to *emit attack telemetry* into
your detection/correlation pipeline (Suricata / Wazuh / AMiner / ELK), the way
DVWA or Juice Shop would — but instrumented so every request is self-labelling
against a ground-truth map for your neuro-symbolic (GNN+LTN) alert-correlation
research.

> ⚠️ **Isolated lab use only.** This app is intentionally insecure across the
> whole OWASP Top 10. `debug=True` alone is remote code execution. Never expose
> it to an untrusted network. Bind it to your range VLAN only.

---

## 1. What's in the box

- Flask app (modular blueprints) + MySQL/MariaDB, plausible B2B storefront,
  customer accounts, help desk ticketing, admin back-office, JSON API, and a
  B2B XML intake.
- **Broad OWASP coverage** (priority #1): every OWASP Top-10 2021 category plus
  common extras (SSTI, mass assignment, JWT `alg:none`, open redirect, DOM XSS).
- **Chainable vulns** (priority #2): designed so recon → initial access →
  foothold → privesc → lateral-movement-precursor → exfil compose into
  multi-stage kill chains (see §5).
- **Ground-truth labeling** (priority #3): `ground_truth.yaml` maps each
  `gaky_endpoint_id` (emitted in the JSON access log) to its vuln class, OWASP
  category, MITRE ATT&CK stage, an example payload, and the sensor signal(s)
  you should expect. Attack traffic labels itself.
- No attack scripts — you drive the attacks manually.

## 2. Layout

```
gaky/
  app.py              app factory, JSON access logging, top-level leak routes
  config.py           DB config, secrets, per-vuln toggles
  db.py               safe query() + unsafe raw() (for SQLi)
  schema.sql          tables + seed (weak creds, products, tickets, orders)
  blueprints/         storefront, auth, tickets, files, admin, api, b2b
  templates/, static/ UI (XSS sinks render unescaped on purpose)
  data/               invoices + a secrets file (LFI payoff)
  ground_truth.yaml   the labeling oracle
  Dockerfile, docker-compose.yml, .env.example, requirements.txt, init_db.py
```

## 3. Run it

### Option A — docker-compose (fastest)
```bash
docker compose up --build
# storefront on http://<host>:5000
```
MySQL is initialized from `schema.sql` automatically.

### Option B — bare VM (Ludus/Proxmox guest)
```bash
# MySQL/MariaDB reachable; create db + user:
#   CREATE DATABASE gaky; CREATE USER 'gaky'@'%' IDENTIFIED BY 'gakypass';
#   GRANT ALL ON gaky.* TO 'gaky'@'%';
pip install -r requirements.txt
cp .env.example .env         # edit GAKY_DB_HOST etc., then `set -a; . ./.env; set +a`
python init_db.py            # load schema + seed
python app.py                # serves on 0.0.0.0:5000
```

For an Ansible role, this reduces to: install deps, template `.env`, run
`init_db.py` once, then run `app.py` under systemd/gunicorn.

### Default credentials
| user | password | role |
|------|----------|------|
| admin | `Password123!` | admin |
| jsmith | `summer2025` | customer |
| mdupont | `brussels` | customer |
| agent1 | `helpdesk` | agent |

## 4. Vulnerability catalog

Each row's **id** is the `gaky_endpoint_id` in the logs and the key in
`ground_truth.yaml`.

| id | route | class | OWASP | quick payload |
|----|-------|-------|-------|---------------|
| storefront.search | `/search?q=` | SQLi + reflected XSS | A03 | `' UNION SELECT id,username,password_md5,role,email,api_token FROM users-- -` |
| auth.login | `/login` | SQLi auth bypass | A03/A07 | user `admin'-- -` |
| auth.login | `/login` | brute-force / no lockout | A07 | repeated POSTs |
| auth.forgot/reset | `/forgot`,`/reset` | guessable reset token + user enum | A07 | 4-char token |
| storefront.add_review | `/product/<id>/review` | stored XSS | A03 | `<script>…</script>` |
| tickets.new / reply | `/tickets/new` | stored XSS (agent-targeted) | A03 | `<img src=x onerror=…>` |
| (DOM) static/app.js | `/#welcome=` | DOM XSS | A03 | `#welcome=<img src=x onerror=alert(1)>` |
| storefront.cart_add / checkout | `/cart/add`,`/checkout` | business logic (neg qty, price override) | A04 | `qty=-5`, `price_<id>=0.01` |
| storefront.order_view | `/order/<id>` | IDOR | A01 | ID-walk |
| tickets.view | `/ticket/<id>` | IDOR | A01 | ID-walk |
| files.download | `/download?file=` | path traversal / LFI | A01 | `file=../../../../etc/passwd` |
| files.serve_upload | `/uploads/<name>` | unrestricted upload → XSS/RCE aid | A05 | upload `.html`/`.svg` |
| admin.dashboard | `/admin/*` | broken function-level access control | A01 | any logged-in user |
| admin.users | `/admin/users` | sensitive data exposure | A02 | hashes + tokens dumped |
| admin.set_role | `/admin/users/role` | privilege escalation | A01 | `role=admin` |
| admin.ping | `/admin/ping` | command injection | A03 | `host=127.0.0.1; id` |
| admin.supplier_feed | `/admin/supplier-feed` | SSRF | A10 | `url=http://169.254.169.254/…` |
| admin.quote_preview | `/admin/quote-preview` | SSTI | A03 | `{{7*7}}` → `{{config}}` |
| admin.import_config | `/admin/import` | insecure deserialization (RCE) | A08 | `!!python/object/apply:os.system ["id"]` |
| api.login | `/api/v1/login` | weak JWT + `alg:none` accepted | A02/A07 | forge unsigned token |
| api.get_user | `/api/v1/user/<id>` | BOLA + excessive exposure | A01 | iterate `id` |
| api.update_user | `/api/v1/user/<id>` PUT | mass assignment (privesc) | A01/A08 | `{"role":"admin"}` |
| b2b.order | `/b2b/order` | XXE (file read / SSRF) | A05 | external entity → `file:///etc/passwd` |
| (top-level) | `/debug`,`/backup.sql`,`/.git/config`,`/robots.txt` | security misconfig / info disclosure | A05 | GET |
| requirements.txt | — | vulnerable/outdated components | A06 | optional downgrade (see file) |

Toggles for a core subset live in `config.py` / `.env` (`V_SQLI_LOGIN`,
`V_CMDI`, `V_LFI`, `V_UPLOAD`, `V_SSRF`, `V_IDOR`, `V_SQLI_SEARCH`): set `0` to
serve the hardened path so you can capture **blocked-attack** telemetry next to
**successful-attack** telemetry for the same endpoint.

## 5. Two reference attack chains

You drive these manually; the point is that the logs will show a *sequence* your
correlation graph can stitch from one source/session.

**Chain A — web foothold to exfil (noisy, multi-sensor).**
1. Recon: `GET /robots.txt`, `/debug`, `/backup.sql`, `/.git/config` → leaks
   paths, DB creds, JWT secret. *(security_misconfig / Reconnaissance)*
2. Initial access: SQLi at `/login` (`admin'-- -`) **or** dump hashes via
   `/search` UNION, then crack the MD5s offline. *(sqli / Credential Access)*
3. Foothold: log in as admin → `/admin/*` reachable (broken access control).
4. Execution: `/admin/ping` command injection (`; id; cat /etc/passwd`) **or**
   `/admin/import` YAML RCE. *(command_injection / Execution)*
5. Pivot precursor: `/admin/supplier-feed` SSRF to an internal host or
   `169.254.169.254`. *(ssrf / Lateral Movement precursor)*
6. Exfil: read `data/.internal_notes.txt` via `/download?file=…`, or pull user
   PII from `/admin/users`. *(Collection / Exfiltration)*

This chain lights up Suricata (SQLi/traversal/shell-meta sigs, internal
egress) **and** Wazuh host rules (new process off the web user) — your
best two-source correlation exercise.

**Chain B — slow-and-low IDOR exfil (network-quiet, host-log dependent).**
1. Register or log in as a low-priv customer.
2. Walk `/order/<id>` and `/ticket/<id>` sequentially to harvest other tenants'
   orders and support threads. *(idor / Discovery+Collection)*
3. Optionally escalate via API mass assignment (`PUT /api/v1/user/<id>`
   `{"role":"admin"}`) using a token forged with `alg:none`.
4. Bulk-read and leave.

Chain B is deliberately **quiet on the wire** (every request looks like normal
browsing) so it stresses host/access-log correlation: the signal is *one
session enumerating sequential object IDs*, not any single malicious request.

## 6. Telemetry → your ELK pipeline

Every request is written as one JSON object per line to `logs/gaky_access.log`
(and stdout). Fields:

```
@timestamp, src_ip (honors X-Forwarded-For), method, path, query, body,
status, user, session_id, user_agent, referer, duration_ms,
gaky_endpoint_id, gaky_vuln_class
```

`gaky_endpoint_id` + `gaky_vuln_class` are the join keys into
`ground_truth.yaml`. Suggested labeling flow:

1. Ship `logs/gaky_access.log` with Filebeat (JSON parsing on) to Elasticsearch.
2. Join each event's `gaky_endpoint_id` to `ground_truth.yaml` to attach
   `vuln_class`, `owasp`, and `attack_stage`.
3. Label a request malicious when its endpoint is a vuln endpoint **and** the
   payload/pattern matches (e.g. UNION/`../`/shell-meta in `query`/`body`, or an
   ID-walk pattern per `src_ip`+`session_id` for the IDOR endpoints). Benign
   GHOSTS/NPC traffic to the same endpoints stays labeled benign.

Minimal Filebeat input:
```yaml
filebeat.inputs:
  - type: filestream
    id: gaky
    paths: [ "/opt/gaky/logs/gaky_access.log" ]
    parsers:
      - ndjson:
          target: ""
          add_error_key: true
```

## 7. Detection mapping (per sensor)

- **Suricata (network):** SQLi/traversal/shell-metacharacter/XXE payloads in
  URI or body; scanner user-agents and 404-storm→sensitive-path recon; internal
  egress from the web host (SSRF/pivot). Strongest anchors: `/admin/ping`,
  `/admin/supplier-feed`, `/download`, `/search`.
- **Wazuh (host/log):** new child process off the web user (command injection,
  YAML/SSTI RCE) — the highest-fidelity signal; repeated failed logins
  (brute-force); non-admin principal touching `/admin/*`; access to `/debug`,
  `/.git`, `/backup.sql`; role-change events. Point Wazuh at
  `logs/gaky_access.log` and system/auditd logs on the VM.
- **AMiner (log-structure/anomaly):** learn the benign template set from
  GHOSTS-generated traffic, then flag new templates/parameter shapes the
  attacks introduce (UNION shapes, `../` sequences, `{{ }}` bodies, sequential
  object-ID access). The self-labeling map lets you score AMiner's output.

Per-endpoint expected signals are in `ground_truth.yaml`
(`expected_suricata`, `expected_wazuh`, `host_signal`).

## 8. Notes / tuning

- To generate contrast telemetry, flip a `V_*` toggle to `0` and replay the same
  attack — the hardened path blocks it, giving you a matched benign/blocked pair.
- For A06 CVE telemetry, use the documented downgrade block in `requirements.txt`.
- Command injection needs `ping` present (the Docker image installs it).
- The uploads dir persists attacker artifacts; mount it (compose already does)
  if you want them shipped/inspected.
