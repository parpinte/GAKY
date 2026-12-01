# GAKY — Ansible Roles Guide

How the Ansible automation for the GAKY cyber range is structured, the conventions every
role follows, how roles are wired into the range, and how to create a new one.

The range is built on **Ludus** (Proxmox-based). Ludus deploys each VM from a template, joins
it to its domain, and then runs the list of Ansible **roles** declared for that VM in the range
config. All custom automation lives in reusable roles under `roles/`, namespaced `gaky.*`.

- **Active range config:** `range-config.gaky.yml` (range `GK`, network `10.12.0.0/16`,
  3 AD domains: `gaky.lab` / `mfg.gaky.lab` / `mobilia.lab`).
- **Custom roles:** `roles/gaky.*`
- **External collections** (installed via `ludus ansible collection add`): `badsectorlabs.ludus_windows_utils`
  (GOAD-style AD content, LAPS, gMSA, ACLs, trusts, misconfigs), `badsectorlabs.ludus_adcs`, `badsectorlabs.ludus_mssql`.

---

## 1. Role anatomy

Every `gaky.*` role follows the standard Ansible-Galaxy layout. A minimal role:

```
roles/gaky.ludus_autologon/
├── tasks/main.yml        # the steps (required)
├── defaults/main.yml     # tunable variables with sane defaults
└── meta/main.yml         # galaxy_info (namespace: gaky, platforms) + dependencies
```

A richer, OS-aware role adds dispatch + payloads:

```
roles/gaky.elastic_agent/
├── tasks/main.yml        # OS dispatch only (include windows.yml or linux.yml)
├── tasks/windows.yml     # Windows steps
├── tasks/linux.yml       # Linux steps
├── defaults/main.yml     # variables
├── handlers/main.yml     # restart handlers (optional)
├── templates/*.j2        # Jinja2-templated config files
├── files/*               # static payloads shipped to the target
├── meta/main.yml
└── README.md             # what it does + variables (recommended)
```

`meta/main.yml` is intentionally small — it declares the namespace/role name, supported
platforms, and `dependencies: []` (GAKY roles do **not** use Ansible role dependencies; ordering
is expressed in the range config instead — see §4).

---

## 2. Conventions every role follows

These patterns are applied consistently so roles are predictable, re-runnable, and safe.

### OS-aware dispatch
A role that supports both Windows and Linux keeps `tasks/main.yml` as a **dispatcher only** and
puts the real work in `windows.yml` / `linux.yml`:

```yaml
# tasks/main.yml
- name: Windows path
  ansible.builtin.include_tasks: windows.yml
  when: ansible_os_family == "Windows"

- name: Linux path
  ansible.builtin.include_tasks: linux.yml
  when: ansible_os_family != "Windows"
```

Windows-only roles start with `meta: end_host` for non-Windows targets so they are a clean no-op
if ever applied to the wrong host.

### Idempotency
Tasks are written so a second run changes nothing: `creates:` guards on shell commands,
`win_stat`/`stat` pre-checks before installs, config writes via `copy`/`template` (which only
report `changed` on a real diff), and "add only if absent" checks before creating shares, users,
or registry keys. A reboot is gated on `when: <something> is changed` so re-runs don't reboot.

### Best-effort vs. hard-fail
Steps that can legitimately be unavailable in a lab (an optional package mirror, a web UI that
may lag) use `failed_when: false` and a following `debug` task that **states the real outcome**,
so a non-critical step never aborts the whole deploy but is still visible in the log. Steps that
must succeed (an enrollment token, a domain join) `assert`/fail loudly.

### Feature toggles + variables
Every non-trivial behaviour is a variable in `defaults/main.yml` so it can be turned off or
retargeted from the range config without editing the role. Conventions:
- Toggles default to the desired lab behaviour (e.g. `gaky_seed_npcs: true`).
- Variable names are prefixed by the role's intent (`gaky_*`, `elk_*`, `fleet_*`, `office_*`,
  `wazuh_*`, `beats_*`, `proxy_*`).
- Secrets passed at deploy time (not committed) use a placeholder in the file plus a role var
  filled from an environment variable; tasks that handle secrets set `no_log: true`.

### Templating
Config files that depend on range facts (IPs, domain, ports, keys) are Jinja2 templates
(`templates/*.j2`) rendered with `template`/`win_template`. Static payloads (scripts, rule
bundles, seed data) live in `files/` and are shipped with `copy`/`win_copy`.

### Waiting for dependencies
Where a step needs a service that may still be coming up (Kibana/Fleet, a DC's AD Web Services,
an indexer API), the role **waits with retries** (`until:` + `retries:`/`delay:`, or a readiness
loop) rather than assuming the dependency is ready. This absorbs Ludus's parallel wave ordering.

