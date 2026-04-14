#!/usr/bin/env python3
"""
project_decomposer/cli.py
─────────────────────────
Command-line interface for Project Decomposer.
"""

import argparse
import json
import logging
import os
import sqlite3
import sys
import uuid

from core.engine import DecompositionEngine, DecomposerConfig
from core.agents import StarOptimiserAgent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(name)-20s  %(levelname)-8s  %(message)s",
)
log = logging.getLogger("cli")


# ─────────────────────────────────────────────────────────────────
# Database helpers
# ─────────────────────────────────────────────────────────────────

DB_PATH = os.environ.get("DECOMPOSER_DB", "projects.db")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ─────────────────────────────────────────────────────────────────
# Commands
# ─────────────────────────────────────────────────────────────────

def cmd_new(args):
    """Create a new project."""
    cfg = DecomposerConfig(
        x_top_pct=args.x,
        y_split=args.y,
        z_min_steps=args.z,
        max_depth=args.max_depth,
    )
    engine = DecompositionEngine(DB_PATH, cfg=cfg)
    pid = engine.create_project(title=args.title, context=args.context or "")
    print(f"\n✅ Project created: {pid}")
    print(f"   Title: {args.title}")
    print(f"   XYZ: X={args.x}  Y={args.y}  Z={args.z}")
    print(f"\n   Next: decomposer run {pid}")
    return pid


def cmd_run(args):
    """Run the full decomposition pipeline."""
    engine = DecompositionEngine(DB_PATH)
    print(f"\n{'='*60}")
    print(f"  Project Decomposer — Running")
    print(f"{'='*60}\n")

    stats = engine.run(args.project_id)

    print(f"\n{'─'*60}")
    print(f"  ✅ Decomposition complete!")
    print(f"{'─'*60}")
    print(f"  Total steps   : {stats.get('total_steps', '?')}")
    print(f"  Leaf steps    : {stats.get('leaf_steps', '?')}")
    print(f"  Done          : {stats.get('done_steps', '?')}")
    print(f"  Pending       : {stats.get('pending_steps', '?')}")
    print(f"  Max depth     : {stats.get('max_depth', '?')}")
    print(f"  Rounds        : {stats.get('rounds', '?')}")
    print(f"  Elapsed       : {stats.get('elapsed_s', '?')}s")
    print(f"  % Done        : {stats.get('pct_done', '?')}%")
    print(f"{'─'*60}")

    if args.output:
        export_tree(args.project_id, args.output)


def cmd_status(args):
    """Print project progress."""
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM v_project_progress WHERE id=?", (args.project_id,)
    ).fetchone()
    if not row:
        print(f"❌ Project {args.project_id} not found.")
        return

    r = dict(row)
    print(f"\n📊 Project: {r['title']}")
    print(f"   Total steps : {r['total_steps']}")
    print(f"   Leaf steps  : {r['leaf_steps']}")
    print(f"   Done        : {r['done_steps']}")
    print(f"   Pending     : {r['pending_steps']}")
    print(f"   %% Done     : {r['pct_done']}%")
    print(f"   Max depth   : {r['max_depth']}")

    leaves = conn.execute(
        """SELECT id, title, importance_raw, status, prompt_text
           FROM steps WHERE project_id=? AND leaf=1
           ORDER BY importance_raw DESC LIMIT 20""",
        (args.project_id,)
    ).fetchall()

    if leaves:
        print(f"\n   Top 20 Leaf Steps:")
        for i, s in enumerate(leaves, 1):
            mark = "✅" if s["status"] == "done" else "⬜"
            print(f"   {mark} {i:2}. [{s['importance_raw']:.2f}] {s['title']}")


def cmd_export(args):
    """Export project tree as JSON."""
    export_tree(args.project_id, args.output)
    print(f"✅ Exported to {args.output}")


def export_tree(project_id: str, output_path: str):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM steps WHERE project_id=? ORDER BY depth, seq_index",
        (project_id,)
    ).fetchall()
    tree = [dict(r) for r in rows]
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(tree, f, ensure_ascii=False, indent=2)


