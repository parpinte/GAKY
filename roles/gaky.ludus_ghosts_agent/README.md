# gaky.ludus_ghosts_agent

Installs the **GHOSTS client** on **workstations** and connects it to the GHOSTS API server.
Rebuilt 2026-07-14 from the official docs (cmu-sei.github.io/GHOSTS). Clients self-register on
first connect — Ansible installs, configures, and starts them.

- **Windows**: full client (.NET Framework 4.6.1+, present on Win10/11/Server) → `C:\exercise\ghosts`,
  sets `ApiRootUrl` in `config/application.json`, persists via the `GHOSTS-NPC` logon scheduled task
  (fires for any user). Optional `ghosts_win_autologon` for unattended NPCs (browser/Office handlers
  need an interactive desktop session).
- **Linux**: Universal client (**.NET 9** + ICU) → `/opt/ghosts`, config in **`application.yaml`**,
  runs as a non-root `systemd` service.

## What the docs told us to add (vs a naive install)
- **Browser handlers need a WebDriver in the client directory.** The role downloads **geckodriver**
  (Firefox) next to the client binary on both OSes — without it the `BrowserFirefox` handler throws and
  no window opens. (`ghosts_install_geckodriver`, `ghosts_geckodriver_version`.)
- **Firefox** is installed best-effort (`choco install firefox` on Windows, `firefox-esr` on Linux) so
  the browser handler has a browser to drive. Toggle with `ghosts_install_firefox`.
- **Linux config is YAML** (`application.yaml`), precedence `.yaml` > `.yml` > `.json`.
- Poll interval lowered to 1 min (`ghosts_client_cycle_sleep_ms`, both `ClientUpdates`/`ClientResults`).

## Key variables
| Variable | Default | Meaning |
|---|---|---|
| `ghosts_api_url` | `http://10.12.70.10:5000/api` | **Must** be the server's mgmt-VLAN IP + `/api`. |
| `ghosts_client_cycle_sleep_ms` | `60000` | Poll/report interval; release default is 300000 (5 min). |
| `ghosts_install_geckodriver` | `true` | Download geckodriver into the client dir (Firefox handler). |
| `ghosts_install_firefox` | `true` | Best-effort Firefox install for browser handlers. |
| `ghosts_win_download_url` / `ghosts_linux_download_url` | `""` (auto) | Explicit client zip URL; else resolved from the GitHub releases API. |
| `ghosts_win_autologon` | `false` | Auto-login a domain user so the NPC runs unattended. |
| `ghosts_win_autologon_user` / `_password` | `""` | The persona to auto-login (e.g. an HR/Finance user). |
| `ghosts_linux_user` | `developer` | Non-root local user the Linux client runs as. |

## Usage (workstations only)
```yaml
roles:
  - gaky.ludus_endpoint            # Windows; or gaky.ludus_linux_join on a Linux desktop
  - name: gaky.ludus_ghosts_agent
    depends_on:
      - vm_name: "{{ range_id }}-ghosts"
        role: gaky.ludus_ghosts
role_vars:
  ghosts_api_url: "http://10.12.70.10:5000/api"
  ghosts_win_autologon: true       # optional, Windows: unattended persona
  ghosts_win_autologon_user: atrabelsi
```

## Health / truth sources on the client
- `logs/app.log` — handler starts + fatal errors (check here for BrowserFirefox/geckodriver issues).
- `logs/clientupdates.log` — timelines pulled from the API.
- `instance/id.json` — exists once the client has reported to the API at least once.
