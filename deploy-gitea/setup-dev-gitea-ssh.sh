#!/usr/bin/env bash
# ============================================================================
# Run ON a dev Ubuntu box, as the user that will do git (recommended: developer).
# Sets up an SSH key, registers it to the dev's Gitea account, creates a repo,
# and clones + test-pushes over SSH (Gitea built-in SSH on :2222).
#
# Usage (as the developer user):
#   GU=apetrov GP='Vd2&Rq7zLp9c' REPO=infra-scripts bash setup-dev-gitea-ssh.sh
#   (GU = Gitea username, GP = that user's password, REPO = repo to use)
# ============================================================================
set -uo pipefail

GITEA_HTTP="http://10.12.60.13:3000"
SSH_HOST="10.12.60.13"
SSH_PORT="2222"
: "${GU:?set GU=<gitea-username>}"
: "${GP:?set GP=<gitea-password>}"
REPO="${REPO:-infra-scripts}"

command -v git >/dev/null || { sudo apt-get update && sudo apt-get install -y git openssh-client; }

# 1) SSH key for this user (idempotent)
mkdir -p ~/.ssh && chmod 700 ~/.ssh
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -C "$GU@gaky.eu" -f ~/.ssh/id_ed25519 -N ""
PUB="$(cat ~/.ssh/id_ed25519.pub)"

# 2) register the public key on the dev's Gitea account
curl -s -u "$GU:$GP" -X POST "$GITEA_HTTP/api/v1/user/keys" \
  -H 'Content-Type: application/json' \
  -d "{\"title\":\"$(hostname)-$USER\",\"key\":\"$PUB\"}" >/dev/null && echo "  + SSH key registered"

# 3) create the repo (auto_init so it can be cloned; ignore 'already exists')
curl -s -u "$GU:$GP" -X POST "$GITEA_HTTP/api/v1/user/repos" \
  -H 'Content-Type: application/json' \
  -d "{\"name\":\"$REPO\",\"private\":false,\"auto_init\":true}" >/dev/null && echo "  + repo $GU/$REPO ready"

# 4) trust the Gitea SSH host key + set git identity
ssh-keyscan -p "$SSH_PORT" "$SSH_HOST" >> ~/.ssh/known_hosts 2>/dev/null
sort -u -o ~/.ssh/known_hosts ~/.ssh/known_hosts
git config --global user.name  "$GU"
git config --global user.email "$GU@gaky.eu"

# 5) clone over SSH + a test commit/push (proves key auth works, no password prompt)
cd ~
[ -d "$REPO" ] || git clone "ssh://git@$SSH_HOST:$SSH_PORT/$GU/$REPO.git"
cd "$REPO"
date >> activity.log
git add -A
git commit -m "dev activity $(date +%F_%T)" >/dev/null 2>&1 || true
git push
echo "OK: $GU pushed to $GU/$REPO over SSH (git@$SSH_HOST:$SSH_PORT)"
