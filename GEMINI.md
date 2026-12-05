# Gemini CLI entry point

Read and follow `AGENTS.md` in the repository root; it is the canonical operating contract for all agents.
Gemini-specific notes only:
- Configure the optional MCP adapter in `.gemini/settings.json` as a stdio server: command `python`, args `["-m", "foundry", "mcp"]`, cwd = repository root.
