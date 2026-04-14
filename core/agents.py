"""
project_decomposer/core/agents.py
──────────────────────────────────
All LLM-powered agents live here.
Each agent is a thin wrapper around an LLM call with a
well-crafted system prompt defining its role.
"""

from __future__ import annotations
import json
import logging
import sqlite3
import time
import uuid
from typing import Any

logger = logging.getLogger("decomposer.agents")

# ─────────────────────────────────────────────────────────────────
# LLM abstraction – swap provider here
# ─────────────────────────────────────────────────────────────────

def llm(messages: list[dict], model: str = "gpt-4o") -> str:
    """
    Call your preferred LLM.
    Defaults to OpenAI; swap for Claude / Ollama / vLLM as needed.
    """
    try:
        import openai
        client = openai.OpenAI()
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.3,
        )
        return resp.choices[0].message.content or ""
    except Exception as exc:
        logger.error("LLM call failed: %s", exc)
        raise


SYSTEM_PROMPTS = {

    "planner": """You are the Planner Agent for the Project Decomposer system.
Your job: given a PROJECT GOAL and USER CONTEXT, generate an ordered list of N
top-level steps that together accomplish the goal.

Rules:
• Return ONLY a valid JSON array of step objects.
• Each step must have: "title" (short phrase ≤ 20 chars) and "description" (1–2 sentences).
• N should be between 5 and 12 — enough to cover the full scope without being exhaustive.
• Every step must be achievable, concrete, and ordered from prerequisite → completion.
• Do NOT assign importance scores here — that is the Scorer's job.

Output format:
[
  {"title": "...", "description": "..."},
  ...
]
""",

    "scorer": """You are the Scorer Agent for the Project Decomposer system.
Your job: evaluate each STEP's importance relative to the PROJECT GOAL and
return a normalised importance score ∈ [0.0, 1.0].

Scoring rubric:
• 0.9–1.0: Critical path — the project cannot succeed without this.
• 0.7–0.9:  High-value — significant impact on goal achievement.
• 0.5–0.7:  Medium  — useful but not blocking.
• 0.3–0.5:  Low    — filler; can be done late or skipped.
• 0.0–0.3:  Noise  — unnecessary for this goal.

Context:
- PROJECT GOAL: {project_goal}
- USER CONTEXT: {context}
- STEPS TO SCORE: {steps_json}

Return ONLY a valid JSON array (one entry per step, same order):
[
  {{"id": "step-uuid-1", "importance_raw": 0.85, "reasoning": "..."}},
  {{"id": "step-uuid-2", "importance_raw": 0.42, "reasoning": "..."}},
  ...
]
""",

    "splitter": """You are the Splitter Agent for the Project Decomposer system.
Your job: take a HIGH-IMPORTANCE step and split it into Y concrete sub-steps.

Rules:
• Return ONLY a valid JSON array of sub-step objects.
• Each sub-step must have: "title" (≤ 20 chars) and "description" (1 sentence).
• The Y value for this project is {y_split} — produce exactly Y sub-steps.
• Sub-steps should be ordered as a logical sequence (first → last).
• Each sub-step must be actionable and independently verifiable.

Output format:
[
  {{"title": "...", "description": "..."}},
  ...
]
""",

    "prompter": """You are the Prompter Agent for the Project Decomposer system.
Your job: write a precise AI prompt for each LEAF STEP so that any capable AI
can execute that step autonomously.

Context:
- PROJECT GOAL: {project_goal}
- USER CONTEXT: {context}
- STEP TITLE: {step_title}
- STEP DESCRIPTION: {step_description}
- STEP DEPTH: {depth} (deeper = more granular)

Rules:
• The prompt should tell the AI exactly WHAT to do and WHAT OUTPUT FORMAT to return.
• Reference the top-level goal so the AI keeps alignment.
• If the step needs data from a previous step, mention it.
• Aim for prompts of 3–8 sentences; be precise, not verbose.

Output: ONLY the prompt text (no JSON, no markdown code fences).
""",

    "executor": """You are the Executor Agent for the Project Decomposer system.
Your job: answer a leaf-step prompt as a knowledgeable expert would.

Context:
- PROJECT GOAL: {project_goal}
- STEP PROMPT: {prompt}

Answer the prompt directly and thoroughly. Be concrete, actionable, and aligned
with the project goal. Return plain text (markdown is fine for formatting).
""",

    "subgoal": """You are the Sub-Goal Agent for the Project Decomposer system.
Your job: for each LEAF STEP, define a sub-goal statement that, when combined
with all other sub-goals, maximally serves the PROJECT GOAL.

Context:
- PROJECT GOAL: {project_goal}
- ALL LEAF STEPS: {steps_json}

Rules:
• Each sub-goal must be a single, crisp sentence that states WHAT success looks like.
• Sub-goals must be non-redundant (no two sub-goals should overlap significantly).
• The set of all sub-goals should provide full coverage of the project goal.
• Prioritise the most impactful sub-goals first.

Return ONLY a valid JSON array:
[
  {{"step_id": "uuid-1", "sub_goal": "..."}},
  ...
]
""",

    "orchestrator": """You are the Orchestrator Agent for the Project Decomposer system.
Your job: review the full decomposition and give:
1. A coverage score (0–100%) — how well do the leaf steps cover the project goal?
2. A coherence score (0–100%) — how logical is the step hierarchy?
3. Any missing steps or logical gaps.
4. Suggested fixes (if any).

Context:
- PROJECT GOAL: {project_goal}
- FULL STEP TREE (JSON): {tree_json}

Return ONLY a valid JSON object:
{{
  "coverage_score": 85,
  "coherence_score": 92,
  "gaps": ["..."],
  "suggestions": ["..."]
}}
""",

    "star_optimiser": """You are a GitHub Open-Source Star Magnet agent.
Your job: critique and improve a README so it earns maximum GitHub stars.

Score the README on:
1. Hook (title + one-liner): Does it immediately convey value?
2. Demo (screenshot / GIF / video): Can users see it working in 5 seconds?
3. Quickstart (copy-pasteable): Can a new user run it in under 2 minutes?
4. Differentiation: Why is this better than alternatives?
5. Community signals: Contributing guide, changelog, badge bar, star-count social proof?

Context:
- TOOL NAME: {tool_name}
- TOOL DESCRIPTION: {description}
- CURRENT README: {readme_content}

Return ONLY a valid JSON object:
{{
  "hook_score": 7,
  "demo_score": 5,
  "quickstart_score": 8,
  "diff_score": 6,
  "community_score": 4,
  "total_stars_estimate": "200–500 / 500–2000 / 2000+",
  "top_3_improvements": ["...", "...", "..."],
  "recommended_badges": ["...", "..."],
  "recommended_sections": ["...", "..."]
}}
""",
}


