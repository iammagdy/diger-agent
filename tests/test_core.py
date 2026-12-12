"""Tests: pipeline wiring with stub LLM + real Wikipedia fetch,
Nebius request shape against a local mock server, hosted-file build."""

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["DIGER_AGENT_LLM"] = "stub"

from diger_agent import core, sources  # noqa: E402
from diger_agent.llm import LLMClient, extract_json  # noqa: E402


class TestExtractJson(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(extract_json('{"a": 1}'), {"a": 1})

    def test_fenced(self):
        self.assertEqual(extract_json('```json\n{"a": 2}\n```'), {"a": 2})

    def test_prose_around(self):
        self.assertEqual(extract_json('Here: {"a": 3} done'), {"a": 3})


class TestHtmlToText(unittest.TestCase):
    def test_strips_scripts_keeps_table_cells(self):
        html = "<html><head><style>x</style></head><body><script>bad</script>" \
               "<table><tr><td>جامعة القاهرة</td><td>1908</td></tr></table></body></html>"
        text = sources.html_to_text(html)
        self.assertIn("جامعة القاهرة", text)
        self.assertIn("1908", text)
        self.assertNotIn("bad", text)


class TestPipelineStubLLMRealFetch(unittest.TestCase):
    """Real Arabic Wikipedia search/fetch; stub LLM for plan/extract."""

    def test_end_to_end(self):
        result = core.run_job("اجمع لي قائمة بأكبر الجامعات في مصر مع المدينة وسنة التأسيس")
        self.assertTrue(result["sources_checked"], "expected real Wikipedia sources")
        self.assertTrue(
            all(s["url"].startswith("https://") for s in result["sources_checked"])
        )
        self.assertEqual(len(result["rows"]), 2)  # stub extractor rows
        self.assertTrue(all(r["source_url"] for r in result["rows"]))
        self.assertIn("جامعة القاهرة", result["table_markdown"])
        self.assertIn("source_url", result["csv"].splitlines()[0])
        self.assertFalse(result["luxor_sandbox_used"])
        rendered = core.format_result(result)
        self.assertIn("المصادر", rendered)


class TestNebiusRequestShape(unittest.TestCase):
    """Verify the exact HTTP shape sent to Nebius Token Factory (mock server)."""

    def test_chat_completions_shape(self):
        captured = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                captured["path"] = self.path
                captured["auth"] = self.headers.get("Authorization")
                captured["body"] = json.loads(
                    self.rfile.read(int(self.headers["Content-Length"]))
                )
                payload = json.dumps(
                    {"choices": [{"message": {"content": "ok"}}]}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            os.environ.pop("DIGER_AGENT_LLM", None)
            client = LLMClient(
                base_url=f"http://127.0.0.1:{server.server_port}/v1/",
                api_key="test-key",
                model="Qwen/Qwen3-30B-A3B-Instruct-2507",
            )
            self.assertEqual(client.chat("sys", "user"), "ok")
        finally:
            server.shutdown()
            os.environ["DIGER_AGENT_LLM"] = "stub"
        self.assertEqual(captured["path"], "/v1/chat/completions")
        self.assertEqual(captured["auth"], "Bearer test-key")
        self.assertEqual(captured["body"]["model"], "Qwen/Qwen3-30B-A3B-Instruct-2507")
        self.assertEqual(captured["body"]["messages"][0]["role"], "system")


class TestHostedBuild(unittest.TestCase):
    def test_build_and_compile(self):
        import build_hosted

        build_hosted.main()
        hosted = Path(__file__).parent.parent / "hosted_agent.py"
        source = hosted.read_text(encoding="utf-8")
        compile(source, str(hosted), "exec")  # syntax check
        self.assertIn("chat_protocol_spec", source)
        self.assertNotIn("from .", source)
        self.assertNotIn("luxor_runner", source)


if __name__ == "__main__":
    unittest.main()