---

## 3. Role catalogue

### Identity / Active Directory
| Role | Runs on | Purpose |
|---|---|---|
| `gaky.ludus_child_domain` | child DCs | Promote `mfg.gaky.lab` into the forest with a hardened parent-readiness gate |
| `gaky.ludus_dns_conditional_forwarder` | DCs | Cross-domain + public-zone name resolution |
| `gaky.ludus_dept_shares` | each DC | Per-department SMB shares + AGDLP NTFS + audit SACL + group-aware `H:` logon script, domain-parameterised |
| `gaky.ludus_autologon` | workstations | Writes the Winlogon `DefaultPassword` + `SyncForegroundPolicy` so the persona auto-logs-in reliably |
| `gaky.ludus_linux_join` | Linux servers | realmd/SSSD join to `gaky.lab`, dept-group SSH + sudo |

### Endpoints / workstations
| Role | Purpose |
|---|---|
| `gaky.ludus_keyboard` | Belgian keyboard + time hardening (every VM) |
| `gaky.ludus_office` | Office LTSC Pro Plus 2024 via the Office Deployment Tool |
| `gaky.ludus_ws_apps` | Workstation applications (Chocolatey-based, non-fatal) |

### Telemetry / SOC
| Role | Runs on | Purpose |
|---|---|---|
| `gaky.ludus_elk` | ELK box | Dockerised Elasticsearch/Logstash/Kibana + integrations + prebuilt & custom detection rules |
| `gaky.ludus_fleet` | ELK box | Fleet Server + per-OS agent policies + integration package policies |
| `gaky.elastic_agent_fleet` | every endpoint | Installs + Fleet-enrols the Elastic Agent; installs Sysmon + enables PowerShell logging on Windows |
| `gaky.ludus_wazuh_server` | Wazuh box | All-in-one Wazuh (indexer+manager+dashboard) with a pinned admin password |
| `gaky.ludus_wazuh_agent` | every endpoint | Wazuh agent, auto-enrols to the manager |
| `gaky.ludus_suricata` / `gaky.ludus_zeek` | NSM sensor | IDS + network-security-monitoring on the mirrored span |
| `gaky.ludus_mirror_tap` | sensor/router side | Traffic-mirror plumbing for the NSM sensor |
| `gaky.ludus_iris` | DFIR box | DFIR-IRIS case management + a licence-free ELK→IRIS alert poller |
| `gaky.ludus_proxy` | app boxes | nginx TLS reverse proxy so apps get clean hostnames (Kibana, EveBox, OpenCloud) |

### Services / DMZ
| Role | Purpose |
|---|---|
| `gaky.ludus_dns` | Public BIND9 (split-horizon `gaky.eu`) |
| `gaky.ludus_mail` | Mail server + webmail (deliberately insecure) |
| `gaky.ludus_vpn` | Remote-access VPN (credentials mirror AD) |
| `gaky.ludus_files` | OpenCloud file share (deliberately insecure) |
| `gaky.ludus_webapp` | Vulnerable Flask/MySQL storefront (labeled attack surface) |
| `gaky.ludus_gitea` | Internal Git service |
| `gaky.ludus_iis_upload` | IIS upload-RCE initial-access surface |

### Attacker / background traffic
| Role | Purpose |
|---|---|
| `gaky.ludus_attacker` | Kali setup (resolver pinned to the DMZ DNS) |
| `gaky.ludus_ghosts` | GHOSTS server (Docker) + n8n traffic-orchestration restore + NPC seeding |
| `gaky.ludus_ghosts_agent` | GHOSTS client on each workstation + empty base timeline + client-log cap |
| `gaky.ludus_ghosts_build` | Optional de-fingerprinted GHOSTS client build |

> **Superseded roles (kept in the repo, not wired into the active config):**
> `gaky.filebeat`, `gaky.winlogbeat`, `gaky.ludus_beats`, `gaky.elastic_agent` (non-Fleet),
> `gaky.ludus_wazuh_indexer`, `gaky.ludus_wazuh_manager`, `gaky.ludus_freeipa`,
> `gaky.ludus_ipa_client`, `gaky.ludus_desktop`, `gaky.ludus_endpoint`, `gaky.ludus_ad`.
> They represent earlier approaches that were replaced (e.g. classic Beats → one Fleet-managed
> Elastic Agent; multi-node Wazuh → all-in-one). Delete them if you want a leaner tree.

---

## 4. How roles are wired into the range config

Each VM block in `range-config.gaky.yml` lists its roles and a single shared `role_vars`
dictionary. Example:

