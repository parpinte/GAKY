# Dev Ubuntu workstations — git + Gitea + GHOSTS activity

Applies to **GK-dev-1 (10.12.30.11)** and **GK-dev-2 (10.12.30.12)** (Ubuntu 24.04 desktops, AD-joined,
GHOSTS Universal client). Gitea = `http://10.12.30.13:3000`, GHOSTS API = `http://10.12.70.10:5000`.

Run Part A on each dev box; Parts B/C wire in GHOSTS.

---

## Part A — install git + link to Gitea
On the dev box, as the developer/AD user (SSH in or on the desktop):
```bash
sudo apt-get update && sudo apt-get install -y git

# identify as a dev (example: apetrov on dev-1, ikacem on dev-2 — pick per box)
git config --global user.name  "Alex Petrov"
git config --global user.email "apetrov@gaky.eu"
git config --global credential.helper store    # cache creds so pushes are non-interactive (lab)
```

**Auth to Gitea with a token (avoids URL-encoding the AD password's `& $ #`):**
1. In Gitea (logged in as that dev) → **Settings → Applications → Generate New Token** (scope: repo).
2. Use the token as the password. First create a repo in Gitea (as the dev), then on the box:
```bash
# create a repo 'infra-scripts' in the Gitea UI under this dev first, then:
git clone http://apetrov:<TOKEN>@10.12.30.13:3000/apetrov/infra-scripts.git
cd infra-scripts
echo "# infra scripts" > README.md
git add README.md && git commit -m "init" && git push
```
The token is cached (`~/.git-credentials`), so future clones/pulls/pushes need no password — which is what lets GHOSTS drive git non-interactively (Part C).

---

## Part B — GHOSTS Linux (Universal) client
The `gaky.ludus_ghosts_agent` role already targets dev-1/dev-2. First just check it's running:
```bash
systemctl status ghosts 2>/dev/null | head -5
ls -la /opt/ghosts* ~/ghosts 2>/dev/null
```
- **Running + registered** → it shows in the GHOSTS UI (`http://10.12.70.10:4200` → Machines). Nothing to do.
- **Missing / not registered** → re-deploy the role from your **Mac** (fast, targeted):
  ```bash
  cd ~/Documents/GAKY
  ludus range deploy -t user-defined-roles --only-roles gaky.ludus_ghosts_agent --limit GK-dev-1,GK-dev-2
  ```
  (The role installs .NET 9 + the Universal client + geckodriver and registers to the API.)

Confirm registration:
```bash
curl -s http://10.12.70.10:5000/api/machines | python3 -m json.tool | grep -i -E 'dev-1|dev-2|hostName'
```

---

## Part C — drive the dev boxes' activity via GHOSTS
Push a timeline so the dev boxes generate realistic activity: **git** work against Gitea (clone/pull/commit/push)
+ **browsing** internal sites. On the Linux Universal client, use the `Command` handler (shell) for git/curl and
`BrowserFirefox` for browsing (Firefox+geckodriver are installed by the agent role).

1. Get the machine's GUID:
```bash
curl -s http://10.12.70.10:5000/api/machines | python3 -c 'import sys,json;[print(m["id"],m.get("name")) for m in json.load(sys.stdin)]'
```
2. Save a timeline (edit the repo path/user per box) and POST it:
```bash
MID=<machine-guid>
cat > /tmp/dev-timeline.json <<'JSON'
{
  "Status": "Run",
  "TimeLineHandlers": [
    {
      "HandlerType": "Command",
      "Initial": "",
      "UtcTimeOn": "06:00:00", "UtcTimeOff": "16:00:00",
      "Loop": true,
      "TimeLineEvents": [
        { "Command": "cd ~/infra-scripts && git pull",                         "CommandArgs": [], "DelayAfter": 180000, "DelayBefore": 0 },
        { "Command": "cd ~/infra-scripts && date >> notes.txt && git add -A && git commit -m 'update notes' && git push", "CommandArgs": [], "DelayAfter": 300000, "DelayBefore": 60000 },
        { "Command": "curl -s http://10.12.30.13:3000/ -o /dev/null",           "CommandArgs": [], "DelayAfter": 120000, "DelayBefore": 0 }
      ]
    },
    {
      "HandlerType": "BrowserFirefox",
      "Initial": "http://10.12.30.13:3000",
      "UtcTimeOn": "06:00:00", "UtcTimeOff": "16:00:00",
      "Loop": true,
      "TimeLineEvents": [
        { "Command": "random", "CommandArgs": [
            "http://10.12.30.13:3000", "https://web.gaky.eu", "http://mail.gaky.eu", "https://www.google.com" ],
          "DelayAfter": 240000, "DelayBefore": 0 }
      ]
    }
  ]
}
JSON

curl -s -X POST http://10.12.70.10:5000/api/machineupdates \
  -H 'Content-Type: application/json' \
  -d "{\"machineId\":\"$MID\",\"type\":\"Timeline\",\"status\":\"Active\",\"update\":$(cat /tmp/dev-timeline.json)}"
```
Repeat for dev-2 with its GUID (and its dev user's repo). Verify in the GHOSTS UI that the machine's timeline
shows Active and `history_timeline` grows; on the box, `git log` shows the automated commits and Firefox opens.

> Prereqs for Part C to actually run: the git token must be cached (Part A) so `git push` is non-interactive,
> and the Universal client must be running as a user with a display/session for the browser handler.
