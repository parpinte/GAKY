-- GAKY relationship-driven background-traffic generator
-- State schema, created inside the GHOSTS Postgres DB (ghosts-postgres on 10.12.100.10),
-- kept in a SEPARATE `gaky` schema so it never collides with GHOSTS' own tables.
-- Idempotent: safe to re-run.
--
--   run          - one row per experiment run (provenance + seed)
--   identity     - a persona = an AD user mapped to a GHOSTS machine
--   relationship - directed, typed, weighted AD-derived edges
--   intent       - a multi-step task that unrolls into ordered actions
--   obligation   - a deferred two-party reaction owed by a counterparty
--   interaction  - the logical two-party event (1 row) behind N ledger rows
--   ledger_action- one physical dispatched timeline; pending -> confirmed/void
--   content_cache- generate-once LLM prose, replayed byte-identical on re-runs

CREATE SCHEMA IF NOT EXISTS gaky;
SET search_path TO gaky, public;

-- ---------------------------------------------------------------------------
-- run: provenance. Everything reproducible keys off run.seed.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gaky.run (
    run_id        uuid PRIMARY KEY,
    seed          bigint      NOT NULL,
    ad_snapshot   text        NOT NULL,          -- hash of the AD/roster export used
    config_hash   text        NOT NULL,          -- hash of mix ratios / rates / caps
    workflow_sha  text        NOT NULL,          -- n8n workflow export version
    model_id      text        NOT NULL,          -- ollama model + quant
    graph_drift   boolean     NOT NULL DEFAULT false,  -- false = static canonical graph
    started_utc   timestamptz NOT NULL DEFAULT now(),
    ended_utc     timestamptz,
    notes         text
);

-- ---------------------------------------------------------------------------
-- identity: one persona. Natural key = sAMAccountName. machine_id links to a
-- GHOSTS machines.id (resolved once via GET /api/machines on currentUsername).
-- department/title/manager derived from AD memberOf + roster description, since
-- live AD leaves the manager/department/title attributes unpopulated.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gaky.identity (
    sam            text PRIMARY KEY,
    domain         text NOT NULL,               -- gaky.lab | mfg.gaky.lab | mobilia.lab
    upn            text,
    display_name   text,
    department     text,                         -- derived (group/OU)
    title          text,                         -- from roster description
    seniority      smallint NOT NULL DEFAULT 0,  -- derived rank 0..N (exec high)
    manager_sam    text REFERENCES gaky.identity(sam) DEFERRABLE INITIALLY DEFERRED,
    ad_groups      text[] NOT NULL DEFAULT '{}', -- authoritative memberOf (GG_* etc.)
    machine_id     uuid,                          -- GHOSTS machines.id (nullable: machine-less recipient)
    machine_name   text,
    current_username text,                        -- GHOSTS machines.currentUsername (join key)
    is_persona     boolean NOT NULL DEFAULT true, -- false = address-only recipient (no agent/machine)
    latency_dist   jsonb NOT NULL DEFAULT '{}',   -- response-latency params (role-conditioned)
    activity_curve jsonb NOT NULL DEFAULT '{}',   -- hour-of-day intensity + idle weights
    daily_budget   int  NOT NULL DEFAULT 200,
    next_action_at timestamptz,                    -- the DUE-QUEUE key
    seed           bigint NOT NULL DEFAULT 0       -- per-identity RNG substream
);
CREATE INDEX IF NOT EXISTS idx_identity_due       ON gaky.identity (next_action_at) WHERE is_persona;
CREATE INDEX IF NOT EXISTS idx_identity_current_un ON gaky.identity (lower(current_username));
CREATE INDEX IF NOT EXISTS idx_identity_dept       ON gaky.identity (department);

-- ---------------------------------------------------------------------------
-- relationship: directed typed edges. base_weight is immutable (AD + seed);
-- dyn_delta starts 0 each run and only moves when graph_drift is enabled.
-- Selection weight = base_weight + dyn_delta, scaled by recency at query time.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gaky.relationship (
    src_sam  text NOT NULL REFERENCES gaky.identity(sam) ON DELETE CASCADE,
    dst_sam  text NOT NULL REFERENCES gaky.identity(sam) ON DELETE CASCADE,
    rel_type text NOT NULL,                        -- reports_to|manages|same_dept|shared_group|peer|cross_site
    base_weight  real NOT NULL,
    dyn_delta    real NOT NULL DEFAULT 0,
    last_interaction_at timestamptz,
    interaction_count   int  NOT NULL DEFAULT 0,
    PRIMARY KEY (src_sam, dst_sam, rel_type)
);
CREATE INDEX IF NOT EXISTS idx_rel_src ON gaky.relationship (src_sam);