def cmd_star_optimise(args):
    """Optimise README for GitHub stars."""
    with open(args.readme, encoding="utf-8") as f:
        readme_content = f.read()

    conn = get_conn()
    agent = StarOptimiserAgent(conn)
    result = agent.optimise(
        tool_name=args.name,
        description=args.description,
        readme_content=readme_content,
    )

    print(f"\n⭐ GitHub Star Optimiser Report")
    print(f"{'='*50}")
    for k, v in result.items():
        if k == "error":
            print(f"  ❌ {v}")
        else:
            print(f"  {k}: {v}")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        print(f"\n✅ Saved to {args.output}")


def cmd_interactive(args):
    """Guided interactive project creation."""
    print("\n🧭 Project Decomposer — Interactive Mode")
    print("─" * 50)

    title = input("🎯 Project Goal: ").strip()
    if not title:
        print("❌ Goal cannot be empty.")
        return

    context = input("📋 Context / Known Info (optional, press Enter to skip):\n").strip()

    print("\n⚙️  XYZ Parameters (press Enter for defaults):")
    x = input(f"   X (top % to split, default 0.5): ").strip()
    y = input(f"   Y (splits per step, default 3): ").strip()
    z = input(f"   Z (min children to stop, default 2): ").strip()

    cfg = DecomposerConfig(
        x_top_pct=float(x) if x else 0.5,
        y_split=int(y) if y else 3,
        z_min_steps=int(z) if z else 2,
    )
    engine = DecompositionEngine(DB_PATH, cfg=cfg)
    pid = engine.create_project(title=title, context=context)

    print(f"\n✅ Project created: {pid}")
    confirm = input("▶ Run decomposition now? [Y/n]: ").strip().lower()
    if confirm != "n":
        cmd_run(argparse.Namespace(project_id=pid, output=None))


# ─────────────────────────────────────────────────────────────────
# Argument parser
# ─────────────────────────────────────────────────────────────────

def build_parser():
    p = argparse.ArgumentParser(
        prog="decomposer",
        description="Project Decomposer — Recursive AI task decomposition engine",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    # new
    sp = sub.add_parser("new", help="Create a new project")
    sp.add_argument("title", help="Project goal / title")
    sp.add_argument("-c", "--context", default="", help="Known context or resources")
    sp.add_argument("-x", type=float, default=0.5, help="Top %% to split (default 0.5)")
    sp.add_argument("-y", type=int, default=3,   help="Sub-steps per split (default 3)")
    sp.add_argument("-z", type=int, default=2,  help="Min children to stop (default 2)")
    sp.add_argument("--max-depth", type=int, default=8, help="Max tree depth (default 8)")
    sp.set_defaults(func=cmd_new)

    # run
    rp = sub.add_parser("run", help="Run decomposition pipeline")
    rp.add_argument("project_id", help="Project UUID")
    rp.add_argument("-o", "--output", default=None, help="Export tree to JSON file")
    rp.set_defaults(func=cmd_run)

    # status
    sp2 = sub.add_parser("status", help="Show project progress")
    sp2.add_argument("project_id", help="Project UUID")
    sp2.set_defaults(func=cmd_status)

    # export
    ep = sub.add_parser("export", help="Export project tree as JSON")
    ep.add_argument("project_id", help="Project UUID")
    ep.add_argument("-o", "--output", default="tree.json", help="Output file")
    ep.set_defaults(func=cmd_export)

    # star-optimise
    star = sub.add_parser("star-optimise", help="Optimise README for GitHub stars")
    star.add_argument("readme", help="Path to README.md")
    star.add_argument("-n", "--name", default="Project Decomposer", help="Tool name")
    star.add_argument("-d", "--description", default="", help="Short description")
    star.add_argument("-o", "--output", default=None, help="Save report as JSON")
    star.set_defaults(func=cmd_star_optimise)

    # interactive
    sub.add_parser("i", help="Interactive guided mode").set_defaults(func=cmd_interactive)

    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
