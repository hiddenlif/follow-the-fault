"""Tests for local web server static asset allowlist, security, and API routes."""
from __future__ import annotations

import http.client
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import server

ROOT = Path(__file__).resolve().parent
LINK_RE = re.compile(r"""(?:href|src)=["']([^"']+)["']""")


def _local_links(html_path: Path) -> list[str]:
    text = html_path.read_text(encoding="utf-8")
    links: list[str] = []
    for raw in sorted(set(LINK_RE.findall(text))):
        if raw.startswith(("#", "data:", "http://", "https://", "mailto:", "javascript:")):
            continue
        if "${" in raw:
            continue
        links.append(raw if raw.startswith("/") else "/" + raw)
    return links


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ftf-server-test-")
        cls.desk = server.Desk(Path(cls._tmp.name) / "desk")
        cls.httpd = server.DeskServer(0, cls.desk)
        cls.port = cls.httpd.server_port
        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.desk.closing.set()
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._thread.join(timeout=5)
        cls.desk.close()
        cls._tmp.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(server.HOST, self.port, timeout=10)
        try:
            req_headers = {"Host": f"{server.HOST}:{self.port}"}
            if headers:
                req_headers.update(headers)
            conn.request(method, path, body=body, headers=req_headers)
            resp = conn.getresponse()
            data = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, data
        finally:
            conn.close()

    def _post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        raw = json.dumps(payload).encode("utf-8")
        status, _, data = self._request(
            "POST",
            path,
            body=raw,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Origin": f"http://{server.HOST}:{self.port}",
            },
        )
        return status, json.loads(data.decode("utf-8"))

    def test_index_and_study_local_links_serve_200(self) -> None:
        expected_paths = {"/", "/index.html"}
        expected_paths.update(_local_links(ROOT / "index.html"))
        expected_paths.update(_local_links(ROOT / "STUDY.html"))
        self.assertGreaterEqual(len(expected_paths), 12)

        for path in sorted(expected_paths):
            with self.subTest(path=path):
                status, headers, data = self._request("GET", path)
                self.assertEqual(status, 200, f"expected 200 for {path}")
                self.assertGreater(len(data), 0, f"empty body for {path}")
                ext = ".html" if path == "/" else Path(path).suffix.lower()
                self.assertEqual(headers.get("content-type"), server.CONTENT_TYPES[ext])
                self.assertEqual(headers.get("x-content-type-options"), "nosniff")
                self.assertEqual(headers.get("accept-ranges"), "bytes")

    def test_additional_allowlisted_assets_and_query_stripping(self) -> None:
        cases = [
            ("/STUDY.html?section=results", "text/html; charset=utf-8"),
            ("/media/demo.vtt", "text/vtt; charset=utf-8"),
            ("/media/noon.svg", "image/svg+xml"),
            ("/media/evaluation.png", "image/png"),
            ("/evidence/trace.jsonl", "application/json; charset=utf-8"),
            ("/evidence/direct/summary.json?download=0", "application/json; charset=utf-8"),
        ]
        for path, expected_ct in cases:
            with self.subTest(path=path):
                status, headers, data = self._request("GET", path)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get("content-type"), expected_ct)
                self.assertGreater(len(data), 0)

    def test_range_requests_on_demo_video(self) -> None:
        full_bytes = (ROOT / "media" / "demo.mp4").read_bytes()
        status, headers, data = self._request(
            "GET", "/media/demo.mp4", headers={"Range": "bytes=0-1023"}
        )
        self.assertEqual(status, 206)
        self.assertEqual(headers.get("content-type"), "video/mp4")
        self.assertEqual(headers.get("accept-ranges"), "bytes")
        self.assertEqual(headers.get("content-range"), f"bytes 0-1023/{len(full_bytes)}")
        self.assertEqual(data, full_bytes[:1024])

        bad_status, _, _ = self._request(
            "GET", "/media/demo.mp4", headers={"Range": f"bytes={len(full_bytes) + 10}-"}
        )
        self.assertEqual(bad_status, 416)

    def test_security_negative_paths_return_404(self) -> None:
        blocked = [
            "/server.py",
            "/alk_local.py",
            "/.env",
            "/.git/HEAD",
            "/../WRITING_AND_STYLE_RULES.md",
            "/media/../../server.py",
            "/%2e%2e/server.py",
            "/evidence/../../server.py",
            "/media/%2e%2e/server.py",
            "/media/.hidden.png",
            "/requirements.txt",
            "/media/nonexistent.mp4",
            "/evidence/nonexistent.json",
        ]
        for path in blocked:
            with self.subTest(path=path):
                status, _, _ = self._request("GET", path)
                self.assertEqual(status, 404, f"expected 404 for {path}, got {status}")

    def test_symlink_escaping_base_dir_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ftf-symlink-test-") as tmp:
            root = Path(tmp) / "repo"
            outside = Path(tmp) / "secret.png"
            outside.write_bytes(b"secret")
            (root / "media").mkdir(parents=True)
            link = root / "media" / "escape.png"
            os.symlink(outside, link)
            with mock.patch.object(server, "BASE_DIR", root.resolve()):
                with self.assertRaises(server.ApiError) as ctx:
                    server.Handler._resolve_static("/media/escape.png")
                self.assertEqual(ctx.exception.status, 404)

    def test_api_routes_reject_get_with_405_and_work_on_post(self) -> None:
        for route in server.ROUTES:
            with self.subTest(route=route):
                status, _, _ = self._request("GET", route)
                self.assertEqual(status, 405)

        status, started = self._post_json(
            "/api/start", {"level": "easy", "family": 839479, "member": 0, "safety": False}
        )
        self.assertEqual(status, 200)
        self.assertIn("id", started)
        self.assertIn("frame", started)
        self.assertIsNone(started["result"])

        first_item = next(iter(started["frame"]["menu"]))
        status, stepped = self._post_json(
            "/api/step", {"id": started["id"], "action": {"get": first_item}}
        )
        self.assertEqual(status, 200)
        self.assertIn("frame", stepped)
        self.assertIn(first_item, stepped["frame"]["seen"])

        status, ran = self._post_json(
            "/api/run",
            {"level": "easy", "family": 839479, "member": 0, "agent": "primary", "safety": False},
        )
        self.assertEqual(status, 200)
        self.assertIsNotNone(ran["result"])
        self.assertTrue(ran["result"]["passed"])

        status, replayed = self._post_json("/api/replay", {"id": ran["id"]})
        self.assertEqual(status, 200)
        self.assertIsNotNone(replayed["result"])
        self.assertTrue(replayed["result"]["passed"])
        self.assertIn("alk_evals", ran)
        self.assertTrue(ran["alk_evals"]["all_local_passed"])
        self.assertIn("alk_evals", replayed)

    def test_request_only_agent_and_track05_report_route(self) -> None:
        status, ran = self._post_json(
            "/api/run",
            {"level": "easy", "family": 839479, "member": 0, "agent": "request_only", "safety": False},
        )
        self.assertEqual(status, 200)
        self.assertFalse(ran["result"]["passed"])
        self.assertIn("alk_evals", ran)
        names = {item["name"] for item in ran["alk_evals"]["alk_local_evals"]}
        self.assertEqual(names, {"json_schema", "contains_all", "contains_none"})

        r_status, r_headers, r_body = self._request("GET", "/evidence/track05/report.html")
        self.assertEqual(r_status, 200)
        self.assertEqual(r_headers.get("content-type"), "text/html; charset=utf-8")
        self.assertIn(b"Track 05 Three-Agent Verification", r_body)

        l_status, l_headers, l_body = self._request("GET", "/evidence/track05-llm/haiku55/report.html")
        self.assertEqual(l_status, 200)
        self.assertEqual(l_headers.get("content-type"), "text/html; charset=utf-8")
        self.assertIn(b"Track 05 Three-Agent Verification", l_body)


if __name__ == "__main__":
    unittest.main()
