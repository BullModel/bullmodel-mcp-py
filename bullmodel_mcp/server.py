#!/usr/bin/env python3
"""Read-only stdio MCP server for BullModel live token pricing, speed telemetry, and agent configs."""

from __future__ import annotations

import importlib.resources
import json
import math
import re
import sys
import time
import urllib.request
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "bullmodel-mcp-py", "version": "1.1.0"}
PRICE_URL = "https://www.bullmodel.com/assets/price-compare.json"
CACHE_TTL_SEC = 120.0
SUPPORTED_CLIENTS = [
    "claude-code",
    "codex",
    "opencode",
    "deepseek-harness",
    "cline",
    "roo-code",
    "cursor",
    "python-openai",
    "python-anthropic",
    "litellm",
    "langchain",
]
UNCENSORED_RE = re.compile(r"(uncensor|abliterat|heretic|dolphin|role-play)", re.I)
CODING_RE = re.compile(r"(codex|claude-opus|claude-sonnet|deepseek-v4|gpt-6|qwen3-coder)", re.I)

_cache: dict[str, Any] = {"at": 0.0, "source": "snapshot", "models": []}


def _load_snapshot_raw() -> list[dict[str, Any]]:
    try:
        ref = importlib.resources.files("bullmodel_mcp").joinpath("snapshot.json")
        return json.loads(ref.read_text(encoding="utf-8"))
    except Exception:
        return []


_SNAPSHOT_LIST = _load_snapshot_raw()
_SNAPSHOT_META = {
    m["id"]: {"name": m.get("name"), "ctx": m.get("ctx", 128000)}
    for m in _SNAPSHOT_LIST
    if isinstance(m, dict) and m.get("id")
}


def _fetch_json_with_retry(url: str, attempts: int = 2) -> dict[str, Any]:
    last_err: Exception | None = None
    for idx in range(attempts):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": f"bullmodel-mcp-py/{SERVER_INFO['version']}"},
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"HTTP {resp.status}")
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_err = exc
            time.sleep(0.25 * (idx + 1))
    assert last_err is not None
    raise last_err


def load_models(force: bool = False, allow_network: bool = True) -> tuple[str, list[dict[str, Any]]]:
    """Return (source, normalized_models) using live BullModel feed with bundled snapshot fallback."""
    now = time.time()
    if not force and _cache["models"] and (now - _cache["at"] < CACHE_TTL_SEC):
        return str(_cache["source"]), list(_cache["models"])

    if allow_network:
        try:
            payload = _fetch_json_with_retry(f"{PRICE_URL}?t={int(now)}")
            live: list[dict[str, Any]] = []
            for m in payload.get("models") or []:
                if not isinstance(m, dict) or not m.get("id") or m.get("inStock") is False:
                    continue
                our_in = float(m.get("ourIn") or 0)
                our_out = float(m.get("ourOut") or 0)
                if our_in <= 0 and our_out <= 0:
                    continue
                mid = str(m["id"])
                meta = _SNAPSHOT_META.get(mid, {})
                prov = str(m.get("prov") or "other")
                is_unc = bool(
                    m.get("uncensored") is True
                    or prov == "uncensored"
                    or UNCENSORED_RE.search(mid)
                )
                live.append(
                    {
                        "id": mid,
                        "name": meta.get("name") or mid,
                        "provider": prov,
                        "inputPer1M": our_in,
                        "outputPer1M": our_out,
                        "cacheReadPer1M": float(m["cacheIn"]) if m.get("cacheIn") is not None else None,
                        "discountPct": float(m["disc"]) if m.get("disc") is not None else None,
                        "tps": float(m["tps"]) if m.get("tps") is not None else None,
                        "ttft": float(m["ttft"]) if m.get("ttft") is not None else None,
                        "context": int(meta.get("ctx") or 128000),
                        "uncensored": is_unc,
                    }
                )
            if live:
                _cache.update({"at": now, "source": "live", "models": live})
                return "live", live
        except Exception:
            pass

    fallback = [
        {
            "id": str(m["id"]),
            "name": str(m.get("name") or m["id"]),
            "provider": str(m.get("prov") or "other"),
            "inputPer1M": float(m.get("in") or 0),
            "outputPer1M": float(m.get("out") or 0),
            "cacheReadPer1M": float(m["cache"]) if m.get("cache") is not None else None,
            "discountPct": float(m["disc"]) if m.get("disc") is not None else None,
            "tps": float(m["tps"]) if m.get("tps") is not None else None,
            "ttft": float(m["ttft"]) if m.get("ttft") is not None else None,
            "context": int(m.get("ctx") or 128000),
            "uncensored": bool(m.get("unc")),
        }
        for m in _SNAPSHOT_LIST
        if isinstance(m, dict) and m.get("id")
    ]
    _cache.update({"at": now, "source": "snapshot", "models": fallback})
    return "snapshot", fallback


