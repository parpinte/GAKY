# gaky.elastic_agent

One **standalone Elastic Agent** per box, replacing the four Beats
(Winlogbeat / Filebeat / Auditbeat / Packetbeat). Ships to the range's existing
**Logstash Beats input (`10.12.40.16:5044`)** — no Fleet Server, no enrollment,
so deployment + configuration are 100% Ansible and work offline on the
allowlisted range network.

## How it works
- **One OS-aware role.** `tasks/main.yml` dispatches to `windows.yml` or
  `linux.yml` on the gathered OS family. The same `log_profile` var selects
  Windows event channels *or* Linux file inputs from the profile dictionaries in
  `defaults/main.yml`.
- **Windows:** installs Sysmon (SwiftOnSecurity config) + the Elastic Agent zip
  (`elastic-agent.exe install -f`, standalone), then templates
  `C:\Program Files\Elastic\Agent\elastic-agent.yml`.
- **Linux:** installs the Elastic Agent `.deb`, templates
  `/etc/elastic-agent/elastic-agent.yml`. The `dns_server` profile also ensures
  BIND9 query logging (only if no `logging{}` clause already exists).
- **Labeling:** an `add_fields` processor stamps every event with
  `log_profile`, `vm_name`, `scenario_id` (root fields) for labeled telemetry.

## Where the data lands
Each event carries `data_stream.dataset` (e.g. `windows.security`,
`system.auth`, `network.suricata_eve`). The updated `gaky.ludus_elk`
`logstash.conf` routes those into plain indices named
`logs-<dataset>-<namespace>`, which the `logs-*` pattern in Kibana's Security
default index already matches — so the prebuilt detection rules see them with no
per-rule edits.

## Profiles
| `log_profile`       | OS      | Collects |
|---------------------|---------|----------|
| `domain_controller` | Windows | Security (AD-attack IDs) + Directory Service + DNS-Server + base channels |
| `workstation`       | Windows | Security (logon/process) + RDP + Defender + TaskScheduler + base |
| `windows_generic`   | Windows | base channels only (Sysmon/PowerShell/System/Application) |
| `dns_server`        | Linux   | BIND `query.log` (+ ensures logging) + syslog/auth |
| `mail_server`       | Linux   | docker-mailserver container json + syslog/auth |
| `file_server`       | Linux   | OpenCloud container json + syslog/auth |
| `nids`              | Linux   | Suricata `eve.json` (NDJSON parsed) + syslog/auth |
| `linux_server`      | Linux   | syslog/auth only |

## Full ECS (optional, needs EPR)
Offline you get **base ECS** (host.*, event.code, winlog.*, agent.*, message)
plus Sysmon's raw `event_data`. The rich Sysmon/Windows/System categorisation
(`event.category`, `process.command_line`, …) comes from the **integration
ingest pipelines**. Set `elastic_agent_install_integration_pipelines: true`
(and allowlist the Elastic Package Registry from Kibana) to install the
`windows` / `system` / `network_traffic` packages; their index templates match
`logs-<dataset>-*` and set a `default_pipeline`, so ES enriches the same indices
automatically.

## Register + deploy
```bash
ludus ansible role add -d roles/gaky.ludus_elk     --force   # updated logstash routing
ludus ansible role add -d roles/gaky.elastic_agent --force
ludus range config set -f range-config.step12-elastic-agent.yml
ludus range deploy && ludus range logs -f
```
