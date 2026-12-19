# bullmodel-mcp

![BullModel Live Pricing](https://www.bullmodel.com/badges/bullmodel-live.svg)

Zero-dependency **Python / `uvx` MCP server** for [BullModel](https://www.bullmodel.com/) — inspect live token pricing across 246+ models, compare measured throughput (`tok/s`), simulate `$1` token budgets, and generate ready-to-paste configs for Claude Code, Codex CLI, OpenCode, Cline, Cursor, Python SDKs, LiteLLM, and LangChain.

## Quick Run (`uvx` / `pip`)

### MCP Client Config (`uvx`)

```json
{
  "mcpServers": {
    "bullmodel": {
      "command": "uvx",
      "args": ["bullmodel-mcp"]
    }
  }
}
```

### Direct Install (`pip` / `uv`)

```bash
pip install bullmodel-mcp
bullmodel-mcp
```

Or run directly without pre-installing:

```bash
uvx bullmodel-mcp
```

## Available Tools

- `search_models` — Filter and sort 246+ live models by price, speed (`tps`), or official discount.
- `estimate_budget` — Simulate token runway for any USD budget (default `$1.00`), including prefix-cache savings.
- `list_highlights` — Surface cheapest, fastest, and flagship coding models.
- `get_client_setup` — Generate configs for `claude-code`, `codex`, `opencode`, `deepseek-harness`, `cline`, `roo-code`, `cursor`, `python-openai`, `python-anthropic`, `litellm`, and `langchain`.

## Links

- Live Price Comparison: https://www.bullmodel.com/compare/
- Live Benchmarks: https://www.bullmodel.com/benchmarks/
- Get an API Key (GitHub / Google / Email): https://www.bullmodel.com/console/sign-in
- Node.js (`npx`) MCP Server: https://github.com/BullModel/bullmodel-mcp
- n8n Community Node (`n8n-nodes-bullmodel`): https://www.npmjs.com/package/n8n-nodes-bullmodel
