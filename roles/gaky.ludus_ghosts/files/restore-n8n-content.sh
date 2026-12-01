#!/usr/bin/env bash
# restore-n8n-content.sh — reseed a FRESH ghosts-n8n with the GAKY traffic-generation content.
#
# A destroy+redeploy brings up an EMPTY n8n (workflows + data tables live only in the
# container sqlite, which the destroy wiped). This restores the committed exports:
#   - credentials    (n8n import:credentials, assigned to the personal project)
#   - workflows      (n8n import:workflow, upserts by id)
#   - data tables    (7 sqlite tables) — reloaded with the FK projectId remapped
#   - activation     (re-activate the chosen generator workflow; restart so it loads)
#
# LLM API key is NOT committed: the creds file ships a placeholder __GHOSTS_LLM_API_KEY__
# which is filled at deploy time from $GHOSTS_N8N_LLM_API_KEY (the role var
# ghosts_n8n_llm_api_key). If unset, the openAiApi cred is imported with the placeholder
# (non-functional until a key is supplied) — but the deploy does not fail.
#
# Env: CONTAINER, COMPOSE_DIR, FILES_DIR, WF_FILE, CRED_FILE, DT_FILE, ACTIVE_WF,
#      GHOSTS_N8N_LLM_API_KEY. Run as the user that owns docker (root on the range box).
set -uo pipefail

CONTAINER="${CONTAINER:-ghosts-n8n}"
COMPOSE_DIR="${COMPOSE_DIR:-/opt/ghosts/src/Ghosts.Api}"
FILES_DIR="${FILES_DIR:-$(cd "$(dirname "$0")" && pwd)}"
WF_FILE="${WF_FILE:-n8n-workflows.json}"
CRED_FILE="${CRED_FILE:-n8n-creds.json}"
DT_FILE="${DT_FILE:-n8n-data-tables.sql}"
ACTIVE_WF="${ACTIVE_WF:-Timeline v2 (Model A) + comms}"
LLM_KEY="${GHOSTS_N8N_LLM_API_KEY:-}"
SQLITE_IN_CONTAINER="/home/node/.n8n/database.sqlite"

log(){ echo "[restore-n8n] $*"; }
dc(){ docker compose -f "$COMPOSE_DIR/docker-compose.yml" "$@" 2>/dev/null || docker compose --project-directory "$COMPOSE_DIR" "$@"; }
# Keep the sqlite writable by the n8n (node, uid 1000) user. A `docker cp` back in as root
# leaves database.sqlite ROOT-owned; when n8n then starts it opens that file, needs to write
# (WAL checkpoint) on the very first query, hits SQLITE_READONLY and crash-loops — and once it
# is crash-looping `docker exec chown` can't run reliably, so the bad ownership becomes permanent
# (THIS is what silently wiped the restored workflows: n8n never stayed up for the import). Fix it
# on the HOST volume path (works whether the container is running, stopped or crash-looping);
# fall back to docker exec only if the mount can't be resolved. Always chown BEFORE starting n8n.
VOLHOST="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/home/node/.n8n"}}{{.Source}}{{end}}{{end}}' "$CONTAINER" 2>/dev/null)"
fix_db_owner(){
  if [ -n "$VOLHOST" ] && [ -d "$VOLHOST" ]; then
    chown 1000:1000 "$VOLHOST"/database.sqlite "$VOLHOST"/database.sqlite-wal "$VOLHOST"/database.sqlite-shm 2>/dev/null || true
  else
    docker exec -u root "$CONTAINER" chown node:node "$SQLITE_IN_CONTAINER" "$SQLITE_IN_CONTAINER-wal" "$SQLITE_IN_CONTAINER-shm" 2>/dev/null || true
  fi
}

command -v sqlite3 >/dev/null 2>&1 || { log "installing sqlite3"; apt-get -qq update >/dev/null 2>&1; apt-get -qq install -y sqlite3 >/dev/null 2>&1; }

# --- discover the fresh instance's personal project id (imports need --projectId, else no-op) -
get_projid(){
  local t; t="$(mktemp)"; docker cp "$CONTAINER:$SQLITE_IN_CONTAINER" "$t" 2>/dev/null
  sqlite3 "$t" "SELECT id FROM project WHERE type='personal' ORDER BY createdAt LIMIT 1;" 2>/dev/null; rm -f "$t"
}
PROJID="$(get_projid)"
[ -n "$PROJID" ] && log "personal project id: $PROJID" || log "WARN no personal project id found — imports may no-op"
PROJ_ARG=""; [ -n "$PROJID" ] && PROJ_ARG="--projectId=$PROJID"