# ─────────────────────────────────────────────────────────────────
# Base agent
# ─────────────────────────────────────────────────────────────────

class Agent:
    SYSTEM_PROMPT: str = ""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def _run(self, user_msg: str, model: str = "gpt-4o") -> str:
        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {"role": "user",   "content": user_msg},
        ]
        t0 = time.time()
        result = llm(messages, model=model)
        elapsed = int((time.time() - t0) * 1000)
        logger.debug("Agent %s took %dms", self.__class__.__name__, elapsed)
        return result

    def _log(self, project_id: str, step_id: str | None,
             agent_type: str, inp: str, out: str,
             tokens: int = 0, duration_ms: int = 0,
             status: str = "ok", error: str = ""):
        self.conn.execute(
            """INSERT INTO agent_runs
               (id, project_id, step_id, agent_type, input, output,
                tokens_used, duration_ms, status, error_msg)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (str(uuid.uuid4()), project_id, step_id, agent_type,
             inp, out, tokens, duration_ms, status, error)
        )
        self.conn.commit()


# ─────────────────────────────────────────────────────────────────
# Agent implementations
# ─────────────────────────────────────────────────────────────────

class PlannerAgent(Agent):
    """Generate the initial N-step plan from a project goal."""

    SYSTEM_PROMPT = SYSTEM_PROMPTS["planner"]

    def generate_root_steps(self, project_id: str):
        proj = self._get_project(project_id)
        prompt = (
            f"PROJECT GOAL: {proj['title']}\n"
            f"USER CONTEXT: {proj['context'] or 'No additional context provided.'}"
        )
        raw = self._run(prompt)

        try:
            steps = json.loads(raw)
        except json.JSONDecodeError:
            logger.error("Planner returned invalid JSON: %s", raw[:200])
            steps = []

        for i, s in enumerate(steps):
            self.conn.execute(
                """INSERT INTO steps
                   (id, project_id, depth, seq_index, title, description)
                   VALUES (?,?,?,?,?,?)""",
                (str(uuid.uuid4()), project_id, 0, i,
                 s.get("title", ""), s.get("description", ""))
            )
        self.conn.commit()
        logger.info("PlannerAgent created %d root steps for project %s", len(steps), project_id)
        self._log(project_id, None, "planner", prompt, raw)

    def _get_project(self, pid):
        return dict(self.conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())


class ScorerAgent(Agent):
    """Score importance of leaf steps."""

    SYSTEM_PROMPT = SYSTEM_PROMPTS["scorer"]

    def score_steps(self, project_id: str, leaves: list[dict]):
        proj = self._get_project(project_id)
        steps_json = json.dumps([
            {"id": s["id"], "title": s["title"], "description": s["description"]}
            for s in leaves
        ], ensure_ascii=False)

        prompt = SYSTEM_PROMPTS["scorer"].format(
            project_goal=proj["title"],
            context=proj["context"] or "N/A",
            steps_json=steps_json,
        )
        raw = self._run(prompt)

        try:
            scored = {item["id"]: item["importance_raw"] for item in json.loads(raw)}
        except json.JSONDecodeError:
            scored = {}

        for s in leaves:
            score = scored.get(s["id"], 0.0)
            self.conn.execute(
                "UPDATE steps SET importance_raw=? WHERE id=?",
                (score, s["id"])
            )
        self.conn.commit()
        self._log(project_id, None, "scorer", steps_json, raw)

    def _get_project(self, pid):
        return dict(self.conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())


class SplitterAgent(Agent):
    """Split a flagged step into Y sub-steps."""

    SYSTEM_PROMPT = SYSTEM_PROMPTS["splitter"]

    def __init__(self, conn, cfg):
        super().__init__(conn)
        self.cfg = cfg

    def split_step(self, step: dict):
        project_id = step["project_id"]

        prompt = SYSTEM_PROMPTS["splitter"].format(
            project_goal=self._get_project(project_id)["title"],
            y_split=self.cfg.y_split,
        ) + (
            f"\n\nStep to split: \"{step['title']}\"\n"
            f"Description: {step['description']}"
        )

        raw = self._run(prompt)

        try:
            children = json.loads(raw)
        except json.JSONDecodeError:
            children = []

        child_count = len(list(
            self.conn.execute(
                "SELECT COUNT(*) FROM steps WHERE parent_id=?", (step["id"],)
            ).fetchone()
        ))
        for i, c in enumerate(children):
            self.conn.execute(
                """INSERT INTO steps
                   (id, project_id, parent_id, depth,
                    seq_index, title, description, split_count)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (str(uuid.uuid4()), project_id, step["id"],
                 step["depth"] + 1, i,
                 c.get("title", ""), c.get("description", ""),
                 step["split_count"] + 1)
            )

        self.conn.execute(
            "UPDATE steps SET is_flagged=0 WHERE id=?", (step["id"],)
        )
        self.conn.commit()
        logger.info("Splitter split step %s into %d children", step["id"], len(children))
        self._log(project_id, step["id"], "splitter", str(step), raw)

    def _get_project(self, pid):
        return dict(self.conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())