-- ---------------------------------------------------------------------------
-- intent: an assigned multi-step task. steps is an ordered jsonb array of
-- {handler, arg_template, needs_prose, implies_reaction}. Unrolled over ticks.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gaky.intent (
    intent_id        uuid PRIMARY KEY,
    run_id           uuid REFERENCES gaky.run(run_id) ON DELETE CASCADE,
    owner_sam        text NOT NULL REFERENCES gaky.identity(sam) ON DELETE CASCADE,
    intent_class     text NOT NULL,                -- email_thread|work_ticket|answer_mail|browse|code|...
    template_id      text NOT NULL,
    thread_id        uuid,                          -- set for relational/threaded intents
    counterparty_sam text REFERENCES gaky.identity(sam),   -- null for solitary
    steps            jsonb NOT NULL,
    next_step_idx    int  NOT NULL DEFAULT 0,
    state            text NOT NULL DEFAULT 'active',-- active|done|abandoned
    created_utc      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_intent_owner_active ON gaky.intent (owner_sam) WHERE state = 'active';

-- ---------------------------------------------------------------------------
-- obligation: a deferred reaction owed by `owner_sam` (=B) because of a cause
-- action (=A's send). Fires on B's own due tick; expires (voids) if not serviced.
-- depth + cascade guard keep threads a subcritical branching process (m < 1).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gaky.obligation (
    obligation_id     uuid PRIMARY KEY,
    run_id            uuid REFERENCES gaky.run(run_id) ON DELETE CASCADE,
    cause_action_uuid uuid NOT NULL,
    thread_id         uuid,
    depth             int  NOT NULL DEFAULT 0,
    owner_sam         text NOT NULL REFERENCES gaky.identity(sam) ON DELETE CASCADE,   -- B
    obl_type          text NOT NULL,               -- read|reply|open_attachment
    due_at            timestamptz NOT NULL,
    expires_at        timestamptz NOT NULL,
    state             text NOT NULL DEFAULT 'pending'  -- pending|serviced|expired|voided
);
CREATE INDEX IF NOT EXISTS idx_obl_owner_due ON gaky.obligation (owner_sam, due_at) WHERE state = 'pending';

-- ---------------------------------------------------------------------------
-- interaction: the logical two-party event. One row; N ledger_action rows hang
-- off it (A's send, B's read/reply). Shared correlation_token is the join key.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gaky.interaction (
    interaction_id    uuid PRIMARY KEY,
    run_id            uuid REFERENCES gaky.run(run_id) ON DELETE CASCADE,
    kind              text NOT NULL,               -- email|chat|share_access|meeting
    a_sam             text REFERENCES gaky.identity(sam),
    b_sam             text REFERENCES gaky.identity(sam),
    thread_id         uuid,
    correlation_token text NOT NULL,
    created_utc       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_interaction_token ON gaky.interaction (correlation_token);

-- ---------------------------------------------------------------------------
-- ledger_action: one physical dispatched timeline on one machine. This is the
-- pending-then-confirm ground-truth ledger (decision #8). channel separates the
-- data plane from the excluded GHOSTS control plane.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gaky.ledger_action (
    action_uuid       uuid PRIMARY KEY,
    run_id            uuid REFERENCES gaky.run(run_id) ON DELETE CASCADE,
    interaction_id    uuid REFERENCES gaky.interaction(interaction_id),  -- null for solitary
    intent_id         uuid REFERENCES gaky.intent(intent_id),
    owner_sam         text NOT NULL REFERENCES gaky.identity(sam),
    machine_id        uuid NOT NULL,
    handler           text NOT NULL,               -- Command|BrowserFirefox|Outlook|Word|Excel|...
    command           text,
    command_arg       text,
    correlation_token text NOT NULL,               -- embedded in-band (subject/filename/url/arg)
    ghosts_timeline_id uuid,                        -- Update.Id we POSTed
    dispatched_utc    timestamptz NOT NULL DEFAULT now(),
    state             text NOT NULL DEFAULT 'pending',  -- pending|benign_confirmed|voided|fallback_template
    confirmed_utc     timestamptz,
    confirm_source    text,                          -- history_timeline row id / hash
    channel           text NOT NULL DEFAULT 'data',  -- data | control (control = excluded stratum)
    gt_summary        text,                          -- LLM ground-truth annotation (cached; never telemetry)
    gt_summary_seed   bigint,
    seed              bigint NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_ledger_pending ON gaky.ledger_action (dispatched_utc) WHERE state = 'pending';
CREATE INDEX IF NOT EXISTS idx_ledger_token   ON gaky.ledger_action (correlation_token);
CREATE INDEX IF NOT EXISTS idx_ledger_machine ON gaky.ledger_action (machine_id, dispatched_utc);

-- ---------------------------------------------------------------------------
-- content_cache: generate-once LLM output, keyed by action. Re-runs REPLAY the
-- bytes (Q1 = bytes-identical) rather than regenerating; is_fallback flags the
-- template path when the LLM missed its time budget.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gaky.content_cache (
    action_uuid   uuid PRIMARY KEY REFERENCES gaky.ledger_action(action_uuid) ON DELETE CASCADE,
    prompt_hash   text NOT NULL,
    model_id      text NOT NULL,
    body_text     text NOT NULL,
    is_fallback   boolean NOT NULL DEFAULT false,
    generated_utc timestamptz NOT NULL DEFAULT now()
);
