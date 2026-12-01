# gaky.winlogbeat

Profile-driven **Winlogbeat + Sysmon** collector for Windows hosts in the GAKY range.
One `log_profile` variable decides which Windows event channels are shipped to Logstash.

## What it does
1. Installs **Sysmon** (SwiftOnSecurity config) so the `Sysmon/Operational` channel is populated.
2. Installs **Winlogbeat** (zip → `Program Files` → `install-service` script).
3. Renders `winlogbeat.yml` from the profile dictionary and starts the service.
4. Stamps every event with `log_profile`, `vm_name`, `scenario_id` (root fields).

## Variables (`defaults/main.yml`)
| Variable | Default | Meaning |
|---|---|---|
| `log_profile` | `windows_generic` | Which profile to apply (see below). Set per VM in `role_vars`. |
| `beats_logstash_host` | `10.12.40.16:5044` | Logstash Beats input. |
| `beats_version` | `8.15.3` | Winlogbeat version (align with ELK 8.x). |
| `scenario_id` | `baseline` | Label added to every event. |
| `winlogbeat_install_sysmon` | `true` | Install Sysmon in-role. |
| `winlogbeat_base_channels` | Sysmon, PowerShell (x2), System, Application | Collected on **every** Windows box. |
| `winlogbeat_profiles` | see below | Per-profile channel list. |

## Profiles
- **domain_controller** – Security (scoped to AD-attack event IDs: Kerberos 4768/4769/4771, account & group mgmt, 4662/5136 DCSync/object-mod, 1102 log-cleared…), Directory Service, DNS-Server/Operational.
- **workstation** – Security (logon/process/account IDs), RDP (TerminalServices), Defender, TaskScheduler.
- **windows_generic** – base channels only.

## Add a new profile
Add one entry under `winlogbeat_profiles` in `defaults/main.yml`:
```yaml
  my_profile:
    channels:
      - name: "Security"
        event_id: "4624, 4625"
      - name: "Microsoft-Windows-SomeChannel/Operational"
```
No template changes needed.

## Usage
```yaml
roles:
  - gaky.ludus_ad
  - name: gaky.winlogbeat
    depends_on: [{ vm_name: "{{ range_id }}-elasticsearch", role: gaky.ludus_elk }]
role_vars:
  log_profile: domain_controller
  scenario_id: "lab-baseline"
```

Idempotent; re-run with `ludus range deploy -t user-defined-roles`.