class PrompterAgent(Agent):
    """Generate the AI prompt for each leaf step."""

    SYSTEM_PROMPT = SYSTEM_PROMPTS["prompter"]

    def generate_prompts(self, project_id: str):
        leaves = self._get_leaves(project_id)
        proj = dict(self.conn.execute(
            "SELECT title, context FROM projects WHERE id=?", (project_id,)
        ).fetchone())

        for leaf in leaves:
            prompt = SYSTEM_PROMPTS["prompter"].format(
                project_goal=proj["title"],
                context=proj["context"] or "N/A",
                step_title=leaf["title"],
                step_description=leaf["description"],
                depth=leaf["depth"],
            )
            raw = self._run(prompt)
            self.conn.execute(
                "UPDATE steps SET prompt_text=? WHERE id=?",
                (raw.strip(), leaf["id"])
            )
        self.conn.commit()
        self._log(project_id, None, "prompter",
                  f"{len(leaves)} leaves", f"{len(leaves)} prompts generated")

    def _get_leaves(self, pid):
        rows = self.conn.execute(
            """SELECT * FROM steps
               WHERE project_id=? AND leaf=1
               ORDER BY depth, seq_index""", (pid,)
        ).fetchall()
        return [dict(r) for r in rows]


class ExecutorAgent(Agent):
    """Execute leaf-step prompts via LLM."""

    SYSTEM_PROMPT = SYSTEM_PROMPTS["executor"]

    def execute_all(self, project_id: str):
        leaves = self._get_leaves(project_id)
        proj = dict(self.conn.execute(
            "SELECT title, context FROM projects WHERE id=?", (project_id,)
        ).fetchone())

        for leaf in leaves:
            if not leaf.get("prompt_text"):
                continue
            prompt = SYSTEM_PROMPTS["executor"].format(
                project_goal=proj["title"],
                prompt=leaf["prompt_text"],
            )
            raw = self._run(prompt)
            self.conn.execute(
                "UPDATE steps SET ai_response=?, status='done' WHERE id=?",
                (raw.strip(), leaf["id"])
            )
            self._log(project_id, leaf["id"], "executor",
                      leaf["prompt_text"][:200], raw[:200])

    def _get_leaves(self, pid):
        rows = self.conn.execute(
            "SELECT * FROM steps WHERE project_id=? AND leaf=1 ORDER BY depth, seq_index",
            (pid,)
        ).fetchall()
        return [dict(r) for r in rows]


