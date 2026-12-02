import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from golpograph.auth_proxy import AuthProxy
from golpograph.mock_engine import start_mock_engine
from golpograph.server import create_server


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    hdrs = dict(headers or {})
    payload = None
    if body is not None:
        payload = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=payload, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, resp.getheaders(), data


def jreq(port, method, path, body=None, headers=None):
    status, _, data = request(port, method, path, body, headers)
    return status, json.loads(data or b"{}")


class StudioServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.engine = start_mock_engine()
        cls.server = create_server("127.0.0.1", 0, Path(cls.tmp.name), demo_url=cls.engine.url)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.engine.shutdown()
        cls.tmp.cleanup()

    def wait_job(self, job_id, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            status, job = jreq(self.port, "GET", f"/api/jobs/{job_id}")
            if job["status"] != "running":
                return job
            time.sleep(0.1)
        self.fail("job did not finish")

    def test_index_and_static_assets_are_served_with_security_headers(self):
        status, headers, body = request(self.port, "GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"GolpoGraph", body)
        self.assertIn("content-security-policy", {k.lower() for k, _ in headers})
        for asset in ("/static/app.css", "/static/app.js", "/logo.svg"):
            self.assertEqual(request(self.port, "GET", asset)[0], 200, asset)

    def test_static_path_traversal_is_blocked(self):
        for path in ("/static/../server.py", "/static/..%2fserver.py", "/static/%2e%2e/__init__.py"):
            self.assertEqual(request(self.port, "GET", path)[0], 404, path)

    def test_bad_host_header_is_rejected(self):
        status, _, _ = request(self.port, "GET", "/api/info", headers={"Host": "evil.example.com"})
        self.assertEqual(status, 403)

    def test_foreign_origin_post_is_rejected(self):
        status, _ = jreq(self.port, "POST", "/api/connect", {"url": self.engine.url},
                         headers={"Origin": "https://evil.example.com"})
        self.assertEqual(status, 403)

    def test_connect_lists_voices(self):
        status, data = jreq(self.port, "POST", "/api/connect", {"url": self.engine.url})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertGreaterEqual(len(data["voices"]), 20)

    def test_connect_rejects_bad_urls_and_unreachable_hosts(self):
        self.assertEqual(jreq(self.port, "POST", "/api/connect", {"url": ""})[0], 400)
        self.assertEqual(jreq(self.port, "POST", "/api/connect", {"url": "http://169.254.169.254"})[0], 400)
        status, data = jreq(self.port, "POST", "/api/connect", {"url": "http://127.0.0.1:9"})
        self.assertEqual(status, 502)
        self.assertFalse(data["ok"])

    def test_generate_stream_takes_and_delete(self):
        status, data = jreq(self.port, "POST", "/api/generate", {
            "url": self.engine.url, "text": "হ্যালো বন্ধুরা!\n\nদ্বিতীয় অনুচ্ছেদ।", "voice": "Ahana",
            "lang": "bn", "pause_ms": 100, "max_chars": 300,
        })
        self.assertEqual(status, 202)
        job_id = data["job_id"]

        status, _, streamed = request(self.port, "GET", f"/api/jobs/{job_id}/stream")
        self.assertEqual(status, 200)
        self.assertGreater(len(streamed), 10_000)

        job = self.wait_job(job_id)
        self.assertEqual(job["status"], "done", job)
        self.assertTrue(job["filename"].startswith("golpograph_"))
        self.assertEqual(job["total_chunks"], 2)

        status, headers, wav = request(self.port, "GET", job["audio_url"])
        self.assertEqual(status, 200)
        self.assertTrue(wav.startswith(b"RIFF"))

        status, headers, part = request(self.port, "GET", job["audio_url"], headers={"Range": "bytes=0-99"})
        self.assertEqual((status, len(part)), (206, 100))

        status, takes = jreq(self.port, "GET", "/api/takes")
        match = [t for t in takes["takes"] if t["filename"] == job["filename"]]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0]["voice"], "Ahana")
        self.assertIn("হ্যালো", match[0]["text_preview"])

        self.assertEqual(jreq(self.port, "DELETE", f"/api/takes/{job['filename']}")[0], 200)
        self.assertEqual(request(self.port, "GET", job["audio_url"])[0], 404)

    def test_generate_validation(self):
        self.assertEqual(jreq(self.port, "POST", "/api/generate", {"url": self.engine.url, "text": "  "})[0], 400)
        self.assertEqual(jreq(self.port, "POST", "/api/generate",
                              {"url": self.engine.url, "text": "x", "lang": "xx"})[0], 400)
        self.assertEqual(jreq(self.port, "POST", "/api/generate", {"text": "hello"})[0], 400)

    def test_cancel_stops_job_and_it_stays_cancelled(self):
        slow = start_mock_engine(frame_delay=0.2)
        try:
            text = "\n\n".join(["এটি একটি দীর্ঘ বাক্য যা অনেক সময় নেবে।"] * 12)
            status, data = jreq(self.port, "POST", "/api/generate", {"url": slow.url, "text": text, "max_chars": 300})
            self.assertEqual(status, 202)
            time.sleep(0.3)
            self.assertEqual(jreq(self.port, "POST", f"/api/jobs/{data['job_id']}/cancel")[0], 200)
            time.sleep(1.0)
            self.assertEqual(jreq(self.port, "GET", f"/api/jobs/{data['job_id']}")[1]["status"], "cancelled")
        finally:
            slow.shutdown()

    def test_unknown_job_is_404_not_a_hang(self):
        self.assertEqual(jreq(self.port, "GET", "/api/jobs/nope")[0], 404)

    def test_clone_voice_flow_and_validation(self):
        bad = jreq(self.port, "POST", "/api/clone-voice",
                   {"url": self.engine.url, "voice_id": "../x", "ref_audio_b64": "AAAA", "ref_text": "t"})
        self.assertEqual(bad[0], 400)
        missing_text = jreq(self.port, "POST", "/api/clone-voice",
                            {"url": self.engine.url, "voice_id": "my_voice", "ref_audio_b64": "AAAA"})
        self.assertEqual(missing_text[0], 400)
        ok = jreq(self.port, "POST", "/api/clone-voice", {
            "url": self.engine.url, "voice_id": "my voice", "ref_audio_b64": "AAAA", "ref_text": "hello", "lang": "en",
        })
        self.assertEqual(ok[0], 200, ok)
        self.assertEqual(ok[1]["voice_id"], "my_voice")

    def test_preview_voice_returns_wav(self):
        status, _, wav = request(self.port, "POST", "/api/preview-voice",
                                 {"url": self.engine.url, "voice": "Anirban", "lang": "en"})
        self.assertEqual(status, 200)
        self.assertTrue(wav.startswith(b"RIFF"))

    def test_ping(self):
        status, data = jreq(self.port, "POST", "/api/ping", {"url": self.engine.url})
        self.assertTrue(data["ok"])

    def test_info_exposes_demo_url(self):
        status, data = jreq(self.port, "GET", "/api/info")
        self.assertEqual(data["demo_url"], self.engine.url)
        self.assertIn("bn", data["languages"])


class AuthProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = start_mock_engine()
        cls.proxy = AuthProxy(("127.0.0.1", 0), ("127.0.0.1", cls.engine.server_address[1]), "s3cret-token")
        cls.port = cls.proxy.server_address[1]
        threading.Thread(target=cls.proxy.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.proxy.shutdown()
        cls.proxy.server_close()
        cls.engine.shutdown()

    def test_requests_without_or_with_wrong_token_are_rejected(self):
        self.assertEqual(request(self.port, "GET", "/health")[0], 401)
        self.assertEqual(request(self.port, "GET", "/health", headers={"Authorization": "Bearer nope"})[0], 401)
        self.assertEqual(request(self.port, "GET", "/health", headers={"Authorization": "Basic s3cret-token"})[0], 401)

    def test_valid_token_is_forwarded_and_response_streams(self):
        auth = {"Authorization": "Bearer s3cret-token"}
        self.assertEqual(request(self.port, "GET", "/health", headers=auth)[0], 200)
        status, _, pcm = request(self.port, "POST", "/v1/audio/speech",
                                 {"input": "হ্যালো বন্ধুরা", "voice": "Anirban"}, headers=auth)
        self.assertEqual(status, 200)
        self.assertGreater(len(pcm), 5000)

    def test_only_api_paths_are_forwarded(self):
        auth = {"Authorization": "Bearer s3cret-token"}
        self.assertEqual(request(self.port, "GET", "/docs", headers=auth)[0], 404)
        self.assertEqual(request(self.port, "GET", "/etc/passwd", headers=auth)[0], 404)

    def test_empty_token_is_refused(self):
        with self.assertRaises(ValueError):
            AuthProxy(("127.0.0.1", 0), ("127.0.0.1", 1), "")

    def test_studio_can_talk_to_a_guarded_engine_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = create_server("127.0.0.1", 0, Path(tmp))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                port = server.server_address[1]
                url = f"http://127.0.0.1:{self.port}"
                self.assertEqual(jreq(port, "POST", "/api/connect", {"url": url})[0], 502)
                status, data = jreq(port, "POST", "/api/connect", {"url": url, "api_key": "s3cret-token"})
                self.assertEqual(status, 200, data)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