def fmt_usd(val: float | None) -> str:
    if val is None or not math.isfinite(val) or val <= 0:
        return "—"
    if val < 0.01:
        return "$" + f"{val:.6f}".rstrip("0").rstrip(".")
    if val < 1:
        return "$" + f"{val:.4f}".rstrip("0").rstrip(".")
    return "$" + f"{val:.2f}"


def fmt_tokens(millions: float) -> str:
    if not math.isfinite(millions) or millions <= 0:
        return "0"
    if millions >= 1:
        return f"{millions:.2f}M"
    return f"{round(millions * 1000)}K"


TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_models",
        "description": (
            "Search and rank 246+ live in-stock LLM models on BullModel "
            "(Anthropic Claude, OpenAI GPT, DeepSeek, Google Gemini, Mistral, Qwen) "
            "by per-1M token USD pricing, measured TPS throughput, or discount."
        ),
        "annotations": {
            "title": "Search Live LLM Models & Rates",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "query": {"type": "string", "description": "Optional substring filter."},
                "uncensored_only": {"type": "boolean", "description": "Filter open-weight / uncensored deployments."},
                "max_input_per_1m": {"type": "number", "minimum": 0},
                "min_tps": {"type": "number", "minimum": 0},
                "sort_by": {"type": "string", "enum": ["cheapest", "fastest", "discount"], "default": "cheapest"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 15},
            },
        },
    },
    {
        "name": "estimate_budget",
        "description": "Simulate token runway for any USD budget (default $1.00) on a specific BullModel model.",
        "annotations": {
            "title": "Estimate Token Budget",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "model_id": {"type": "string", "description": "Exact or partial model ID."},
                "budget_usd": {"type": "number", "minimum": 0.01, "default": 1.0},
            },
            "required": ["model_id"],
        },
    },
    {
        "name": "list_highlights",
        "description": "Return live BullModel market highlights across ultra-low-cost, fastest tok/s, and coding flagships.",
        "annotations": {
            "title": "List Market Highlights",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "get_client_setup",
        "description": "Generate ready-to-paste config snippets for Claude Code, Codex CLI, OpenCode, Cline, Cursor, Python OpenAI/Anthropic SDK, LiteLLM, or LangChain.",
        "annotations": {
            "title": "Generate Coding Agent Config",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "client": {"type": "string", "enum": SUPPORTED_CLIENTS},
                "model_id": {"type": "string"},
            },
            "required": ["client"],
        },
    },
]


