"""A tiny fake Maya2 server for demos and tests (no GPU, no model download).

It speaks the same HTTP API as ``maya3.server`` but "speaks" with synthetic,
syllable-like tones. Use it to try the studio's UI offline::

    python -m golpograph --demo
"""

from __future__ import annotations

import argparse
import base64
import hmac
import json
import math
import struct
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .audio import SAMPLE_RATE

BUILTIN_VOICES = [
    ("Anirban", "male"), ("Ahana", "female"), ("Malini", "female"), ("Vaidehi", "female"),
    ("Charvi", "female"), ("Jahnavi", "female"), ("Nakul", "male"), ("Vasant", "male"),
    ("Siddhant", "male"), ("Satvik", "male"), ("Abhay", "male"), ("Nivedita", "female"),
    ("Ishwari", "female"), ("Ritvik", "male"), ("Vrinda", "female"), ("Sreekar", "male"),
    ("Kayal", "female"), ("Shaunak", "male"), ("Akshat", "male"), ("Tanushree", "female"),
]


def synth_tone_pcm(text: str, base_hz: float) -> bytes:
    """Return syllable-like PCM for ``text`` (about 14 characters per second)."""
    syllables = max(1, len(text) // 3)
    out = bytearray()
    for i in range(syllables):
        hz = base_hz * (1.0 + 0.18 * math.sin(i * 1.7))
        n = int(SAMPLE_RATE * 0.17)
        for k in range(n):
            env = math.sin(math.pi * k / n) ** 2
            out += struct.pack("<h", int(9000 * env * math.sin(2 * math.pi * hz * k / SAMPLE_RATE)))
        out += b"\x00\x00" * int(SAMPLE_RATE * 0.02)
    return bytes(out)


class MockEngineHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MockMaya/1.0"

    def log_message(self, *_args) -> None:  # keep test output quiet
        pass

    # -- helpers ---------------------------------------------------------
    def _json(self, status: int, data: dict) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        token = self.server.token  # type: ignore[attr-defined]
        if not token:
            return True
        supplied = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        return hmac.compare_digest(supplied.encode(), token.encode())

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length) or b"{}")

    # -- routes ----------------------------------------------------------
    def do_GET(self) -> None:
        if not self._authorized():
            return self._json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
        if self.path == "/health":
            return self._json(HTTPStatus.OK, {"status": "ok", "model": "mock-maya3"})
        if self.path == "/v1/voices":
            voices = [{"id": v, "mode": "icl_spk", "meta": {"gender": g}} for v, g in BUILTIN_VOICES]
            voices += [{"id": vid, "mode": "icl_spk", "meta": {}} for vid in self.server.cloned]  # type: ignore[attr-defined]
            return self._json(HTTPStatus.OK, {"voices": voices})
        self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        if not self._authorized():
            return self._json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
        try:
            body = self._body()
        except ValueError:
            return self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})

        if self.path == "/v1/voices":
            vid = str(body.get("voice_id") or "").strip()
            if not vid or not body.get("ref_audio_b64"):
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "voice_id and ref_audio_b64 required"})
            try:
                base64.b64decode(body["ref_audio_b64"], validate=True)
            except ValueError:
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "bad base64"})
            self.server.cloned[vid] = True  # type: ignore[attr-defined]
            return self._json(HTTPStatus.CREATED, {"id": vid, "mode": body.get("mode", "icl_spk")})

        if self.path == "/v1/audio/speech":
            text = str(body.get("input") or "")
            if not text.strip():
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "input is required"})
            if len(text) > 4000:
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "input too long"})
            voice = str(body.get("voice") or "Anirban")
            pcm = synth_tone_pcm(text, 110.0 + (sum(map(ord, voice)) % 140))
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "audio/pcm")
            self.send_header("X-Sample-Rate", str(SAMPLE_RATE))
            self.send_header("Content-Length", str(len(pcm)))
            self.end_headers()
            delay = self.server.frame_delay  # type: ignore[attr-defined]
            try:
                for off in range(0, len(pcm), 16384):
                    self.wfile.write(pcm[off : off + 16384])
                    if delay:
                        time.sleep(delay)
            except (BrokenPipeError, ConnectionError):
                self.close_connection = True  # client cancelled mid-stream
            return

        self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})


class MockEngine(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr: tuple[str, int], token: str | None = None, frame_delay: float = 0.0):
        super().__init__(addr, MockEngineHandler)
        self.token = token
        self.frame_delay = frame_delay
        self.cloned: dict[str, bool] = {}

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


def start_mock_engine(port: int = 0, token: str | None = None, frame_delay: float = 0.0) -> MockEngine:
    """Start a mock engine on a background thread and return it (``.shutdown()`` to stop)."""
    engine = MockEngine(("127.0.0.1", port), token=token, frame_delay=frame_delay)
    threading.Thread(target=engine.serve_forever, daemon=True).start()
    return engine


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the GolpoGraph mock TTS engine")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--token", default=None)
    args = parser.parse_args()
    engine = MockEngine(("127.0.0.1", args.port), token=args.token, frame_delay=0.05)
    print(f"Mock engine on {engine.url}")
    try:
        engine.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
