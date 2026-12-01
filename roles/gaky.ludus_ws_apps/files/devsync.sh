#!/usr/bin/env bash
# devsync.sh — realistic developer "sync my work" helper (Linux).
# Runs PLAIN git (clone/pull/commit/push) against origin, using the git credential store
# (~/.git-credentials) for auth — NO inline password, NO base64/`bash -c` wrapper. Invoked by the
# GHOSTS/n8n code activity. The file CONTENT is the model-drafted code passed as $5 (base64 UTF8)
# and written to a realistic repo-relative path $3 (e.g. api/orders/service.py). Previously this
# wrote a fixed "def run(): return True" stub and discarded the model code — $5 fixes that.
# Args: OWNER REPO PATHREL MSG [CONTENT_B64]
set -e
OWNER="$1"; REPO="$2"
PATHREL="${3:-modules/mod_$(date +%Y%m%d)_$RANDOM.py}"
MSG="${4:-Update module}"
CONTENT_B64="${5:-}"
export GIT_TERMINAL_PROMPT=0
REMOTE="http://git.gaky.eu:3000/$OWNER/$REPO.git"
DIR="$HOME/dev/$REPO"
if [ ! -d "$DIR/.git" ]; then rm -rf "$DIR"; git clone -q "$REMOTE" "$DIR"; fi
cd "$DIR"
git remote set-url origin "$REMOTE"
git pull -q --rebase origin 2>/dev/null || true
REL="${PATHREL#/}"
mkdir -p "$(dirname "$REL")"
if [ -n "$CONTENT_B64" ]; then
  printf '%s' "$CONTENT_B64" | base64 -d > "$REL"
else
  printf '# %s\n# %s\n\ndef run():\n    return True\n' "$REL" "$MSG" > "$REL"
fi
git add -A
git commit -q -m "$MSG" || true
for i in 1 2 3; do
  git pull -q --rebase origin 2>/dev/null || true
  git push -q origin HEAD && break || sleep 2
done
