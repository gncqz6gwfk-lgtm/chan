# 🧩 Project Decomposer

> Give it a goal. Get an executable SOP tree. Powered by AI.

[![MIT License](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/YOUR_USERNAME/project-decomposer/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-green.svg)](https://www.python.org/downloads/)
[![Code style: ruff](https://img.shields.io/badge/Code%20style-ruff-orange.svg)](https://github.com/astral-sh/ruff)
[![Build Status](https://img.shields.io/badge/Build-Passing-brightgreen.svg)](https://github.com/YOUR_USERNAME/project-decomposer/actions)
[![Twitter](https://img.shields.io/badge/Twitter-Share-blue?logo=twitter)](https://twitter.com/intent/tweet?text=Check%20out%20Project%20Decomposer%20%E2%80%93%20turn%20any%20goal%20into%20an%20AI-ready%20SOP%20tree%20automatically.)

---

## ⚡ What does it do?

You type a goal. It returns a **step-by-step execution plan** — automatically scored, recursively refined, and ready for AI to execute. No more staring at a blank page wondering where to start.

| Without Project Decomposer | With Project Decomposer |
|---------------------------|------------------------|
| Hours of manual planning | 30 seconds to full SOP tree |
| Steps feel overwhelming | Steps are precisely scoped |
| No prioritization | Top X% gets maximum focus |
| "I don't know what to do next" | Every leaf has an AI prompt |

---

## 🚀 Install — 30 seconds

```bash
pip install project-decomposer
export OPENAI_API_KEY="sk-..."
```

Or from source:

```bash
git clone https://github.com/YOUR_USERNAME/project-decomposer.git
cd project-decomposer
pip install -e .
```

---

## 🖥️ Demo — Watch it work

```bash
$ decomposer new "Launch newsletter to 1,000 subscribers" \
    -c "Zero subscribers, $500 budget, 4 hrs/week"

✅ Project created: a1b2c3d4-5678-...

$ decomposer run a1b2c3d4-5678-...

📋 Phase 1: Generating initial plan …
🔄 Round 1: Scoring → Flagging → Splitting …
🔄 Round 2: Scoring → Flagging → Splitting …
🎯 Phase 3: Assigning sub-goals …
✍️  Phase 4: Generating prompts …
🤖 Phase 5: Executing steps …
🔍 Phase 6: Orchestrator quality check …

────────────────────────────────────────────────────
✅ Done!  47 steps  →  31 leaf steps  (depth: 4)
────────────────────────────────────────────────────
```

---

## ⚙️ Tune the precision with XYZ knobs

| Knob | Default | What it does |
|------|---------|-------------|
| `-x` | 0.5 | Top 50% most important steps get split further |
| `-y` | 3 | Each split → 3 child steps |
| `-z` | 2 | Stop when each branch has ≤ 2 steps |

```bash
# Coarse: big steps only
decomposer new "My project" -x 0.2 -y 2

# Fine: many tiny steps
decomposer new "My project" -x 0.8 -y 5 -z 3
```

---

## 🏗️ How the recursion works

```
Goal: "Launch a product in 30 days"
  │
  ├─ Step 1: Build MVP          [★★★★★ critical]  → is_flagged=1
  │    ├─ 1.1: Design API       [0.9] → split
  │    │    ├─ 1.1.1: Define schemas
  │    │    └─ 1.1.2: Choose auth
  │    ├─ 1.2: Build backend    [0.85] → split
  │    │    ├─ 1.2.1: Set up DB
  │    │    └─ 1.2.2: Write endpoints
  │    └─ 1.3: Build frontend   [0.8] → split
  │         ├─ 1.3.1: UI components
  │         └─ 1.3.2: Connect API
  │
  └─ Step 2: Marketing          [★★★ medium]
       ...
```

The algorithm **automatically focuses on what matters most** — you don't have to guess.

---

## 🤖 7 Agents. Every step covered.

| Agent | Job |
|-------|-----|
| **Planner** | Breaks goal into N initial steps |
| **Scorer** | Scores each step 0.0–1.0 by importance |
| **Splitter** | Recursively splits critical steps |
| **Prompter** | Writes AI-ready prompts for every leaf |
| **Executor** | Runs each leaf step via LLM |
| **SubGoal** | Aligns all sub-goals to the main goal |
| **Orchestrator** | Final quality review (coverage + coherence) |

---

## 📂 Project Structure

```
project-decomposer/
├── cli.py                 ← Entry point
├── core/
│   ├── engine.py          ← Recursive decomposition engine
│   ├── agents.py          ← All 7 agents
│   └── db/schema.sql      ← SQLite schema + views
├── SKILL.md               ← WorkBuddy AI assistant skill
└── README.md
```

---

## 🌟 Star Optimiser (built-in)

Want more GitHub stars? Run:

```bash
decomposer star-optimise README.md \
  -n "Project Decomposer" \
  -d "Recursive AI task decomposition engine" \
  -o star-report.json
```

Get scores on: Hook · Demo · Quickstart · Differentiation · Community

---

## 🤝 Contributing

1. Fork → Branch → PR
2. Run: `pytest && ruff check . && mypy core/`
3. See [CONTRIBUTING.md](CONTRIBUTING.md)

---

## 📄 License

MIT · Free to use · No attribution required (but appreciated!)

---

<p align="center">
  <strong>Stop planning. Start decomposing.</strong><br>
  <sub>⭐ Star this repo if it helped you.</sub>
</p>
