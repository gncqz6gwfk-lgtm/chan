-- ============================================================
-- Project Decomposer - SQLite Schema
-- Core database for recursive task decomposition engine
-- ============================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ────────────────────────────────────────────────
-- 1. Projects: Top-level goal container
-- ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,              -- UUID
    title       TEXT NOT NULL,                 -- Top-level goal
    context     TEXT,                          -- User-provided known info / resources
    status      TEXT DEFAULT 'active'          -- active | paused | completed | archived
                CHECK(status IN ('active','paused','completed','archived')),
    -- Decomposition control parameters
    x_top_pct   REAL DEFAULT 0.5,             -- X: top Z% steps get subdivided (0.0–1.0)
    y_split     INTEGER DEFAULT 3,             -- Y: each important step splits into Y parts
    z_min_steps INTEGER DEFAULT 2,             -- Z: recursion stops when leaf has ≤ Z steps
    max_depth   INTEGER DEFAULT 8,             -- Safety cap on recursion depth
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

-- ────────────────────────────────────────────────
-- 2. Steps: Recursive task tree nodes
-- ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS steps (
    id              TEXT PRIMARY KEY,           -- UUID
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    parent_id       TEXT REFERENCES steps(id) ON DELETE CASCADE,  -- NULL = root step
    depth           INTEGER NOT NULL DEFAULT 0, -- Tree depth (0 = root)
    seq_index       INTEGER NOT NULL DEFAULT 0, -- Sibling order
    title           TEXT NOT NULL,              -- Step name
    description     TEXT,                       -- Expanded description
    -- Importance scoring
    importance_raw  REAL DEFAULT 0.0,           -- Raw importance (0.0–1.0) from scoring agent
    importance_rank INTEGER,                    -- Rank among siblings (1 = most important)
    is_flagged      INTEGER DEFAULT 0,          -- 1 if in top X% → scheduled for split
    -- Execution state
    status          TEXT DEFAULT 'pending'
                    CHECK(status IN ('pending','generating','done','skipped')),
    -- AI-generated content
    prompt_text     TEXT,                       -- Auto-generated prompt for this step
    ai_response     TEXT,                       -- AI answer for this step
    sub_goal        TEXT,                       -- Sub-goal assigned by SubGoal Agent
    -- Decomposition metadata
    split_count     INTEGER DEFAULT 0,          -- How many times this step was split
    leaf             INTEGER DEFAULT 0,         -- 1 if terminal (no further splitting)
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);

-- ────────────────────────────────────────────────
-- 3. Agents: Agent activity log
-- ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS agent_runs (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    step_id     TEXT REFERENCES steps(id) ON DELETE SET NULL,
    agent_type  TEXT NOT NULL
                CHECK(agent_type IN ('scorer','splitter','prompter','executor','subgoal','orchestrator')),
    input       TEXT,
    output      TEXT,
    tokens_used INTEGER DEFAULT 0,
    duration_ms INTEGER DEFAULT 0,
    status      TEXT DEFAULT 'ok' CHECK(status IN ('ok','error','skipped')),
    error_msg   TEXT,
    ran_at      TEXT DEFAULT (datetime('now'))
);

-- ────────────────────────────────────────────────
-- 4. Snapshots: Point-in-time project state
-- ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS snapshots (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    label       TEXT,                           -- e.g. "after_round_2"
    tree_json   TEXT NOT NULL,                  -- Full serialised step tree
    stats_json  TEXT,                           -- Progress stats at this point
    created_at  TEXT DEFAULT (datetime('now'))
);

-- ────────────────────────────────────────────────
-- 5. Config: Runtime key-value store
-- ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS config (
    key     TEXT PRIMARY KEY,
    value   TEXT NOT NULL,
    updated TEXT DEFAULT (datetime('now'))
);

INSERT OR IGNORE INTO config VALUES ('version', '1.0.0', datetime('now'));
INSERT OR IGNORE INTO config VALUES ('default_model', 'gpt-4o', datetime('now'));
INSERT OR IGNORE INTO config VALUES ('default_x_top_pct', '0.5', datetime('now'));
INSERT OR IGNORE INTO config VALUES ('default_y_split', '3', datetime('now'));
INSERT OR IGNORE INTO config VALUES ('default_z_min_steps', '2', datetime('now'));

-- ────────────────────────────────────────────────
-- Indexes for query performance
-- ────────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_steps_project   ON steps(project_id);
CREATE INDEX IF NOT EXISTS idx_steps_parent    ON steps(parent_id);
CREATE INDEX IF NOT EXISTS idx_steps_depth     ON steps(depth);
CREATE INDEX IF NOT EXISTS idx_steps_flagged   ON steps(is_flagged);
CREATE INDEX IF NOT EXISTS idx_steps_status    ON steps(status);
CREATE INDEX IF NOT EXISTS idx_agent_runs_proj ON agent_runs(project_id);
CREATE INDEX IF NOT EXISTS idx_agent_runs_step ON agent_runs(step_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_proj  ON snapshots(project_id);

-- ────────────────────────────────────────────────
-- Triggers: auto-update updated_at
-- ────────────────────────────────────────────────
CREATE TRIGGER IF NOT EXISTS trg_projects_updated
    AFTER UPDATE ON projects
    BEGIN UPDATE projects SET updated_at = datetime('now') WHERE id = NEW.id; END;

CREATE TRIGGER IF NOT EXISTS trg_steps_updated
    AFTER UPDATE ON steps
    BEGIN UPDATE steps SET updated_at = datetime('now') WHERE id = NEW.id; END;

-- ────────────────────────────────────────────────
-- Views: Convenience queries
-- ────────────────────────────────────────────────

-- All leaf steps (terminal, not split further)
CREATE VIEW IF NOT EXISTS v_leaf_steps AS
    SELECT s.*, p.title AS project_title
    FROM steps s
    JOIN projects p ON s.project_id = p.id
    WHERE s.leaf = 1;

-- Progress summary per project
CREATE VIEW IF NOT EXISTS v_project_progress AS
    SELECT
        p.id,
        p.title,
        COUNT(s.id)                                    AS total_steps,
        SUM(CASE WHEN s.status = 'done'    THEN 1 ELSE 0 END) AS done_steps,
        SUM(CASE WHEN s.status = 'pending' THEN 1 ELSE 0 END) AS pending_steps,
        SUM(CASE WHEN s.leaf = 1           THEN 1 ELSE 0 END) AS leaf_steps,
        MAX(s.depth)                                   AS max_depth,
        ROUND(100.0 * SUM(CASE WHEN s.status='done' THEN 1 ELSE 0 END) / MAX(COUNT(s.id), 1), 1) AS pct_done
    FROM projects p
    LEFT JOIN steps s ON s.project_id = p.id
    GROUP BY p.id;

-- Flagged (high-importance) steps pending split
CREATE VIEW IF NOT EXISTS v_pending_splits AS
    SELECT s.*, p.title AS project_title
    FROM steps s
    JOIN projects p ON s.project_id = p.id
    WHERE s.is_flagged = 1 AND s.leaf = 0
    ORDER BY s.importance_raw DESC;
