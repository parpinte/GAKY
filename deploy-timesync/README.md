# GAKY time synchronisation — keep every clock on true UTC

A labelled, cross-stage dataset is only correlatable if every sensor agrees on the time. This
component guarantees that.

## The problem it fixes

The AD **PDC emulator** (the forest time authority) was **free-running with no NTP source** and
drifted ~**1 hour ahead** of true UTC. Every domain-joined Windows box syncs its clock from the
w32time hierarchy, so they **all inherited the skew**. The symptom: every Windows-origin dataset
landed ~1 h in the future —

```
windows.*  (sysmon / powershell / ...)      system.*  (security / system / application)
elastic_agent.*  (agents running on Windows)
```

— while the Linux boxes and sensors (zeek, suricata, network_traffic, web.gaky_access, wazuh)
stayed correct, because KVM guests get true UTC from the host clock. A 1 h skew also breaks
**Kerberos** (5-minute tolerance), which shows up as random ticket/auth failures.

## The fix (two parts)

1. **Router = range NTP authority** — `setup-router-ntp.sh` installs **chrony** on the Ludus
   router. The router has WAN egress, so chrony disciplines to upstream public NTP (true UTC) and
   serves the range subnet. One authoritative clock for every VLAN, matching the host/Linux boxes.
2. **Every Windows box disciplined to it** — the `gaky.ludus_timesync` role points each box's
   `w32time` at the router, raises the phase-correction caps so the first resync can **step** a
   large offset, marks the **DCs reliable** so the domain follows, and resyncs.

Linux guests are left alone (already correct from kvm-clock).

### A second, Sysmon-specific cause

Even after the clocks are correct, **`windows.sysmon_operational`** can still land ~1 h off while
every other Windows channel is right. That is a separate Sysmon quirk: Sysmon stamps its own
`UtcTime` from a time/timezone offset it captures **at service start**. If the host's clock or
timezone changes while Sysmon is running (this role correcting a skew, or the per-persona timezone
being applied after Sysmon came up), Sysmon keeps using the stale offset until it is **restarted**.
The `gaky.ludus_timesync` role therefore restarts Sysmon after fixing w32time; apply it live with
`Restart-Service Sysmon64 -Force`. Any step that changes a box's timezone later must restart Sysmon.
Tell-tale in Elasticsearch: a sysmon doc whose `@timestamp` is +1 h but whose `event.created` /
`event.ingested` are correct — the skew is in Sysmon's `UtcTime`, not the clock.

### A third cause: Sysmon network/DNS events (EID 3 / EID 22)

Sysmon timestamps its **network-connection (EID 3)** and **DNS-query (EID 22)** events from an ETW
base captured at service start, so after a clock step those two event types stay off (observed +1 h)
*even though* the clock is correct and process/file/registry events (EID 1/11/13) are fine — because
the service can't always be restarted to re-base it (it's a protected process; a wedged one needs a
reboot). Rather than chase Sysmon on every box, the fix is centralised in Elasticsearch:
`roles/gaky.ludus_elk/files/sysmon-ts-fix-pipeline.json` installs
`logs-windows.sysmon_operational@custom` (the integration's supported hook), which resets
`@timestamp` from the reliable `event.created` whenever it is >5 min ahead and tags the doc
`gaky_ts_corrected`. The ELK role installs it automatically; to apply by hand:

```bash
curl -XPUT -u elastic:$ELK_PASS \
  http://127.0.0.1:9200/_ingest/pipeline/logs-windows.sysmon_operational@custom \
  -H 'Content-Type: application/json' \
  --data-binary @roles/gaky.ludus_elk/files/sysmon-ts-fix-pipeline.json
```

It only rewrites the buggy events (correct ones are untouched), is upgrade-safe, and handles any
future clock step with no per-box work. Purge any pre-existing skewed docs with a `_delete_by_query`
on `@timestamp − event.ingested > 300s`.

## Deploy

```bash
# 1. Router: stand up the NTP server (run ON the router; re-run after a router re-provision)
sudo bash setup-router-ntp.sh                 # or: setup-router-ntp.sh 10.12.0.0/16

# 2. Windows: register the role and add it to each Windows box in range-config.yml
ludus ansible role add -d roles/gaky.ludus_timesync --force
#    add `- gaky.ludus_timesync` to the `roles:` list of every Windows VM (it is already wired in
#    range-config.yml). Default NTP target is the router (10.12.10.254); override with role_vars:
#      role_vars:
#        timesync_ntp_server: 10.12.10.254
ludus range deploy -t user-defined-roles --only-roles gaky.ludus_timesync
```

## Apply live (no redeploy)

The role is a thin wrapper over these commands — run them on each Windows box (e.g. via the
Proxmox guest agent) to fix a running range immediately:

```powershell
w32tm /config /manualpeerlist:"10.12.10.254,0x8" /syncfromflags:manual /reliable:yes /update
reg add "HKLM\SYSTEM\CurrentControlSet\Services\W32Time\Config" /v MaxPosPhaseCorrection /t REG_DWORD /d 0xFFFFFFFF /f
reg add "HKLM\SYSTEM\CurrentControlSet\Services\W32Time\Config" /v MaxNegPhaseCorrection /t REG_DWORD /d 0xFFFFFFFF /f
Restart-Service w32time ; w32tm /resync /rediscover
```

Use `/reliable:yes` on domain controllers, `/reliable:no` on members.

## Verify

```powershell
# on any Windows box: should match true UTC, source = the router
(Get-Date).ToUniversalTime().ToString('o'); w32tm /query /source     # -> 10.12.10.254,0x8
```

In Elasticsearch, freshly-ingested Windows docs should have `@timestamp` within seconds of
`event.ingested` (not ~1 h apart). After a fix, pre-existing +1 h events drain out of the
high-volume channels (Sysmon first) over the following hour — that backlog is expected and
harmless.

> **Caveat:** `setup-router-ntp.sh` runs on the router, which Ludus manages. A full
> `ludus range deploy -t router` re-provisions the router and removes chrony — re-run the script
> after. It survives ordinary reboots.
