import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bullmodel_mcp.server import TOOLS, handle_tool_call  # noqa: E402


class TestBullModelMcpPy(unittest.TestCase):
    def test_snapshot_tools_offline(self):
        self.assertEqual(len(TOOLS), 4)
        res = handle_tool_call("search_models", {"query": "deepseek", "limit": 5}, allow_network=False)
        self.assertEqual(res["source"], "snapshot")
        self.assertGreater(res["returned"], 0)

        est = handle_tool_call(
            "estimate_budget",
            {"model_id": res["models"][0]["id"], "budget_usd": 1.0},
            allow_network=False,
        )
        self.assertEqual(est["budgetUsd"], 1.0)
        self.assertTrue(est["estimatedTokens"]["standardChat"])

        setup = handle_tool_call("get_client_setup", {"client": "litellm", "model_id": "deepseek-v3.2"}, allow_network=False)
        self.assertIn("https://api.bullmodel.com/v1", setup["snippet"])

    def test_stdio_jsonrpc_roundtrip(self):
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_highlights", "arguments": {}}},
        ]
        stdin_text = "\n".join(json.dumps(m) for m in msgs) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "bullmodel_mcp.server"],
            cwd=str(ROOT),
            input=stdin_text,
            text=True,
            capture_output=True,
            timeout=20,
            check=True,
        )
        lines = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
        self.assertEqual([x["id"] for x in lines], [1, 2, 3])
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "bullmodel-mcp-py")
        self.assertEqual(len(lines[1]["result"]["tools"]), 4)
        payload = json.loads(lines[2]["result"]["content"][0]["text"])
        self.assertGreater(payload["totalInStock"], 100)


if __name__ == "__main__":
    unittest.main()
