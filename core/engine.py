"""
project_decomposer/core/engine.py
──────────────────────────────────
Recursive decomposition engine.

Algorithm
─────────
Given a project with N initial steps and parameters (X, Y, Z):

  Round 0: Generate N root steps (Planner Agent)
  Round r:
    1. Score every leaf step → importance_raw ∈ [0,1]
    2. Flag top X% by importance_raw → is_flagged = 1
    3. For each flagged step:
         if step.split_count < max_depth AND children < Z_min:
             split into Y child steps
    4. Repeat until no flagged step needs splitting
       OR every flagged leaf already has ≤ Z children
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Optional

from .agents import (
    PlannerAgent,
    ScorerAgent,
    SplitterAgent,
    PrompterAgent,
    ExecutorAgent,
    SubGoalAgent,
    OrchestratorAgent,
)

logger = logging.getLogger("decomposer.engine")


# ─────────────────────────────────────────────────────────────────
# Data classes
# ─────────────────────────────────────────────────────────────────

@dataclass
class DecomposerConfig:
    """Tuneable knobs exposed to the user (X, Y, Z)."""
    x_top_pct:   float = 0.5   # X: fraction of steps flagged for splitting
    y_split:     int   = 3     # Y: each flagged step splits into this many children
    z_min_steps: int   = 2     # Z: stop splitting when a leaf has ≤ this many sub-steps
    max_depth:   int   = 8     # hard cap on tree depth


@dataclass
class StepNode:
    id:             str
    project_id:     str
    parent_id:      Optional[str]
    depth:          int
    seq_index:      int
    title:          str
    description:    str        = ""
    importance_raw: float      = 0.0
    importance_rank: int       = 0
    is_flagged:     bool       = False
    status:         str        = "pending"
    prompt_text:    str        = ""
    ai_response:    str        = ""
    sub_goal:       str        = ""
    split_count:    int        = 0
    leaf:           bool       = False
    children:       list       = field(default_factory=list)


# ─────────────────────────────────────────────────────────────────
# Engine
# ─────────────────────────────────────────────────────────────────

class DecompositionEngine:
    """
    Main engine.  Wires together all agents and drives the
    recursive decomposition loop.
    """

    def __init__(self, db_path: str, cfg: DecomposerConfig | None = None):
        self.db_path = db_path
        self.cfg     = cfg or DecomposerConfig()
        self._conn   = self._open_db()
        self._ensure_schema()

        # Agents
        self.planner     = PlannerAgent(self._conn)
        self.scorer      = ScorerAgent(self._conn)
        self.splitter    = SplitterAgent(self._conn, self.cfg)
        self.prompter    = PrompterAgent(self._conn)
        self.executor    = ExecutorAgent(self._conn)
        self.subgoal_ag  = SubGoalAgent(self._conn)
        self.orchestrator = OrchestratorAgent(self._conn, self.cfg)

    # ── Public API ────────────────────────────────────────────────

    def create_project(self, title: str, context: str = "") -> str:
        """Initialise a new project and return its id."""
        pid = str(uuid.uuid4())
        self._conn.execute(
            """INSERT INTO projects(id, title, context,
               x_top_pct, y_split, z_min_steps, max_depth)
               VALUES (?,?,?,?,?,?,?)""",
            (pid, title, context,
             self.cfg.x_top_pct, self.cfg.y_split,
             self.cfg.z_min_steps, self.cfg.max_depth)
        )
        self._conn.commit()
        logger.info("Created project %s: %s", pid, title)
        return pid

    def run(self, project_id: str) -> dict:
        """
        Full pipeline:
          plan → score → flag → split (recursive) → sub-goals → execute
        Returns final progress stats.
        """
        t0 = time.time()
        project = self._get_project(project_id)
        logger.info("▶ Starting decomposition for project: %s", project["title"])

        # ── Phase 1: Initial plan ────────────────────────────────
        self._emit_progress("📋 Phase 1: Generating initial plan …", project_id)
        self.planner.generate_root_steps(project_id)

        # ── Phase 2: Recursive decomposition loop ───────────────
        round_n = 0
        while True:
            round_n += 1
            self._emit_progress(
                f"🔄 Round {round_n}: Scoring → Flagging → Splitting …",
                project_id
            )

            # Score all current leaves
            leaves = self._get_leaf_steps(project_id)
            if not leaves:
                break

            self.scorer.score_steps(project_id, leaves)

            # Flag top X%
            flagged = self._flag_top_pct(project_id, leaves)
            if not flagged:
                logger.info("No steps flagged — decomposition complete.")
                break

            # Split each flagged step
            any_split = False
            for step in flagged:
                if self._should_split(step):
                    self.splitter.split_step(step)
                    any_split = True

            if not any_split:
                logger.info("All flagged steps already at min granularity — done.")
                break

        # Mark remaining leaves
        self._mark_leaves(project_id)

        # ── Phase 3: Sub-goal assignment ────────────────────────
        self._emit_progress("🎯 Phase 3: Assigning sub-goals …", project_id)
        self.subgoal_ag.assign_subgoals(project_id)

        # ── Phase 4: Generate prompts ───────────────────────────
        self._emit_progress("✍️  Phase 4: Generating prompts …", project_id)
        self.prompter.generate_prompts(project_id)

        # ── Phase 5: Execute (get AI answers) ───────────────────
        self._emit_progress("🤖 Phase 5: Executing steps …", project_id)
        self.executor.execute_all(project_id)

        # ── Phase 6: Orchestrator review ────────────────────────
        self._emit_progress("🔍 Phase 6: Orchestrator quality check …", project_id)
        self.orchestrator.review(project_id)

        # ── Snapshot & stats ─────────────────────────────────────
        stats = self._get_stats(project_id)
        self._save_snapshot(project_id, f"final_round_{round_n}", stats)

        elapsed = round(time.time() - t0, 2)
        logger.info("✅ Decomposition complete in %.1fs. Stats: %s", elapsed, stats)
        return {**stats, "elapsed_s": elapsed, "rounds": round_n}

    # ── Internal helpers ─────────────────────────────────────────

    def _open_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_schema(self):
        schema_path = __file__.replace("engine.py", "../db/schema.sql")
        try:
            import os
            schema_path = os.path.join(os.path.dirname(__file__), "..", "db", "schema.sql")
            with open(schema_path) as f:
                self._conn.executescript(f.read())
            self._conn.commit()
        except FileNotFoundError:
            logger.warning("schema.sql not found; DB assumed pre-initialised.")

    def _get_project(self, pid: str) -> dict:
        row = self._conn.execute(
            "SELECT * FROM projects WHERE id=?", (pid,)
        ).fetchone()
        if not row:
            raise ValueError(f"Project {pid} not found")
        return dict(row)

    def _get_leaf_steps(self, project_id: str) -> list[dict]:
        rows = self._conn.execute(
            """SELECT * FROM steps
               WHERE project_id=? AND leaf=0
                 AND id NOT IN (SELECT DISTINCT parent_id FROM steps WHERE parent_id IS NOT NULL)
               ORDER BY depth, seq_index""",
            (project_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def _flag_top_pct(self, project_id: str, leaves: list[dict]) -> list[dict]:
        if not leaves:
            return []
        sorted_leaves = sorted(leaves, key=lambda s: s["importance_raw"], reverse=True)
        n_flag = max(1, int(len(sorted_leaves) * self.cfg.x_top_pct))
        flagged = sorted_leaves[:n_flag]

        for i, step in enumerate(sorted_leaves):
            self._conn.execute(
                "UPDATE steps SET importance_rank=?, is_flagged=? WHERE id=?",
                (i + 1, 1 if step in flagged else 0, step["id"])
            )
        self._conn.commit()
        return flagged

    def _should_split(self, step: dict) -> bool:
        """True if this step should still be split."""
        if step["depth"] >= self.cfg.max_depth:
            return False
        child_count = self._conn.execute(
            "SELECT COUNT(*) FROM steps WHERE parent_id=?", (step["id"],)
        ).fetchone()[0]
        return child_count < self.cfg.z_min_steps

    def _mark_leaves(self, project_id: str):
        """Mark every step that has no children as leaf=1."""
        self._conn.execute(
            """UPDATE steps SET leaf=1
               WHERE project_id=?
                 AND id NOT IN (
                     SELECT DISTINCT parent_id FROM steps
                     WHERE parent_id IS NOT NULL AND project_id=?
                 )""",
            (project_id, project_id)
        )
        self._conn.commit()

    def _get_stats(self, project_id: str) -> dict:
        row = self._conn.execute(
            "SELECT * FROM v_project_progress WHERE id=?", (project_id,)
        ).fetchone()
        return dict(row) if row else {}

    def _save_snapshot(self, project_id: str, label: str, stats: dict):
        tree = self._conn.execute(
            "SELECT * FROM steps WHERE project_id=? ORDER BY depth, seq_index",
            (project_id,)
        ).fetchall()
        snap_id = str(uuid.uuid4())
        self._conn.execute(
            "INSERT INTO snapshots(id, project_id, label, tree_json, stats_json) VALUES(?,?,?,?,?)",
            (snap_id, project_id, label,
             json.dumps([dict(r) for r in tree]),
             json.dumps(stats))
        )
        self._conn.commit()

    def _emit_progress(self, msg: str, project_id: str):
        """Console progress + log."""
        print(f"  {msg}")
        logger.info(msg)
