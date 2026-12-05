"""Unified CLI entrypoint for AAA Game Foundry V2 (`python -m foundry <command>`)."""

from __future__ import annotations

import sys

from foundry.automotive import phase2b, phase2b21
from foundry.benchmarks import harness
from foundry.core import hardware_probe
from foundry.geometry import pipeline as geometry_pipeline
from foundry.modeling import phase2b22
from foundry.modeling import registry as modeling_registry
from foundry.qa import reference_visual_qa
from foundry.reference import gif_extractor, phase2a2
from foundry.skills import contracts


COMMANDS = {
    "probe": hardware_probe.main,
    "audit-skills": contracts.main,
    "extract-refs": gif_extractor.main,
    "visual-qa": reference_visual_qa.main,
    "benchmark": harness.main,
    "geometry-2a": geometry_pipeline.main,
    "ingest-reference": phase2a2.ingest_main,
    "phase2a2": phase2a2.main,
    "phase2b": phase2b.main,
    "phase2b21": phase2b21.main,
    "phase2b22": phase2b22.main,
    "modeling-contracts": modeling_registry.main,
}
# model-agnostic agent interface (progressive discovery, recipes, planning, workflows, MCP); see AGENTS.md
from foundry.agent import cli as agent_cli  # noqa: E402

COMMANDS.update(agent_cli.COMMANDS)


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print("Usage: python -m foundry <command> [args...]")
        print("Commands:", ", ".join(COMMANDS))
        return 0
    cmd = sys.argv[1]
    if cmd not in COMMANDS:
        print(f"Unknown command: {cmd!r}. Expected one of: {', '.join(COMMANDS)}", file=sys.stderr)
        return 2
    sys.argv = [f"{sys.argv[0]} {cmd}", *sys.argv[2:]]
    return int(COMMANDS[cmd]() or 0)


if __name__ == "__main__":
    raise SystemExit(main())
