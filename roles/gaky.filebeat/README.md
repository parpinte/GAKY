# gaky.filebeat

Profile-driven **Filebeat** collector for the Debian hosts in the GAKY range.
One `log_profile` variable decides which log files are shipped to Logstash.

## What it does
1. Installs **Filebeat** from the official Elastic 8.x APT repo (pinned to `beats_version`).
2. Renders `filebeat.yml` (`filestream` inputs) from the profile dictionary and starts the service.
3. For the **dns_server** profile, ensures **BIND9 query logging** is enabled (only if BIND has no `logging{}` clause yet), so there's something to collect.
4. Stamps every event with `log_profile`, `vm_name`, `scenario_id` (root fields) and a per-input `log_source`.

## Variables (`defaults/main.yml`)
| Variable | Default | Meaning |
|---|---|---|
| `log_profile` | `linux_server` | Which profile to apply (see below). Set per VM in `role_vars`. |
| `beats_logstash_host` | `10.12.40.16:5044` | Logstash Beats input. |
| `beats_version` | `8.15.3` | Filebeat version (align with ELK 8.x). |
| `scenario_id` | `baseline` | Label added to every event. |
| `filebeat_base_inputs` | syslog, auth.log | Collected on **every** Linux box. |
| `filebeat_profiles` | see below | Per-profile input list. |

## Profiles
- **dns_server** – base + BIND `query.log` (and ensures BIND query logging is on).
- **mail_server** – base + docker-mailserver container json log.
- **file_server** – base + OpenCloud container json log.
- **linux_server** – base inputs only (syslog + auth.log).

## Add a new profile
Add one entry under `filebeat_profiles` in `defaults/main.yml`:
```yaml
  my_profile:
    inputs:
      - { source: "myapp", paths: ["/var/log/myapp/*.log"] }
```
No template changes needed. (Uses the 8.x `filestream` input; each input gets a unique `id`.)

## Usage
```yaml
roles:
  - gaky.ludus_dns
  - name: gaky.filebeat
    depends_on: [{ vm_name: "{{ range_id }}-elasticsearch", role: gaky.ludus_elk }]
role_vars:
  log_profile: dns_server
  scenario_id: "lab-baseline"
```

Idempotent; re-run with `ludus range deploy -t user-defined-roles`.