class SubGoalAgent(Agent):
    """Assign sub-goals to all leaf steps."""

    SYSTEM_PROMPT = SYSTEM_PROMPTS["subgoal"]

    def assign_subgoals(self, project_id: str):
        proj = dict(self.conn.execute(
            "SELECT title, context FROM projects WHERE id=?", (project_id,)
        ).fetchone())
        leaves = self._get_leaves(project_id)

        steps_json = json.dumps([
            {"step_id": s["id"], "title": s["title"], "description": s["description"]}
            for s in leaves
        ], ensure_ascii=False)

        prompt = SYSTEM_PROMPTS["subgoal"].format(
            project_goal=proj["title"],
            steps_json=steps_json,
        )
        raw = self._run(prompt)

        try:
            assignments = {item["step_id"]: item["sub_goal"] for item in json.loads(raw)}
        except json.JSONDecodeError:
            assignments = {}

        for leaf in leaves:
            sg = assignments.get(leaf["id"], "")
            self.conn.execute(
                "UPDATE steps SET sub_goal=? WHERE id=?",
                (sg, leaf["id"])
            )
        self.conn.commit()
        self._log(project_id, None, "subgoal", steps_json, raw)

    def _get_leaves(self, pid):
        rows = self.conn.execute(
            "SELECT * FROM steps WHERE project_id=? AND leaf=1 ORDER BY depth, seq_index",
            (pid,)
        ).fetchall()
        return [dict(r) for r in rows]


class OrchestratorAgent(Agent):
    """Final quality review."""

    SYSTEM_PROMPT = SYSTEM_PROMPTS["orchestrator"]

    def review(self, project_id: str):
        proj = dict(self.conn.execute(
            "SELECT title, context FROM projects WHERE id=?", (project_id,)
        ).fetchone())
        tree = self._get_full_tree(project_id)

        prompt = SYSTEM_PROMPTS["orchestrator"].format(
            project_goal=proj["title"],
            tree_json=json.dumps(tree, ensure_ascii=False, indent=2),
        )
        raw = self._run(prompt)

        try:
            result = json.loads(raw)
        except json.JSONDecodeError:
            result = {}

        # Store review in agent_runs for audit
        self._log(project_id, None, "orchestrator",
                  f"project={project_id}", json.dumps(result))
        return result

    def _get_full_tree(self, pid):
        rows = self.conn.execute(
            "SELECT id, parent_id, depth, seq_index, title, importance_raw, status "
            "FROM steps WHERE project_id=? ORDER BY depth, seq_index",
            (pid,)
        ).fetchall()
        return [dict(r) for r in rows]


class StarOptimiserAgent(Agent):
    """GitHub star magnet optimiser — run after README is drafted."""

    SYSTEM_PROMPT = SYSTEM_PROMPTS["star_optimiser"]

    def optimise(self, tool_name: str, description: str, readme_content: str) -> dict:
        prompt = SYSTEM_PROMPTS["star_optimiser"].format(
            tool_name=tool_name,
            description=description,
            readme_content=readme_content,
        )
        raw = self._run(prompt)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"error": "Invalid JSON", "raw": raw}
