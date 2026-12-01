# Dev Ubuntu boxes — Gitea SSH push + GHOSTS agent

Boxes: **GK-dev-1 (10.12.30.11)**, **GK-dev-2 (10.12.30.12)** (Ubuntu 24.04, AD-joined, GHOSTS user `developer`).
Gitea: `http://10.12.30.13:3000`. GHOSTS API: `http://10.12.70.10:5000`.

---

## Part 1 — enable Gitea's built-in SSH server (on GK-dev-share)
Use Gitea's own SSH server on port **2222** (no need to touch the host sshd or the `git` user's keys —
Gitea manages the keys internally). Add to `app.ini` and restart:
```bash
sudo su -s /bin/bash git -c "cat >> /etc/gitea/app.ini <<'INI'

[server.ssh]
INI"
# add the SSH keys under [server]:
sudo sed -i '/^\[server\]/a START_SSH_SERVER = true\nSSH_DOMAIN = 10.12.30.13\nSSH_PORT = 2222\nSSH_LISTEN_PORT = 2222' /etc/gitea/app.ini
sudo systemctl restart gitea
ss -tlnp | grep -E ':3000|:2222'      # expect BOTH listening
```
(If `sed` didn't land the lines cleanly, just edit `/etc/gitea/app.ini` so the `[server]` block contains
`START_SSH_SERVER = true`, `SSH_DOMAIN = 10.12.30.13`, `SSH_PORT = 2222`, `SSH_LISTEN_PORT = 2222`, then
`sudo systemctl restart gitea`.)

Clone URL over SSH becomes: `ssh://git@10.12.30.13:2222/<user>/<repo>.git`

---

## Part 2 — GHOSTS Linux agent on dev-1 / dev-2
The `gaky.ludus_ghosts_agent` role already targets these boxes. Check first (on the dev box):
```bash
systemctl status ghosts 2>/dev/null | head -5
```
- **Running** → it's registered; confirm in the GHOSTS UI (`http://10.12.70.10:4200` → Machines).
- **Missing / dead** → re-deploy the role from your **Mac** (targeted, fast):
  ```bash
  cd ~/Documents/GAKY
  ludus range deploy -t user-defined-roles --only-roles gaky.ludus_ghosts_agent --limit GK-dev-1,GK-dev-2
  ```
Verify registration:
```bash
curl -s http://10.12.70.10:5000/api/machines | python3 -c 'import sys,json;[print(m["id"],m.get("name")) for m in json.load(sys.stdin)]' | grep -i dev
```

---

## Part 3 — give each dev SSH push access to Gitea (run ON the dev box)
Run as the user that will actually do the git work — the GHOSTS user **developer** (so GHOSTS can push
non-interactively later). Use the helper script `setup-dev-gitea-ssh.sh`:
```bash
# become the developer user, then run with the box's dev identity:
sudo -u developer -H bash -c 'GU=apetrov GP='\''Vd2&Rq7zLp9c'\'' REPO=infra-scripts bash /path/to/setup-dev-gitea-ssh.sh'
```
Suggested mapping: **dev-1 → apetrov**, **dev-2 → ikacem** (any GG_Dev user works).

It generates an ed25519 key, registers it to that dev's Gitea account, creates the repo, clones over SSH,
and makes a first test push. After that, `git push` from that box needs no password (SSH key auth).

Per-user creds (from users.csv) for the `GP=` value:
`apetrov Vd2&Rq7zLp9c` · `psharma Tm6!Wb3xKn8r` · `lmoreau gaky123` · `ikacem Zk9$Ht4vRm2p` · `jberg Qn5#Lc8yWt6b`

---

## Part 4 — let GHOSTS drive the pushes (optional)
Once Part 3 is done (key cached, push works non-interactively), a GHOSTS `Command` handler can run
`cd ~/infra-scripts && date >> activity.log && git commit -am x && git push` on a loop — see
`dev-workstations-runbook.md` Part C for the timeline + the `/api/machineupdates` POST.

## Dataset note
SSH pushes to Gitea + the AD-synced dev accounts mean a cracked dev credential in SANDGROUSE also yields
**source-code access/theft** — a realistic follow-on objective with its own git/SSH telemetry.
