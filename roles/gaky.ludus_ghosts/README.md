# gaky.ludus_ghosts

Deploys the **GHOSTS** (CMU SEI) NPC framework **server** on a Debian box — dockerized
API + Angular UI + Grafana + n8n + Postgres. Rebuilt 2026-07-14 from the official quickstart
(cmu-sei.github.io/GHOSTS). Put it on an isolated **management VLAN** so the client→API control
channel is trivial to filter out of the dataset.

## What it does
1. Installs **docker-ce** (official apt repo — needed so the zstd-compressed n8n image extracts;
   distro `docker.io` 20.10 can't) + apparmor, then clones the GHOSTS repo.
2. Renders `.env` (DB password + browser-facing `WEB_*` URLs = this box's IP).
3. Drops a compose override: `apparmor=unconfined` (debian-12 template has no apparmor userspace)
   **and** the box-IP `CorsPolicy__Origins` env on the API (or the UI's data pages 500 with "status 0").
4. `docker compose up -d --build` — builds api+frontend from source (first run 15-30 min), all 5 containers.
5. Self-heals the Postgres password (for reused volumes), waits for API/UI, purges GHOSTS' demo seed data.

## Endpoints (once up)
- Management UI: `http://<box>:4200`
- API + Swagger (agents connect at `/api`): `http://<box>:5000/`
- Grafana: `http://<box>:3000`  ·  n8n: `http://<box>:5678`

## Key variables
| Variable | Default | Meaning |
|---|---|---|
| `ghosts_repo_version` | `master` | Repo ref (pin to a release tag for reproducibility). |
| `ghosts_postgres_password` | `Scotty@@1!` | Must match the API's baked-in connection string. |
| `ghosts_extra_cors_origin` | `http://<box-ip>:4200` | Origin added to the API CORS policy; `""` = stock. |
| `ghosts_purge_demo_data` | `true` | Delete the fake `atropia.mil` seed machines/NPCs after boot. |
| `ghosts_api_port` / `ghosts_ui_port` | 5000 / 4200 | Host ports. |

Idempotent; re-run with `ludus range deploy`. Sizing: **8 GB / 4 vCPU** (builds .NET + Angular).
Pair with `gaky.ludus_ghosts_agent` on the workstations.

## Upstream "Run Timeline" bug — PATCHED here
Stock GHOSTS: GUI Machines → **Run Timeline** queues an empty (`update: null`) timeline because the frontend
posts it under key `timeline` while `POST /api/timelines` binds `MachineUpdateViewModel.Update`. This role
patches `Ghosts.Frontend/.../timeline.service.ts` before the Angular build so the request is sent under
`update` (the API's real contract) — so the GUI queues populated, deliverable timelines out of the box.

## Faster cadence
`ghosts_queue_sync_delay_seconds` (default 5, stock 10) sets the API's background flush via env
(`ApplicationSettings__QueueSyncDelayInSeconds`) — no source patch. Pair with the agent role's
`ghosts_client_cycle_sleep_ms` (30 s) for snappy push → execute → results.