```yaml
- vm_name: '{{ range_id }}-WS-FIN01'
  hostname: hq-ws-fin01
  template: win11-22h2-x64-enterprise-template
  vlan: 30
  domain: { fqdn: gaky.lab, role: member }
  roles:
  - gaky.ludus_keyboard
  - gaky.ludus_ghosts_agent
  - gaky.ludus_office
  - gaky.elastic_agent_fleet
  - gaky.ludus_wazuh_agent
  - name: badsectorlabs.ludus_windows_utils.ludus_ad_misconfigs   # entry form allows depends_on
    depends_on:
    - vm_name: '{{ range_id }}-DC01'
      role: badsectorlabs.ludus_windows_utils.ludus_bulk_ad_content
  - gaky.ludus_autologon
  role_vars:
    log_profile: workstation
    gaky_autologon_user: mchen
    gaky_autologon_password: '...'
```

Key points:
- **Two role forms.** A role with no cross-host ordering is a bare string (`- gaky.ludus_office`).
  A role that must run after something on **another** VM uses the mapping form with `depends_on`.
- **`role_vars` is one shared dict per VM**, applied to every role on that VM. Different roles
  read different keys (name-spaced prefixes keep them from colliding). This is how the same role
  is parameterised per machine (e.g. each workstation's `log_profile` or autologon persona).
- **Ordering within a VM** follows the list order; **ordering across VMs** is expressed only with
  `depends_on`. Ludus itself deploys VMs in dependency **waves** (DCs → member servers →
  workstations/sensors), so a role that needs the DC's AD content `depends_on` that DC's
  `ludus_bulk_ad_content`.
- **Globals** (`defaults:` block + top-level keys) hold range-wide values (functional levels,
  default domain admin, timezone). Role defaults can reference them.

---

## 5. Creating a new role

1. **Scaffold** the directory:
   ```
   roles/gaky.ludus_<name>/
     tasks/main.yml
     defaults/main.yml
     meta/main.yml
   ```
2. **meta/main.yml** — copy an existing role's and set `role_name`/`description`/`platforms`;
   keep `dependencies: []`.
3. **defaults/main.yml** — declare every tunable with a default. Toggles default to the intended
   lab behaviour. Any secret gets a placeholder + a deploy-time variable.
4. **tasks/main.yml** — if it targets both OSes, make it a dispatcher to `windows.yml`/`linux.yml`;
   otherwise write the steps directly. Apply the §2 conventions: idempotent, best-effort where
   appropriate, wait-with-retries for dependencies, `no_log` on secrets, reboot only `when ... is changed`.
5. **templates/ & files/** — templated configs as `*.j2`; static payloads in `files/`.
6. **Wire it** into the relevant VM(s) in `range-config.gaky.yml` (roles list + any `role_vars`),
   using `depends_on` if it must run after something on another VM.
7. **Register + deploy** (see §6).

---

## 6. Registering, validating, deploying

The Ludus host runs **uploaded** copies of the roles, not the working tree — so **re-register a
role after every edit**, or its next deploy will use the stale copy:

```bash
# register / update one role on the Ludus host
ludus ansible role add -d roles/gaky.ludus_<name> --force

# (re-)register everything after a broad change
for r in roles/gaky.*; do ludus ansible role add -d "$r" --force; done

# external collections (once)
ludus ansible collection add badsectorlabs.ludus_windows_utils
ludus ansible collection add badsectorlabs.ludus_adcs
ludus ansible collection add badsectorlabs.ludus_mssql

# load the range config, then deploy
ludus range config set -f range-config.gaky.yml
ludus range deploy                 # or: -l VM1,VM2  to limit to specific hosts
ludus range logs -f                # live task output
ludus range status -w
```

Validation habits before deploying:
- YAML parses: `python3 -c "import yaml; list(yaml.safe_load_all(open('range-config.gaky.yml')))"`
  and the same `yaml.safe_load` on edited role files.
- Shell payloads: `bash -n roles/.../files/<script>.sh`.
- Any data bundle (e.g. detection-rule NDJSON) parses line-by-line before it is shipped.

> **After any deploy that aborts partway**, re-run a **full** `ludus range deploy` and verify the
> end state directly (e.g. enrolled agents == number of endpoints), not just that the range status
> reads `SUCCESS` — a later targeted re-run can flip the status while earlier waves are still
> incomplete.

---

## 7. Post-deploy steps (not expressible as roles)

A few things run on the Proxmox host or depend on all clients being up, so they live as scripts
rather than roles:
- **Router NSM mirror** — `deploy-suricata/gaky-mirror.sh` + `gaky-mirror.service` (span mirror to
  the sensor; re-run after a router rebuild).
- **Windows / Office MAK activation** — `deploy-activation/activate-windows.sh` (run manually with
  the MAK keys).
- **Attacker box restore** — the Kali box is restored from a Proxmox backup over its fresh VM after
  a destroy/redeploy.
