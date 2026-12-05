# Claude Code entry point

@AGENTS.md

The canonical operating contract is `AGENTS.md` (imported above). Claude-specific notes only:
- Prefer `python -m foundry ops --department <id>` and `python -m foundry op <name>` over reading source files.
- The optional MCP adapter can be registered with `claude mcp add foundry -- python -m foundry mcp` (run from the repo root).