def handle_tool_call(name: str, args: dict[str, Any] | None = None, *, allow_network: bool = True) -> dict[str, Any]:
    args = args or {}
    if name == "search_models":
        source, models = load_models(allow_network=allow_network)
        q = str(args.get("query") or "").strip().lower()
        unc_only = bool(args.get("uncensored_only"))
        max_in = float(args["max_input_per_1m"]) if args.get("max_input_per_1m") is not None else None
        min_tps = float(args["min_tps"]) if args.get("min_tps") is not None else None
        limit = min(max(1, int(args.get("limit") or 15)), 50)

        res = []
        for m in models:
            if q and q not in m["id"].lower() and q not in m["name"].lower() and q not in m["provider"].lower():
                continue
            if unc_only and not m["uncensored"]:
                continue
            if max_in is not None and m["inputPer1M"] > max_in:
                continue
            if min_tps is not None and (m["tps"] or 0) < min_tps:
                continue
            res.append(m)

        sort_by = str(args.get("sort_by") or "cheapest")
        if sort_by == "fastest":
            res.sort(key=lambda m: (-(m["tps"] or 0), m["inputPer1M"]))
        elif sort_by == "discount":
            res.sort(key=lambda m: (-(m["discountPct"] or 0), m["inputPer1M"]))
        else:
            res.sort(key=lambda m: m["inputPer1M"])

        sliced = res[:limit]
        return {
            "source": source,
            "totalInStock": len(models),
            "matched": len(res),
            "returned": len(sliced),
            "models": sliced,
            "compareUrl": "https://www.bullmodel.com/compare/",
            "getKeyUrl": "https://www.bullmodel.com/console/sign-in",
        }

    if name == "estimate_budget":
        target = str(args.get("model_id") or "").strip().lower()
        if not target:
            raise ValueError("Missing required parameter 'model_id'.")
        source, models = load_models(allow_network=allow_network)
        budget = max(0.01, float(args.get("budget_usd") or 1.0))
        hit = next((x for x in models if x["id"].lower() == target), None) or next(
            (x for x in models if target in x["id"].lower()), None
        )
        if hit is None:
            raise ValueError(f"Model '{args.get('model_id')}' not found in pool ({len(models)} models).")
        blended_uncached = (hit["inputPer1M"] + hit["outputPer1M"]) / 2
        uncached_m = budget / blended_uncached if blended_uncached > 0 else 0.0
        cached_m = 0.0
        cr = hit["cacheReadPer1M"]
        if cr is not None and cr > 0:
            blended_cached_per_6m = 4 * cr + hit["inputPer1M"] + hit["outputPer1M"]
            if blended_cached_per_6m > 0:
                cached_m = (budget / blended_cached_per_6m) * 6
        return {
            "source": source,
            "model": hit["id"],
            "budgetUsd": budget,
            "ratesPer1MUsd": {
                "input": hit["inputPer1M"],
                "output": hit["outputPer1M"],
                "cacheRead": cr,
            },
            "estimatedTokens": {
                "standardChat": fmt_tokens(uncached_m),
                "withPrefixCache": fmt_tokens(cached_m) if cached_m > 0 else None,
            },
            "speedTps": hit["tps"],
            "ttftSec": hit["ttft"],
            "contextWindow": hit["context"],
            "getKeyUrl": "https://www.bullmodel.com/console/sign-in",
        }

    if name == "list_highlights":
        source, models = load_models(allow_network=allow_network)
        cheapest = sorted(models, key=lambda m: m["inputPer1M"])[:5]
        fastest = sorted((m for m in models if (m["tps"] or 0) > 0), key=lambda m: -(m["tps"] or 0))[:5]
        coding = [m for m in models if CODING_RE.search(m["id"]) and not m["uncensored"]][:8]
        long_ctx = sum(1 for m in models if m["context"] >= 1_000_000)
        return {
            "source": source,
            "totalInStock": len(models),
            "totalLongContext1M": long_ctx,
            "ultraBudget": [{"id": m["id"], "in": fmt_usd(m["inputPer1M"]), "out": fmt_usd(m["outputPer1M"]), "tps": m["tps"]} for m in cheapest],
            "fastestThroughput": [{"id": m["id"], "tps": m["tps"], "in": fmt_usd(m["inputPer1M"]), "out": fmt_usd(m["outputPer1M"])} for m in fastest],
            "codingFlagships": [{"id": m["id"], "in": fmt_usd(m["inputPer1M"]), "out": fmt_usd(m["outputPer1M"]), "cacheRead": fmt_usd(m["cacheReadPer1M"]), "ctx": m["context"], "tps": m["tps"]} for m in coding],
            "links": {
                "compare": "https://www.bullmodel.com/compare/",
                "benchmarks": "https://www.bullmodel.com/benchmarks/",
                "docs": "https://www.bullmodel.com/docs/",
                "getKey": "https://www.bullmodel.com/console/sign-in",
            },
        }

    if name == "get_client_setup":
        client = str(args.get("client") or "").strip().lower()
        if client not in SUPPORTED_CLIENTS:
            raise ValueError(f"Unsupported client '{args.get('client')}'. Supported: {', '.join(SUPPORTED_CLIENTS)}")
        default_mid = "claude-sonnet-4-6" if client in {"claude-code", "python-anthropic"} else "deepseek-v3.2"
        mid = str(args.get("model_id") or default_mid).strip() or default_mid
        snippets = {
            "claude-code": f'export ANTHROPIC_BASE_URL="https://api.bullmodel.com"\nexport ANTHROPIC_AUTH_TOKEN="sk-your-bullmodel-key"\nexport ANTHROPIC_MODEL="{mid}"\nclaude',
            "codex": f'export OPENAI_BASE_URL="https://api.bullmodel.com/v1"\nexport OPENAI_API_KEY="sk-your-bullmodel-key"\ncodex --model "{mid}"',
            "opencode": f'export OPENAI_BASE_URL="https://api.bullmodel.com/v1"\nexport OPENAI_API_KEY="sk-your-bullmodel-key"\n# Model: {mid}',
            "deepseek-harness": f"- id: llm-pi-ai\n  config:\n    provider: openai-completions\n    baseURL: https://api.bullmodel.com/v1\n    apiKeyEnv: BULLMODEL_API_KEY\n    model: {mid}",
            "cline": f"API Provider: OpenAI Compatible\nBase URL: https://api.bullmodel.com/v1\nAPI Key: sk-your-bullmodel-key\nModel ID: {mid}",
            "roo-code": f"API Provider: OpenAI Compatible\nBase URL: https://api.bullmodel.com/v1\nAPI Key: sk-your-bullmodel-key\nModel ID: {mid}",
            "cursor": f"OpenAI Base URL Override: https://api.bullmodel.com/v1\nAPI Key: sk-your-bullmodel-key\nCustom Model: {mid}",
            "python-openai": f'from openai import OpenAI\n\nclient = OpenAI(base_url="https://api.bullmodel.com/v1", api_key="sk-your-bullmodel-key")\nresp = client.chat.completions.create(model="{mid}", messages=[{{"role": "user", "content": "Hello!"}}])\nprint(resp.choices[0].message.content)',
            "python-anthropic": f'from anthropic import Anthropic\n\nclient = Anthropic(base_url="https://api.bullmodel.com", api_key="sk-your-bullmodel-key")\nmsg = client.messages.create(model="{mid}", max_tokens=1024, messages=[{{"role": "user", "content": "Hello!"}}])\nprint(msg.content[0].text)',
            "litellm": f'from litellm import completion\n\nresp = completion(\n    model="openai/{mid}",\n    api_base="https://api.bullmodel.com/v1",\n    api_key="sk-your-bullmodel-key",\n    messages=[{{"role": "user", "content": "Hello!"}}],\n)\nprint(resp.choices[0].message.content)',
            "langchain": f'from langchain_openai import ChatOpenAI\n\nllm = ChatOpenAI(model="{mid}", base_url="https://api.bullmodel.com/v1", api_key="sk-your-bullmodel-key")\nprint(llm.invoke("Hello!").content)',
        }
        return {
            "client": client,
            "model": mid,
            "protocol": "Anthropic Messages (/v1/messages)" if client in {"claude-code", "python-anthropic"} else "OpenAI Compatible (/v1)",
            "endpoints": {
                "openaiBaseUrl": "https://api.bullmodel.com/v1",
                "anthropicBaseUrl": "https://api.bullmodel.com",
            },
            "snippet": snippets[client],
            "docsUrl": "https://www.bullmodel.com/docs/",
            "getKeyUrl": "https://www.bullmodel.com/console/sign-in",
        }

    raise ValueError(f"Unknown tool: {name}")


def _send(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except Exception:
            continue
        req_id = req.get("id")
        if req_id is None:
            continue
        method = req.get("method")
        params = req.get("params") or {}
        try:
            if method == "initialize":
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "protocolVersion": PROTOCOL_VERSION,
                            "capabilities": {"tools": {}},
                            "serverInfo": SERVER_INFO,
                        },
                    }
                )
            elif method == "ping":
                _send({"jsonrpc": "2.0", "id": req_id, "result": {}})
            elif method == "tools/list":
                _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
            elif method == "tools/call":
                res = handle_tool_call(params.get("name", ""), params.get("arguments") or {})
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"content": [{"type": "text", "text": json.dumps(res, indent=2, ensure_ascii=False)}]},
                    }
                )
            else:
                _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
        except Exception as exc:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
                }
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