# --- 1. data tables: remap projectId + reload into the sqlite (n8n stopped) ------------------
# This loads the 7 data_table_user_* row-storage tables (social_edges/ssh_targets/commands/...).
# CRITICAL — WAL: n8n runs sqlite in WAL mode. Editing database.sqlite while a stale -wal/-shm
# still exists means SQLite REPLAYS that old WAL over our load the next time n8n opens the DB,
# silently wiping the data-table rows (the symptom: catalog present, every table empty). So we
# operate on the REAL db on the HOST VOLUME, checkpoint+TRUNCATE the WAL and DELETE the -wal/-shm
# before loading, and do it all while n8n is stopped. (The old cp-out/modify/cp-in left the
# container's stale WAL in place -> the rows vanished on restart.)
if [ -f "$FILES_DIR/$DT_FILE" ] && [ -n "$PROJID" ]; then
  log "stopping $CONTAINER to reload data tables"
  dc stop "$CONTAINER" >/dev/null 2>&1
  OLDPID="$(grep -oE "VALUES\('[^']+','[^']+','[^']+'" "$FILES_DIR/$DT_FILE" | head -1 | sed -E "s/.*,'([^']+)'$/\1/")"
  log "remapping data-table projectId $OLDPID -> $PROJID"
  LOAD="$(mktemp)"
  sed -e 's/^INSERT INTO /INSERT OR REPLACE INTO /' -e "s/'$OLDPID'/'$PROJID'/g" "$FILES_DIR/$DT_FILE" > "$LOAD"
  if [ -n "$VOLHOST" ] && [ -d "$VOLHOST" ]; then
    sqlite3 "$VOLHOST/database.sqlite" "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null 2>&1 || true
    rm -f "$VOLHOST/database.sqlite-wal" "$VOLHOST/database.sqlite-shm"
    sqlite3 "$VOLHOST/database.sqlite" < "$LOAD" && log "data tables loaded (host volume)" || log "WARN data-table load had errors"
  else
    # Fallback (mount not resolvable): cp out, checkpoint the copy, load, cp back. Best-effort —
    # the host-volume path above is strongly preferred because it also clears the stale WAL.
    TMP="$(mktemp -d)"
    docker cp "$CONTAINER:$SQLITE_IN_CONTAINER" "$TMP/db.sqlite" 2>/dev/null
    if [ -f "$TMP/db.sqlite" ]; then
      sqlite3 "$TMP/db.sqlite" "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null 2>&1 || true
      sqlite3 "$TMP/db.sqlite" < "$LOAD" && log "data tables loaded (cp)" || log "WARN data-table load had errors"
      docker cp "$TMP/db.sqlite" "$CONTAINER:$SQLITE_IN_CONTAINER" 2>/dev/null
    fi
    rm -rf "$TMP"
  fi
  rm -f "$LOAD"
  fix_db_owner                 # chown WHILE stopped, before n8n opens the DB (prevents the crash loop)
  dc start "$CONTAINER" >/dev/null 2>&1
  fix_db_owner                 # and again after start, belt-and-braces
  for i in $(seq 1 30); do docker exec "$CONTAINER" sh -c 'wget -qO- http://localhost:5678/healthz >/dev/null 2>&1' && break; sleep 3; done
fi
fix_db_owner

# --- 2. credentials (fill the LLM key placeholder) + workflows import (upsert by id) ---------
if [ -f "$FILES_DIR/$CRED_FILE" ]; then
  CT="$(mktemp)"
  if [ -n "$LLM_KEY" ]; then
    sed "s/__GHOSTS_LLM_API_KEY__/$LLM_KEY/g" "$FILES_DIR/$CRED_FILE" > "$CT"
    log "injected LLM API key from GHOSTS_N8N_LLM_API_KEY into openAiApi credential"
  else
    cp "$FILES_DIR/$CRED_FILE" "$CT"
    log "WARN GHOSTS_N8N_LLM_API_KEY unset — openAiApi cred imported with placeholder (set the key to make the LLM work)"
  fi
  docker cp "$CT" "$CONTAINER:/tmp/creds.json"; rm -f "$CT"
  docker exec "$CONTAINER" n8n import:credentials --input=/tmp/creds.json $PROJ_ARG 2>&1 | tail -2 || log "WARN cred import failed"
  docker exec "$CONTAINER" sh -c 'rm -f /tmp/creds.json'
fi
if [ -f "$FILES_DIR/$WF_FILE" ]; then
  docker cp "$FILES_DIR/$WF_FILE" "$CONTAINER:/tmp/wf.json"
  docker exec "$CONTAINER" n8n import:workflow --input=/tmp/wf.json $PROJ_ARG 2>&1 | tail -2 || log "WARN workflow import failed"
fi

# --- 3. (re)activate the chosen generator, then restart so it loads -------------------------
WFID="$(docker exec "$CONTAINER" sh -c 'n8n export:workflow --all --output=/tmp/all.json >/dev/null 2>&1; cat /tmp/all.json' 2>/dev/null | python3 -c "import sys,json
try:
  d=json.load(sys.stdin); d=d if isinstance(d,list) else d.get('data',d)
  print(next((w['id'] for w in d if w.get('name')=='$ACTIVE_WF'),''))
except Exception: print('')" 2>/dev/null)"
if [ -n "$WFID" ]; then
  docker exec "$CONTAINER" n8n update:workflow --id="$WFID" --active=true 2>&1 | tail -1 && log "activated '$ACTIVE_WF' (id $WFID)"
  dc restart "$CONTAINER" >/dev/null 2>&1   # active workflows only load at n8n start
  for i in $(seq 1 30); do docker exec "$CONTAINER" sh -c 'wget -qO- http://localhost:5678/healthz >/dev/null 2>&1' && break; sleep 3; done
else
  log "WARN could not find workflow id for '$ACTIVE_WF' to activate"
fi
log "done."
