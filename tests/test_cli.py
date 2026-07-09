from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
import sys
import threading
import unittest
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from offline_knowledge_agent.cli import run


FIXTURE_CATALOG = Path(__file__).parent / "fixtures" / "catalog.json"


class FakeKiwixHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/suggest":
            self._json(
                [
                    {
                        "value": "Raspberry Pi",
                        "label": "&lt;b&gt;Raspberry&lt;/b&gt; Pi",
                        "kind": "path",
                        "path": "Raspberry_Pi",
                    }
                ]
            )
            return
        if parsed.path == "/search":
            content = query.get("content", ["sample"])[0]
            self._html(
                f"""
                <html><body>
                  <div class="header">Results <b>1-1</b> of <b>1</b> for <b>"Raspberry Pi"</b></div>
                  <div class="results">
                    <ul>
                      <li>
                        <a href="/{content}/Raspberry_Pi">Raspberry Pi</a>
                        <cite>Small <b>computer</b> fixture.</cite>
                        <div class="book-title">from Sample Reference</div>
                        <div class="informations">42 words</div>
                      </li>
                    </ul>
                  </div>
                </body></html>
                """
            )
            return
        if parsed.path == "/sample/Raspberry_Pi":
            self._html(
                """
                <html>
                  <head>
                    <title>Raspberry Pi</title>
                    <link rel="canonical" href="https://example.invalid/wiki/Raspberry_Pi">
                  </head>
                  <body>
                    <span class="kiwix">toolbar noise</span>
                    <main>
                      <h1>Raspberry Pi</h1>
                      <p>Raspberry Pi is a small computer.</p>
                      <script>hidden()</script>
                    </main>
                  </body>
                </html>
                """
            )
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return

    def _json(self, payload: object) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _html(self, payload: str) -> None:
        body = payload.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeKiwixHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def test_catalog_lists_archives(self) -> None:
        code, stdout, stderr = self._run("--catalog", str(FIXTURE_CATALOG), "catalog")

        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["context"]["archive_count"], 2)
        self.assertEqual(payload["archives"][0]["checksum_sha256"], "a" * 64)

    def test_missing_archive_is_json_error(self) -> None:
        code, stdout, stderr = self._run("--catalog", str(FIXTURE_CATALOG), "catalog", "--archive", "missing.zim")

        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        payload = json.loads(stderr)
        self.assertFalse(payload["ok"])
        self.assertIn("archive not found", payload["error"])

    def test_suggest_returns_provenance(self) -> None:
        code, stdout, stderr = self._run(
            "--catalog",
            str(FIXTURE_CATALOG),
            "--kiwix-base-url",
            self.base_url,
            "suggest",
            "--archive",
            "sample",
            "--term",
            "Raspberry",
        )

        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["retrieval"]["mode"], "kiwix_suggest_json")
        self.assertEqual(payload["archive"]["filename"], "sample_en_all_maxi_2026-01.zim")
        self.assertEqual(payload["suggestions"][0]["article_path"], "Raspberry_Pi")

    def test_search_parses_results_and_warns_without_full_text_index(self) -> None:
        code, stdout, stderr = self._run(
            "--catalog",
            str(FIXTURE_CATALOG),
            "--kiwix-base-url",
            self.base_url,
            "search",
            "--archive",
            "qa",
            "--query",
            "Raspberry Pi",
        )

        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["result_window"]["reported_total"], 1)
        self.assertEqual(payload["results"][0]["article_path"], "Raspberry_Pi")
        self.assertEqual(payload["results"][0]["word_count"], 42)
        self.assertEqual(len(payload["retrieval"]["warnings"]), 1)

    def test_article_extracts_text(self) -> None:
        code, stdout, stderr = self._run(
            "--catalog",
            str(FIXTURE_CATALOG),
            "--kiwix-base-url",
            self.base_url,
            "article",
            "--archive",
            "sample",
            "--path",
            "Raspberry_Pi",
            "--max-chars",
            "200",
        )

        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["article"]["html_title"], "Raspberry Pi")
        self.assertEqual(payload["article"]["canonical_url"], "https://example.invalid/wiki/Raspberry_Pi")
        self.assertIn("small computer", payload["article"]["text"])
        self.assertNotIn("toolbar noise", payload["article"]["text"])

    def test_empty_search_query_is_json_error(self) -> None:
        code, stdout, stderr = self._run(
            "--catalog",
            str(FIXTURE_CATALOG),
            "--kiwix-base-url",
            self.base_url,
            "search",
            "--archive",
            "sample",
            "--query",
            "",
        )

        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        payload = json.loads(stderr)
        self.assertIn("missing search term", payload["error"])

    def _run(self, *args: str) -> tuple[int, str, str]:
        stdout = StringIO()
        stderr = StringIO()
        code = run(list(args), stdout=stdout, stderr=stderr, environ={}, cwd=Path("/tmp/no-config"))
        return code, stdout.getvalue(), stderr.getvalue()


if __name__ == "__main__":
    unittest.main()
