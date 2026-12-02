"""GolpoGraph Voice Studio web server (standard library only).

Serves the studio UI, brokers requests to the remote Maya2 TTS endpoint, runs
generation jobs on background threads, streams live PCM to the browser and keeps
finished takes on disk.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, storyfolder, updater
from .audio import (
    SAMPLE_RATE,
    SAMPLE_WIDTH,
    clean_pcm_chunk,
    pcm_duration,
    pcm_to_wav_bytes,
    read_wav_pcm,
    silence,
    wav_duration,
    write_wav,
)
from .client import (
    LANGUAGES,
    TTSError,
    describe_connection_error,
    explain_http_error,
    http_json,
    iter_chunk_pcm_frames,
    synthesize_chunk_pcm,
    validate_base_url,
)
from .export import mp3_available, wav_to_mp3
from . import moods
from .moods import suggest_moods
from .projects import ProjectStore
from .subtitles import to_srt, to_vtt
from .text import apply_pronunciations, clean_pronunciations, split_script_into_chunks

log = logging.getLogger("golpograph")

STATIC_DIR = Path(__file__).resolve().parent / "static"
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.wav$")
SAFE_STATIC_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
}
CSP = (
    "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
MAX_JSON_BYTES = 40 * 1024 * 1024
MAX_SCRIPT_CHARS = 200_000
MAX_KEPT_JOBS = 60
PREVIEW_CACHE_SIZE = 64
TAKES_LIMIT = 200

PREVIEW_SAMPLES = {
    "bn": "হ্যালো, আমি গল্পগ্রাফ। এটি আমার কণ্ঠের একটি ছোট্ট নমুনা।",
    "en": "Hi there, this is a quick sample of my voice.",
    "hi": "नमस्ते, यह मेरी आवाज़ का एक छोटा सा नमूना है।",
    "mr": "नमस्कार, हा माझ्या आवाजाचा एक छोटासा नमुना आहे.",
    "gu": "નમસ્તે, આ મારા અવાજનો એક નાનો નમૂનો છે.",
    "pa": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ, ਇਹ ਮੇਰੀ ਆਵਾਜ਼ ਦਾ ਇੱਕ ਛੋਟਾ ਨਮੂਨਾ ਹੈ।",
    "ta": "வணக்கம், இது என் குரலின் ஒரு சிறிய மாதிரி.",
    "te": "నమస్కారం, ఇది నా స్వరం యొక్క చిన్న నమూనా.",
    "kn": "ನಮಸ್ಕಾರ, ಇದು ನನ್ನ ಧ್ವನಿಯ ಒಂದು ಚಿಕ್ಕ ಮಾದರಿ.",
    "ml": "നമസ്കാരം, ഇത് എന്റെ ശബ്ദത്തിന്റെ ഒരു ചെറിയ സാമ്പിളാണ്.",
    "or": "ନମସ୍କାର, ଏହା ମୋ ସ୍ୱରର ଏକ ଛୋଟ ନମୁନା।",
    "as": "নমস্কাৰ, এইটো মোৰ মাতৰ এটা সৰু নমুনা।",
}


def _clamp(value, lo, hi, default):
    try:
        return max(lo, min(hi, float(value)))
    except (TypeError, ValueError):
        return default


def _opt_int(value, lo, hi):
    if value in (None, ""):
        return None
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return None


class StudioState:
    """All mutable server state, so tests can run isolated instances."""

    def __init__(self, output_dir: Path, demo_url: str | None = None, lan: bool = False):
        self.output_dir = Path(output_dir).resolve()
        self.demo_url = demo_url
        self.lan = lan
        self.lock = threading.Lock()
        self.jobs: "OrderedDict[str, dict]" = OrderedDict()
        self.cancels: dict[str, threading.Event] = {}
        self.streams: dict[str, dict] = {}
        self.preview_lock = threading.Lock()
        self.preview_cache: "OrderedDict[tuple[str, str, str], bytes]" = OrderedDict()
        self.allowed_hosts = {"localhost", socket.gethostname().lower()}
        self.projects = ProjectStore(self.output_dir)
        self.update_info: dict = {"checked_at": None, "available": False, "current": __version__, "error": None}
        self.argv: list[str] | None = None  # set by main(): lets the UI restart the studio after an update

    # -- pronunciation dictionary ----------------------------------------
    @property
    def dictionary_path(self) -> Path:
        return self.output_dir / "pronunciations.json"

    def load_pronunciations(self) -> list[dict]:
        try:
            return clean_pronunciations(json.loads(self.dictionary_path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return []

    def save_pronunciations(self, entries) -> list[dict]:
        cleaned = clean_pronunciations(entries)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dictionary_path.with_name("pronunciations.json.tmp")
        tmp.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.dictionary_path)
        return cleaned

    # -- jobs ------------------------------------------------------------
    def new_job(self, voice: str) -> str:
        job_id = uuid.uuid4().hex
        with self.lock:
            self.cancels[job_id] = threading.Event()
            self.streams[job_id] = {"cond": threading.Condition(), "buffer": bytearray(), "finished": False}
            self.jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "voice": voice,
                "done_chunks": 0,
                "total_chunks": 1,
                "error": None,
                "audio_url": None,
                "download_url": None,
                "filename": None,
                "duration_s": None,
                "elapsed_s": None,
            }
            self._prune_locked()
        return job_id

    def update_job(self, job_id: str, *, force: bool = False, **fields) -> None:
        """Update a job; a finished job (cancelled/done/error) is never overwritten unless ``force``."""
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            if job["status"] != "running" and not force:
                return
            job.update(fields)

    def snapshot(self, job_id: str) -> dict | None:
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def _prune_locked(self) -> None:
        """Drop the oldest finished jobs (and their PCM buffers) beyond ``MAX_KEPT_JOBS``."""
        finished = [jid for jid, j in self.jobs.items() if j["status"] != "running"]
        for jid in finished[: max(0, len(self.jobs) - MAX_KEPT_JOBS)]:
            self.jobs.pop(jid, None)
            self.cancels.pop(jid, None)
            self.streams.pop(jid, None)
        # PCM buffers are the heavy part: keep only the few most recent finished ones.
        done_streams = [jid for jid, s in self.streams.items() if s.get("finished")]
        for jid in done_streams[:-3]:
            self.streams.pop(jid, None)

    def finish_stream(self, job_id: str) -> None:
        with self.lock:
            stream = self.streams.get(job_id)
        if stream is not None:
            with stream["cond"]:
                stream["finished"] = True
                stream["cond"].notify_all()
        with self.lock:
            self._prune_locked()

    @staticmethod
    def append_stream(stream: dict | None, data: bytes) -> None:
        if stream is None or not data:
            return
        with stream["cond"]:
            stream["buffer"].extend(data)
            stream["cond"].notify_all()

    # -- takes -----------------------------------------------------------
    def take_info(self, path: Path) -> dict:
        meta: dict = {}
        sidecar = path.with_suffix(".json")
        if sidecar.is_file():
            try:
                loaded = json.loads(sidecar.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except (OSError, ValueError):
                meta = {}
        stat = path.stat()
        voice = meta.get("voice")
        if not voice:
            parts = path.stem.split("_")  # <prefix>_<date>_<time>_<voice>_<id>
            voice = "_".join(parts[3:-1]) if len(parts) >= 5 else ""
        duration = meta.get("duration_s")
        if duration is None:
            duration = round(wav_duration(path) or 0.0, 2)
        name = path.name
        quoted = urllib.parse.quote(name)
        return {
            "filename": name,
            "voice": voice,
            "lang": meta.get("lang"),
            "text_preview": meta.get("text_preview", ""),
            "chars": meta.get("chars"),
            "duration_s": duration,
            "elapsed_s": meta.get("elapsed_s"),
            "title": meta.get("title", ""),
            "kind": meta.get("kind", "take"),
            "has_subtitles": bool(meta.get("segments")),
            "size_bytes": stat.st_size,
            "created": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            "audio_url": f"/api/audio/{quoted}",
            "download_url": f"/api/audio/{quoted}?download=1",
        }

    def list_takes(self) -> list[dict]:
        if not self.output_dir.is_dir():
            return []
        files = [p for p in self.output_dir.glob("*.wav") if SAFE_FILENAME_RE.match(p.name) and p.is_file()]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return [self.take_info(p) for p in files[:TAKES_LIMIT]]

    def read_meta(self, path: Path) -> dict:
        try:
            loaded = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
            return loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            return {}

    def mp3_path(self, wav: Path) -> Path:
        return self.output_dir / "mp3" / f"{wav.stem}.mp3"

    def write_take(self, filename: str, pcm: bytes, meta: dict) -> Path:
        """Save a finished take (WAV + JSON sidecar)."""
        out_path = self.output_dir / filename
        write_wav(out_path, pcm)
        try:
            out_path.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            log.warning("Could not write sidecar metadata for %s", filename)
        return out_path

    def resolve_take(self, filename: str) -> Path | None:
        if not SAFE_FILENAME_RE.match(filename):
            return None
        path = (self.output_dir / filename).resolve()
        if path.parent != self.output_dir or not path.is_file():
            return None
        return path


def _run_generation_job(state: StudioState, job_id: str, params: dict) -> None:
    """Synthesize chunks sequentially while feeding live 24 kHz PCM to stream listeners."""
    t_start = time.perf_counter()
    with state.lock:
        cancel = state.cancels.get(job_id)
        stream = state.streams.get(job_id)

    def cancelled() -> bool:
        return cancel is not None and cancel.is_set()

    try:
        base_url = validate_base_url(params["url"])
        api_key = params.get("api_key") or None
        text = params["text"]
        voice = params.get("voice") or "Anirban"
        lang = params.get("lang")
        lang = None if lang in (None, "", "auto") else lang
        max_chars = int(_clamp(params.get("max_chars"), 200, 4000, 1200))
        pause_ms = int(_clamp(params.get("pause_ms"), 0, 5000, 250))
        sampling = {
            "normalize": bool(params.get("normalize", True)),
            "seed": _opt_int(params.get("seed"), 0, 2**31 - 1),
            "temperature": _clamp(params.get("temperature"), 0.1, 1.5, None) if params.get("temperature") is not None else None,
            "top_k": _opt_int(params.get("top_k"), 1, 2048),
            "top_p": _clamp(params.get("top_p"), 0.01, 1.0, None) if params.get("top_p") is not None else None,
            "repetition_penalty": _clamp(params.get("repetition_penalty"), 0.0, 2.0, None)
            if params.get("repetition_penalty") is not None else None,
        }

        chunks = split_script_into_chunks(text, max_chars=max_chars)
        if not chunks:
            raise ValueError("Input script is empty.")
        state.update_job(job_id, total_chunks=len(chunks))

        gap = silence(pause_ms)
        tail_guard = int(SAMPLE_RATE * 0.32) * SAMPLE_WIDTH
        pcm_parts: list[bytes] = []
        segments: list[dict] = []
        pron = state.load_pronunciations() if params.get("use_dictionary", True) else []
        pcm_len = 0

        for idx, (chunk_text, is_para_end) in enumerate(chunks, start=1):
            if cancelled():
                return
            raw = bytearray()
            emitted = 0
            first_emit = True
            spoken_text = apply_pronunciations(chunk_text, pron)[:4000]

            for frame in iter_chunk_pcm_frames(
                base_url=base_url, text=spoken_text, voice=voice, lang=lang, api_key=api_key, **sampling
            ):
                if cancelled():
                    return
                raw.extend(frame)
                # Hold back a short tail so the trailing-burst remover can still act on it.
                if len(raw) - emitted > tail_guard:
                    safe_end = (len(raw) - tail_guard) & ~1
                    if safe_end > emitted:
                        piece = bytes(raw[emitted:safe_end])
                        if first_emit:
                            piece = clean_pcm_chunk(piece, fade_in_ms=10.0, fade_out_ms=0.0,
                                                    trim_trailing=False, suppress_mid=False)
                            first_emit = False
                        state.append_stream(stream, piece)
                        emitted = safe_end

            if len(raw) > emitted:
                tail = clean_pcm_chunk(bytes(raw[emitted:]), fade_in_ms=10.0 if first_emit else 0.0, fade_out_ms=15.0)
                state.append_stream(stream, tail)

            cleaned = clean_pcm_chunk(bytes(raw))
            pcm_parts.append(cleaned)
            segments.append({
                "text": chunk_text,
                "start": round(pcm_duration(pcm_len), 3),
                "end": round(pcm_duration(pcm_len + len(cleaned)), 3),
            })
            pcm_len += len(cleaned)

            if idx < len(chunks) and gap:
                pause = gap if is_para_end else gap[: (len(gap) // 2) & ~1]
                if pause:
                    pcm_parts.append(pause)
                    pcm_len += len(pause)
                    state.append_stream(stream, pause)

            state.update_job(job_id, done_chunks=idx)

        if cancelled():
            return

        combined = b"".join(pcm_parts)
        safe_voice = re.sub(r"[^A-Za-z0-9_-]+", "_", voice).strip("_") or "voice"
        stamp = time.strftime("%Y%m%d_%H%M%S")
        filename = f"golpograph_{stamp}_{safe_voice}_{job_id[:6]}.wav"
        duration_s = round(pcm_duration(len(combined)), 2)
        elapsed_s = round(time.perf_counter() - t_start, 2)
        state.write_take(filename, combined, {
            "kind": "take",
            "title": " ".join(str(params.get("title") or "").split())[:120],
            "voice": voice,
            "lang": lang or "auto",
            "text_preview": " ".join(text.split())[:160],
            "chars": len(text),
            "duration_s": duration_s,
            "elapsed_s": elapsed_s,
            "temperature": sampling["temperature"],
            "top_p": sampling["top_p"],
            "repetition_penalty": sampling["repetition_penalty"],
            "seed": sampling["seed"],
            "segments": segments,
        })

        quoted = urllib.parse.quote(filename)
        state.update_job(
            job_id,
            status="done",
            filename=filename,
            audio_url=f"/api/audio/{quoted}",
            download_url=f"/api/audio/{quoted}?download=1",
            duration_s=duration_s,
            elapsed_s=elapsed_s,
        )
    except (TTSError, ValueError) as exc:
        state.update_job(job_id, status="error", error=str(exc), elapsed_s=round(time.perf_counter() - t_start, 2))
    except Exception as exc:  # noqa: BLE001 - last-resort guard so a job can never hang "running"
        log.exception("Generation job %s crashed", job_id)
        state.update_job(job_id, status="error", error=f"Unexpected error: {exc}",
                         elapsed_s=round(time.perf_counter() - t_start, 2))
    finally:
        snap = state.snapshot(job_id)
        if snap and snap["status"] == "running":  # cancelled paths return early
            state.update_job(job_id, status="cancelled", elapsed_s=round(time.perf_counter() - t_start, 2))
        state.finish_stream(job_id)


class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"GolpoGraph/{__version__}"

    @property
    def state(self) -> StudioState:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - signature fixed by base class
        pass

    # -- plumbing --------------------------------------------------------
    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)

    def _send_json(self, status: int, data: dict | list) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_JSON_BYTES:
            raise ValueError("Invalid request body size.")
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Request body must be a JSON object.")
        return data

    def _request_allowed(self, check_origin: bool) -> bool:
        """Block DNS-rebinding (unexpected Host) and cross-site requests (foreign Origin)."""
        host_header = self.headers.get("Host") or ""
        hostname = (urllib.parse.urlsplit("//" + host_header).hostname or "").lower()
        host_ok = hostname in self.state.allowed_hosts
        if not host_ok:
            try:
                ipaddress.ip_address(hostname)
                host_ok = True
            except ValueError:
                host_ok = False
        if not host_ok:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Unexpected Host header."})
            return False
        origin = self.headers.get("Origin")
        if check_origin and origin is not None:
            if urllib.parse.urlsplit(origin).netloc.lower() != host_header.lower():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-origin requests are not allowed."})
                return False
        return True

    def _serve_bytes(self, body: bytes, content_type: str, cache: str = "no-cache") -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _serve_static(self, name: str) -> None:
        path = (STATIC_DIR / name).resolve()
        if not SAFE_STATIC_RE.match(name) or path.parent != STATIC_DIR or not path.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        ctype = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        self._serve_bytes(path.read_bytes(), ctype)

    def _serve_audio(self, path: Path, download: bool, ctype: str = "audio/wav") -> None:
        total = path.stat().st_size
        start, end, status = 0, total - 1, HTTPStatus.OK
        range_hdr = (self.headers.get("Range") or "").strip()
        if range_hdr.startswith("bytes=") and not download:
            first, _, last = range_hdr[6:].split(",")[0].strip().partition("-")
            try:
                if first:
                    start = int(first)
                    end = min(int(last), total - 1) if last else total - 1
                elif last:
                    start = max(0, total - int(last))
                if not 0 <= start <= end < total:
                    raise ValueError
                status = HTTPStatus.PARTIAL_CONTENT
            except ValueError:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{total}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-cache")
        self._security_headers()
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.end_headers()
        with path.open("rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                piece = fh.read(min(65536, remaining))
                if not piece:
                    break
                self.wfile.write(piece)
                remaining -= len(piece)

    def _stream_job_pcm(self, job_id: str, start_offset: int = 0) -> None:
        with self.state.lock:
            stream = self.state.streams.get(job_id)
        if stream is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Live audio stream not found"})
            return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Sample-Rate", str(SAMPLE_RATE))
        self.end_headers()

        cursor = max(0, start_offset & ~1)
        cond = stream["cond"]
        try:
            while True:
                chunk = b""
                with cond:
                    buf = stream["buffer"]
                    avail = (len(buf) - cursor) & ~1
                    if avail > 0:
                        chunk = bytes(buf[cursor : cursor + avail])
                        cursor += avail
                    done = bool(stream.get("finished")) and cursor >= (len(buf) & ~1)
                    if not chunk and not done:
                        cond.wait(timeout=0.5)
                        continue
                if chunk:
                    self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii") + chunk + b"\r\n")
                    self.wfile.flush()
                if done:
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                    break
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            self.close_connection = True

    # -- GET -------------------------------------------------------------
    def do_GET(self) -> None:
        if not self._request_allowed(check_origin=False):
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            return self._serve_static("index.html")
        if path in ("/logo.svg", "/favicon.svg"):
            return self._serve_static("logo.svg")
        if path.startswith("/static/"):
            return self._serve_static(path[len("/static/"):])

        if path == "/api/info":
            return self._send_json(HTTPStatus.OK, {
                "name": "GolpoGraph Voice Studio",
                "version": __version__,
                "demo_url": self.state.demo_url,
                "lan": self.state.lan,
                "output_dir": str(self.state.output_dir),
                "languages": LANGUAGES,
                "mp3": mp3_available(),
            })

        if path == "/api/takes":
            return self._send_json(HTTPStatus.OK, {"takes": self.state.list_takes()})

        if path == "/api/update":
            with self.state.lock:
                info = dict(self.state.update_info)
            info["disabled"] = updater.disabled()
            info["can_restart"] = self.state.argv is not None
            return self._send_json(HTTPStatus.OK, info)

        if path == "/api/pronunciations":
            return self._send_json(HTTPStatus.OK, {"entries": self.state.load_pronunciations()})

        if path == "/api/projects":
            return self._send_json(HTTPStatus.OK, {"projects": self.state.projects.list()})

        if path.startswith("/api/projects/"):
            doc = self.state.projects.get(path[len("/api/projects/"):].strip("/"))
            if doc is None:
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found"})
            return self._send_json(HTTPStatus.OK, doc)

        if path.startswith("/api/subtitles/"):
            return self._serve_subtitles(urllib.parse.unquote(path[len("/api/subtitles/"):].strip("/")),
                                         urllib.parse.parse_qs(parsed.query))

        if path.startswith("/api/jobs/") and path.endswith("/stream"):
            job_id = path[len("/api/jobs/"):-len("/stream")].strip("/")
            try:
                offset = int(urllib.parse.parse_qs(parsed.query).get("offset", ["0"])[0])
            except ValueError:
                offset = 0
            return self._stream_job_pcm(job_id, offset)

        if path.startswith("/api/jobs/"):
            snap = self.state.snapshot(path[len("/api/jobs/"):].strip("/"))
            if snap is None:
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Job not found"})
            return self._send_json(HTTPStatus.OK, snap)

        if path.startswith("/api/audio/"):
            filename = urllib.parse.unquote(path[len("/api/audio/"):].strip("/"))
            file_path = self.state.resolve_take(filename)
            if file_path is None:
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Audio file not found"})
            query = urllib.parse.parse_qs(parsed.query)
            download = query.get("download", ["0"])[0] == "1"
            if query.get("format", ["wav"])[0] == "mp3":
                try:
                    meta = self.state.read_meta(file_path)
                    mp3 = wav_to_mp3(file_path, self.state.mp3_path(file_path), title=meta.get("title") or "")
                except RuntimeError as exc:
                    return self._send_json(HTTPStatus.NOT_IMPLEMENTED, {"error": str(exc)})
                return self._serve_audio(mp3, download, ctype="audio/mpeg")
            return self._serve_audio(file_path, download)

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    # -- DELETE ----------------------------------------------------------
    def do_DELETE(self) -> None:
        if not self._request_allowed(check_origin=True):
            return
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/api/takes/"):
            filename = urllib.parse.unquote(path[len("/api/takes/"):].strip("/"))
            file_path = self.state.resolve_take(filename)
            if file_path is None:
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Take not found"})
            try:
                file_path.unlink()
                file_path.with_suffix(".json").unlink(missing_ok=True)
                self.state.mp3_path(file_path).unlink(missing_ok=True)
            except OSError as exc:
                return self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Could not delete: {exc}"})
            return self._send_json(HTTPStatus.OK, {"ok": True})
        if path.startswith("/api/projects/"):
            if not self.state.projects.delete(path[len("/api/projects/"):].strip("/")):
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found"})
            return self._send_json(HTTPStatus.OK, {"ok": True})
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    # -- POST ------------------------------------------------------------
    def do_POST(self) -> None:
        if not self._request_allowed(check_origin=True):
            return
        path = urllib.parse.urlparse(self.path).path

        if path.startswith("/api/jobs/") and path.endswith("/cancel"):
            job_id = path[len("/api/jobs/"):-len("/cancel")].strip("/")
            with self.state.lock:
                job = self.state.jobs.get(job_id)
                cancel = self.state.cancels.get(job_id)
            if job is None:
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Job not found"})
            if cancel is not None:
                cancel.set()
            self.state.update_job(job_id, status="cancelled")
            self.state.finish_stream(job_id)
            return self._send_json(HTTPStatus.OK, {"ok": True, "status": "cancelled"})

        try:
            body = self._read_json()
        except (ValueError, UnicodeDecodeError) as exc:
            return self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        if path.startswith("/api/projects/"):
            rest = path[len("/api/projects/"):].strip("/")
            project_id, _, action = rest.partition("/")
            try:
                if action == "export":
                    return self._api_export_project(project_id, body)
                if action == "save-folder":
                    return self._api_save_folder(project_id, body)
                if action == "":
                    return self._api_save_project(project_id, body)
            except KeyError:
                return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Project not found"})
            except ValueError as exc:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        handlers = {
            "/api/auto-mood": self._api_auto_mood,
            "/api/folder/scan": self._api_folder_scan,
            "/api/update/check": self._api_update_check,
            "/api/update/apply": self._api_update_apply,
            "/api/restart": self._api_restart,
            "/api/pronunciations": self._api_save_pronunciations,
            "/api/projects": self._api_create_project,
            "/api/connect": self._api_connect,
            "/api/ping": self._api_ping,
            "/api/clone-voice": self._api_clone_voice,
            "/api/preview-voice": self._api_preview_voice,
            "/api/generate": self._api_generate,
        }
        handler = handlers.get(path)
        if handler is None:
            return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
        try:
            handler(body)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        except TTSError as exc:
            self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": str(exc)})
        except OSError as exc:
            self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": describe_connection_error(exc)})

    @staticmethod
    def _endpoint(body: dict) -> tuple[str, str | None]:
        raw = (body.get("url") or "").strip()
        if not raw:
            raise ValueError("Connect to a server first: open Settings and paste the endpoint URL.")
        return validate_base_url(raw), (body.get("api_key") or "").strip() or None

    def _api_connect(self, body: dict) -> None:
        base_url, api_key = self._endpoint(body)
        status, health = http_json("GET", f"{base_url}/health", timeout=20, api_key=api_key)
        if status != 200:
            return self._send_json(HTTPStatus.BAD_GATEWAY,
                                   {"ok": False, "error": explain_http_error(status, health), "health": health})
        v_status, v_data = http_json("GET", f"{base_url}/v1/voices", timeout=20, api_key=api_key)
        voices = v_data.get("voices", []) if v_status == 200 else []
        self._send_json(HTTPStatus.OK, {"ok": True, "base_url": base_url, "health": health, "voices": voices})

    def _api_ping(self, body: dict) -> None:
        base_url, api_key = self._endpoint(body)
        t0 = time.perf_counter()
        status, data = http_json("GET", f"{base_url}/health", timeout=10, api_key=api_key)
        ms = round((time.perf_counter() - t0) * 1000)
        if status == 200:
            return self._send_json(HTTPStatus.OK, {"ok": True, "latency_ms": ms})
        self._send_json(HTTPStatus.OK, {"ok": False, "error": explain_http_error(status, data)})

    def _api_clone_voice(self, body: dict) -> None:
        base_url, api_key = self._endpoint(body)
        voice_id = re.sub(r"\s+", "_", (body.get("voice_id") or "").strip())
        ref_audio_b64 = (body.get("ref_audio_b64") or "").strip()
        ref_text = (body.get("ref_text") or "").strip()
        mode = (body.get("mode") or "icl_spk").strip().lower()
        if mode not in ("icl_spk", "icl", "spk"):
            mode = "icl_spk"
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", voice_id or ""):
            raise ValueError("Voice name must be 1-40 characters: letters, digits, '_' or '-'.")
        if not ref_audio_b64:
            raise ValueError("Reference audio is required.")
        if mode != "spk" and not ref_text:
            raise ValueError("The exact transcript is required for Best Accuracy (icl_spk / icl) modes.")

        payload = {
            "voice_id": voice_id,
            "ref_audio_b64": ref_audio_b64,
            "lang": body.get("lang") if body.get("lang") in LANGUAGES else "bn",
            "mode": mode,
            "replace": bool(body.get("replace", True)),
        }
        if ref_text:
            payload["ref_text"] = ref_text
        status, data = http_json("POST", f"{base_url}/v1/voices", payload=payload, timeout=120, api_key=api_key)
        if status not in (200, 201):
            return self._send_json(HTTPStatus.BAD_GATEWAY,
                                   {"ok": False, "error": explain_http_error(status, data), "detail": data})
        with self.state.preview_lock:
            for key in [k for k in self.state.preview_cache if k[0] == base_url and k[1] == voice_id]:
                del self.state.preview_cache[key]
        self._send_json(HTTPStatus.OK, {"ok": True, "voice_id": voice_id, "voice": data})

    def _api_preview_voice(self, body: dict) -> None:
        base_url, api_key = self._endpoint(body)
        voice = (body.get("voice") or "").strip()
        if not voice:
            raise ValueError("Voice is required.")
        lang = (body.get("lang") or "bn").strip().lower()
        lang = lang if lang in PREVIEW_SAMPLES else "bn"
        key = (base_url, voice, lang)
        with self.state.preview_lock:
            wav = self.state.preview_cache.get(key)
            if wav is not None:
                self.state.preview_cache.move_to_end(key)
        if wav is None:
            pcm = synthesize_chunk_pcm(
                base_url=base_url, text=PREVIEW_SAMPLES[lang], voice=voice, lang=lang, normalize=True,
                seed=42, temperature=0.85, top_k=None, top_p=0.95, repetition_penalty=0.8, api_key=api_key,
            )
            wav = pcm_to_wav_bytes(clean_pcm_chunk(pcm))
            with self.state.preview_lock:
                self.state.preview_cache[key] = wav
                while len(self.state.preview_cache) > PREVIEW_CACHE_SIZE:
                    self.state.preview_cache.popitem(last=False)
        self._serve_bytes(wav, "audio/wav", cache="no-store")

    def _serve_subtitles(self, filename: str, query: dict) -> None:
        wav = self.state.resolve_take(filename)
        if wav is None:
            return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Take not found"})
        segments = self.state.read_meta(wav).get("segments")
        if not segments:
            return self._send_json(HTTPStatus.NOT_FOUND, {"error": "This take has no timing data (it was made before subtitles existed)."})
        fmt = query.get("format", ["srt"])[0]
        if fmt == "vtt":
            body, ctype, ext = to_vtt(segments), "text/vtt; charset=utf-8", "vtt"
        else:
            body, ctype, ext = to_srt(segments), "application/x-subrip; charset=utf-8", "srt"
        raw = body.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Content-Disposition", f'attachment; filename="{wav.stem}.{ext}"')
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()
        self.wfile.write(raw)

    def _api_folder_scan(self, body: dict) -> None:
        try:
            result = storyfolder.scan(str(body.get("folder") or ""))
        except OSError as exc:
            raise ValueError(f"Could not read that folder: {exc}") from exc
        if not result["parts"]:
            raise ValueError("No voice.txt, voice2.txt ... files with text were found in that folder.")
        self._send_json(HTTPStatus.OK, result)

    def _api_save_folder(self, project_id: str, body: dict) -> None:
        doc = self.state.projects.get(project_id)
        if doc is None:
            raise KeyError(project_id)
        items, missing = [], []
        for number, scene in enumerate(doc.get("scenes") or [], start=1):
            wav = self.state.resolve_take(scene.get("take") or "")
            if wav is None:
                if (scene.get("text") or "").strip():
                    missing.append(number)
                continue
            try:
                mp3 = wav_to_mp3(wav, self.state.mp3_path(wav), title=scene.get("title") or "")
            except RuntimeError as exc:
                raise ValueError(str(exc)) from exc
            items.append({"index": number, "mp3": mp3, "text": scene.get("text", "")})
        if not items:
            raise ValueError("No scene has audio yet. Generate audio first.")
        try:
            result = storyfolder.save_voices(str(body.get("folder") or ""), items, overwrite=bool(body.get("overwrite")))
        except OSError as exc:
            raise ValueError(f"Could not write to that folder: {exc}") from exc
        result["missing"] = missing
        self._send_json(HTTPStatus.OK, {"ok": True, **result})

    def _api_update_check(self, body: dict) -> None:
        if updater.disabled():
            raise ValueError("Updates are turned off (GOLPOGRAPH_NO_UPDATE is set).")
        info = updater.check()
        with self.state.lock:
            self.state.update_info = info
        self._send_json(HTTPStatus.OK, {"ok": True, **info})

    def _api_update_apply(self, body: dict) -> None:
        if updater.disabled():
            raise ValueError("Updates are turned off (GOLPOGRAPH_NO_UPDATE is set).")
        try:
            result = updater.apply()
        except updater.UpdateError as exc:
            raise ValueError(str(exc)) from exc
        with self.state.lock:
            self.state.update_info = {**self.state.update_info, "available": False, "applied": True}
        self._send_json(HTTPStatus.OK, {"ok": True, "restart_needed": True, **result})

    def _api_restart(self, body: dict) -> None:
        argv = self.state.argv
        if argv is None:
            raise ValueError("Restart is only available when the studio was started with: python -m golpograph")
        self._send_json(HTTPStatus.OK, {"ok": True})
        threading.Thread(target=_restart_process, args=(argv,), daemon=True).start()

    def _api_auto_mood(self, body: dict) -> None:
        text = str(body.get("text") or "")
        if len(text) > MAX_SCRIPT_CHARS:
            raise ValueError(f"Script is too long ({len(text):,} characters; limit {MAX_SCRIPT_CHARS:,}).")
        self._send_json(HTTPStatus.OK, suggest_moods(
            text, force=bool(body.get("force")),
            allow=moods.TAGS if body.get("include_sad") else tuple(t for t in moods.TAGS if t != "sad")))

    def _api_save_pronunciations(self, body: dict) -> None:
        entries = self.state.save_pronunciations(body.get("entries"))
        self._send_json(HTTPStatus.OK, {"ok": True, "entries": entries})

    def _api_create_project(self, body: dict) -> None:
        doc = self.state.projects.create(str(body.get("name") or ""), str(body.get("voice") or ""), str(body.get("lang") or ""))
        self._send_json(HTTPStatus.CREATED, doc)

    def _api_save_project(self, project_id: str, body: dict) -> None:
        self._send_json(HTTPStatus.OK, self.state.projects.save(project_id, body))

    def _api_export_project(self, project_id: str, body: dict) -> None:
        doc = self.state.projects.get(project_id)
        if doc is None:
            raise KeyError(project_id)
        gap_ms = int(_clamp(body.get("gap_ms"), 0, 10_000, 700))
        gap = silence(gap_ms)
        pcm_parts: list[bytes] = []
        segments: list[dict] = []
        missing: list[str] = []
        pcm_len = 0
        scenes = doc.get("scenes") or []
        for number, scene in enumerate(scenes, start=1):
            wav = self.state.resolve_take(scene.get("take") or "")
            if wav is None:
                if (scene.get("text") or "").strip():
                    missing.append(str(number))
                continue
            pcm = read_wav_pcm(wav)
            meta = self.state.read_meta(wav)
            offset = pcm_duration(pcm_len)
            scene_segments = meta.get("segments") or [
                {"text": scene.get("text", ""), "start": 0.0, "end": pcm_duration(len(pcm))}]
            for seg in scene_segments:
                segments.append({"text": seg.get("text", ""),
                                 "start": round(offset + float(seg.get("start", 0)), 3),
                                 "end": round(offset + float(seg.get("end", 0)), 3)})
            pcm_parts.append(pcm)
            pcm_len += len(pcm)
            if gap and number < len(scenes):
                pcm_parts.append(gap)
                pcm_len += len(gap)
        if missing:
            raise ValueError("These scenes have no audio yet: " + ", ".join(missing) + ". Generate them first.")
        if not pcm_parts:
            raise ValueError("Nothing to export: generate audio for at least one scene first.")
        if pcm_parts[-1] is gap and gap:
            pcm_parts.pop()
            pcm_len -= len(gap)
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", doc.get("name", "")).strip("_")[:30] or "story"
        filename = f"golpograph_{time.strftime('%Y%m%d_%H%M%S')}_{slug}_story_{uuid.uuid4().hex[:6]}.wav"
        path = self.state.write_take(filename, b"".join(pcm_parts), {
            "kind": "story",
            "title": doc.get("name", ""),
            "voice": "multiple" if len({s.get("voice") for s in scenes}) > 1 else (scenes[0].get("voice") or doc.get("voice") or ""),
            "lang": doc.get("lang") or "auto",
            "text_preview": f"{len(scenes)} scenes",
            "chars": sum(len(s.get("text", "")) for s in scenes),
            "duration_s": round(pcm_duration(pcm_len), 2),
            "segments": segments,
        })
        self._send_json(HTTPStatus.OK, {"ok": True, "take": self.state.take_info(path)})

    def _api_generate(self, body: dict) -> None:
        self._endpoint(body)  # validates the URL
        text = (body.get("text") or "").strip()
        if not text:
            raise ValueError("Please enter some text to synthesize.")
        if len(text) > MAX_SCRIPT_CHARS:
            raise ValueError(f"Script is too long ({len(text):,} characters; limit {MAX_SCRIPT_CHARS:,}). Split it into parts.")
        lang = body.get("lang")
        if lang not in (None, "", "auto") and lang not in LANGUAGES:
            raise ValueError(f"Unsupported language code: {lang!r}")
        job_id = self.state.new_job(str(body.get("voice") or "Anirban"))
        threading.Thread(target=_run_generation_job, args=(self.state, job_id, body), daemon=True).start()
        self._send_json(HTTPStatus.ACCEPTED, {"job_id": job_id})


def _restart_process(argv: list[str]) -> None:
    """Start a fresh copy of the studio, then exit; the new copy waits for this port to be released."""
    time.sleep(0.7)
    args = [a for a in argv if a not in ("--update", "--no-browser")] + ["--no-browser"]
    env = dict(os.environ, GOLPOGRAPH_RESTARTED="1")
    subprocess.Popen(updater.relaunch_args(args), env=env)
    os._exit(0)


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr: tuple[str, int], state: StudioState):
        super().__init__(addr, StudioHandler)
        self.state = state


def create_server(host: str, port: int, output_dir: Path, demo_url: str | None = None, lan: bool = False) -> StudioServer:
    state = StudioState(output_dir, demo_url=demo_url, lan=lan)
    state.output_dir.mkdir(parents=True, exist_ok=True)
    return StudioServer((host, port), state)


def lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent; just selects the outbound interface
            return s.getsockname()[0]
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    from .mock_engine import start_mock_engine

    parser = argparse.ArgumentParser(prog="golpograph", description="GolpoGraph Voice Studio - free local TTS studio")
    parser.add_argument("--host", default="127.0.0.1", help="Interface to bind (default: 127.0.0.1, this PC only)")
    parser.add_argument("--lan", action="store_true", help="Listen on all interfaces so a phone on the same Wi-Fi can open the studio")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--output-dir", type=Path, default=None, help="Where finished WAV files are saved (default: ./outputs)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser automatically")
    parser.add_argument("--demo", action="store_true", help="Start a fake offline TTS engine so you can try the UI without a GPU")
    parser.add_argument("--no-update", action="store_true", help="Do not check GitHub for a newer version (same as GOLPOGRAPH_NO_UPDATE=1)")
    parser.add_argument("--update", action="store_true", help="Check for a newer version, install it, and exit")
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(raw_argv)

    if args.update:
        info = updater.check()
        if info["error"]:
            print(f"Could not check for updates: {info['error']}")
            return 1
        if not info["available"]:
            print(f"Already up to date (v{__version__}).")
            return 0
        try:
            updater.apply()
        except updater.UpdateError as exc:
            print(f"Update failed: {exc}")
            return 1
        print(f"Updated to v{info['latest']}. Start the studio again to use it.")
        return 0

    # Pick up new versions automatically: quick check at start, install, and relaunch once.
    auto_update = not args.no_update and not updater.disabled()
    if auto_update and not os.environ.get("GOLPOGRAPH_UPDATED") and not os.environ.get("GOLPOGRAPH_RESTARTED"):
        info = updater.check()
        if info["available"]:
            try:
                updater.apply()
                print(f"Updated GolpoGraph Voice Studio to v{info['latest']}. Restarting...")
                return subprocess.call(updater.relaunch_args(raw_argv), env=dict(os.environ, GOLPOGRAPH_UPDATED="1"))
            except updater.UpdateError as exc:
                print(f"A new version (v{info['latest']}) is available but could not be installed: {exc}")
        elif info["error"]:
            print(f"(Update check skipped: {info['error']})")

    output_dir = args.output_dir or Path(os.environ.get("GOLPOGRAPH_OUTPUT_DIR") or Path.cwd() / "outputs")
    host = "0.0.0.0" if args.lan else args.host
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    demo_url = None
    if args.demo:
        demo_url = start_mock_engine(frame_delay=0.08).url

    server = None
    deadline = time.time() + (20 if os.environ.get("GOLPOGRAPH_RESTARTED") else 0)
    while server is None:
        try:
            server = create_server(host, args.port, output_dir, demo_url=demo_url, lan=args.lan)
        except OSError:
            if time.time() >= deadline:
                raise
            time.sleep(0.4)  # the previous copy is still shutting down
    server.state.argv = raw_argv
    if auto_update:
        updater.start_background_checker(server.state)
    local_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    url = f"http://{local_host}:{args.port}"
    print(f"GolpoGraph Voice Studio {__version__}  ->  {url}")
    if args.lan:
        ip = lan_ip()
        if ip:
            print(f"On your phone (same Wi-Fi): http://{ip}:{args.port}")
        print("Note: --lan lets anyone on your network use the studio. Only use it on a network you trust.")
    if demo_url:
        print(f"Demo engine running at {demo_url} (offline, synthetic tones). Click 'Use demo engine' in Settings.")
    print(f"Generated WAV files are saved to: {server.state.output_dir}")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
