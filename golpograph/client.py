"""Client for a Maya2 Native (``maya3.server``) TTS endpoint, plus a small CLI.

Standard library only. Supports health checks, listing voices, zero-shot voice
cloning and long-script chunked synthesis into a clean 24 kHz mono WAV file.

Environment variables (all optional)::

    GOLPOGRAPH_URL      base URL of the TTS server (legacy: MAYA_TTS_URL)
    GOLPOGRAPH_API_KEY  bearer token for the server / auth proxy
"""

from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterator

from .audio import (
    BYTES_PER_SECOND,
    clean_pcm_chunk,
    pcm_duration,
    silence,
    write_wav,
)
from .text import split_script_into_chunks

#: Language codes supported by Maya2 Native.
LANGUAGES = {
    "as": "Assamese",
    "bn": "Bengali",
    "en": "English",
    "gu": "Gujarati",
    "hi": "Hindi",
    "kn": "Kannada",
    "ml": "Malayalam",
    "mr": "Marathi",
    "or": "Odia",
    "pa": "Punjabi",
    "ta": "Tamil",
    "te": "Telugu",
}


class TTSError(RuntimeError):
    """A readable error raised when the TTS server cannot be used."""


def normalize_base_url(url: str) -> str:
    """Return ``url`` stripped, without a trailing slash and with a scheme."""
    url = (url or "").strip().rstrip("/")
    if not url:
        raise ValueError("Server URL is required.")
    if "://" in url and not url.startswith(("http://", "https://")):
        raise ValueError("Server URL must start with http:// or https://")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def validate_base_url(url: str) -> str:
    """Normalise ``url`` and reject values the studio should never connect to."""
    url = normalize_base_url(url)
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Server URL must look like https://your-tunnel.trycloudflare.com")
    if parts.username or parts.password:
        raise ValueError("Do not put credentials in the URL; use the access token field.")
    try:
        ip = ipaddress.ip_address(parts.hostname)
    except ValueError:
        ip = None
    if ip is not None and ip.is_link_local:
        raise ValueError("Link-local addresses (169.254.x.x) are not allowed.")
    return url


def auth_headers(api_key: str | None) -> dict[str, str]:
    key = (api_key or "").strip()
    return {"Authorization": f"Bearer {key}"} if key else {}


def explain_http_error(status: int, data: object) -> str:
    """Turn an HTTP failure from the server/tunnel into advice a person can act on."""
    detail = ""
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or "")
        elif err:
            detail = str(err)
        detail = detail or str(data.get("failed") or "")
    if status == 401:
        return "Access token rejected (HTTP 401). Copy the token printed by the notebook into Settings."
    if status in (502, 504, 521, 522, 523, 524, 530):
        return (
            f"The tunnel is offline or expired (HTTP {status}). "
            "Re-run the last notebook cell and paste the new URL."
        )
    if status == 503:
        return "The model is still loading or the server is busy (HTTP 503). Wait a moment and retry."
    if detail.lstrip().startswith("<"):  # an HTML error page from a proxy/CDN
        detail = ""
    return detail[:300] or f"Server returned HTTP {status}."


def describe_connection_error(exc: BaseException) -> str:
    reason = getattr(exc, "reason", exc)
    text = str(reason)
    if "getaddrinfo" in text or "Name or service not known" in text:
        return "Could not find that server. Check the URL for typos."
    if "timed out" in text:
        return "The server did not answer in time. Is the notebook still running?"
    return f"Could not reach the server: {text}"


def http_json(
    method: str,
    url: str,
    payload: dict | None = None,
    timeout: int = 60,
    api_key: str | None = None,
) -> tuple[int, dict]:
    """Send a JSON request and return ``(status, parsed_body)``. Never raises on HTTP errors."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json", **auth_headers(api_key)}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        status = exc.code
    try:
        parsed = json.loads(body) if body else {}
    except ValueError:
        parsed = {"error": body[:500]}
    return status, parsed if isinstance(parsed, dict) else {"data": parsed}


def check_health(base_url: str, api_key: str | None = None) -> tuple[int, dict]:
    return http_json("GET", f"{base_url}/health", timeout=20, api_key=api_key)


def fetch_voices(base_url: str, api_key: str | None = None) -> list[dict]:
    status, data = http_json("GET", f"{base_url}/v1/voices", timeout=30, api_key=api_key)
    if status != 200:
        raise TTSError(explain_http_error(status, data))
    voices = data.get("voices", [])
    return voices if isinstance(voices, list) else []


def register_voice(
    base_url: str,
    voice_id: str,
    ref_audio: bytes,
    ref_text: str | None,
    lang: str | None,
    mode: str = "icl_spk",
    replace: bool = True,
    api_key: str | None = None,
) -> dict:
    """Register a zero-shot cloned voice from reference audio bytes."""
    payload: dict = {
        "voice_id": voice_id,
        "ref_audio_b64": base64.b64encode(ref_audio).decode("ascii"),
        "mode": mode,
        "replace": replace,
    }
    if ref_text:
        payload["ref_text"] = ref_text
    if lang:
        payload["lang"] = lang
    status, data = http_json("POST", f"{base_url}/v1/voices", payload=payload, timeout=120, api_key=api_key)
    if status not in (200, 201):
        raise TTSError(explain_http_error(status, data))
    return data


def iter_chunk_pcm_frames(
    base_url: str,
    text: str,
    voice: str,
    lang: str | None,
    normalize: bool = True,
    seed: int | None = None,
    temperature: float | None = None,
    top_k: int | None = None,
    top_p: float | None = None,
    repetition_penalty: float | None = None,
    api_key: str | None = None,
    retries: int = 3,
    frame_bytes: int = 4096,
) -> Iterator[bytes]:
    """Stream sample-aligned 16-bit PCM frames from ``POST /v1/audio/speech``."""
    payload: dict = {
        "model": "maya3",
        "input": text,
        "voice": voice,
        "response_format": "pcm",
        "normalize": normalize,
    }
    optional = {
        "language": lang,
        "seed": seed,
        "temperature": temperature,
        "top_k": top_k,
        "top_p": top_p,
        "repetition_penalty": repetition_penalty,
    }
    payload.update({k: v for k, v in optional.items() if v is not None})

    body = json.dumps(payload).encode("utf-8")
    url = f"{base_url}/v1/audio/speech"

    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", **auth_headers(api_key)},
            method="POST",
        )
        yielded_any = False
        carry = b""
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                while True:
                    raw = resp.read1(frame_bytes) if hasattr(resp, "read1") else resp.read(frame_bytes)
                    if not raw:
                        break
                    data = carry + raw
                    even_len = len(data) & ~1
                    if even_len:
                        yielded_any = True
                        yield data[:even_len]
                    carry = data[even_len:]
                return
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(err_body)
            except ValueError:
                parsed = {"error": err_body}
            if exc.code in (502, 503, 504) and attempt < retries and not yielded_any:
                wait_s = 3 * attempt
                print(f"  Server busy (HTTP {exc.code}), retrying in {wait_s}s...", file=sys.stderr)
                time.sleep(wait_s)
                continue
            raise TTSError(explain_http_error(exc.code, parsed)) from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt < retries and not yielded_any:
                wait_s = 3 * attempt
                print(f"  Network error ({exc}), retrying in {wait_s}s...", file=sys.stderr)
                time.sleep(wait_s)
                continue
            raise TTSError(describe_connection_error(exc)) from exc

    raise TTSError("Exhausted retries.")


def synthesize_chunk_pcm(*args, **kwargs) -> bytes:
    """Collect :func:`iter_chunk_pcm_frames` into a single ``bytes`` object."""
    return b"".join(iter_chunk_pcm_frames(*args, **kwargs))


def synthesize_to_wav(
    base_url: str,
    text: str,
    output_path: Path,
    voice: str = "Anirban",
    lang: str | None = "bn",
    max_chars: int = 1200,
    pause_ms: int = 250,
    normalize: bool = True,
    seed: int | None = None,
    temperature: float | None = None,
    top_k: int | None = None,
    top_p: float | None = None,
    repetition_penalty: float | None = None,
    api_key: str | None = None,
) -> float:
    """Synthesize ``text`` to ``output_path`` and return the audio length in seconds."""
    chunks = split_script_into_chunks(text, max_chars=max_chars)
    if not chunks:
        raise ValueError("Input text is empty.")

    gap = silence(pause_ms)
    pcm_parts: list[bytes] = []
    t_start = time.perf_counter()
    print(f"Synthesizing {len(chunks)} chunk(s) with voice='{voice}', lang='{lang or 'auto'}'...")

    for i, (chunk_text, is_para_end) in enumerate(chunks, start=1):
        t0 = time.perf_counter()
        pcm = clean_pcm_chunk(
            synthesize_chunk_pcm(
                base_url=base_url,
                text=chunk_text,
                voice=voice,
                lang=lang,
                normalize=normalize,
                seed=seed,
                temperature=temperature,
                top_k=top_k,
                top_p=top_p,
                repetition_penalty=repetition_penalty,
                api_key=api_key,
            )
        )
        print(
            f"  [{i}/{len(chunks)}] {len(chunk_text)} chars -> "
            f"{pcm_duration(len(pcm)):.2f}s audio in {time.perf_counter() - t0:.2f}s"
        )
        pcm_parts.append(pcm)
        if i < len(chunks) and gap:
            pcm_parts.append(gap if is_para_end else gap[: (len(gap) // 2) & ~1])

    combined = b"".join(pcm_parts)
    write_wav(output_path, combined)
    seconds = len(combined) / BYTES_PER_SECOND
    print(f"Saved: {output_path} ({seconds:.2f}s audio, total time {time.perf_counter() - t_start:.2f}s)")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="golpograph-tts",
        description="GolpoGraph command-line client for a Maya2 Native TTS server.",
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("GOLPOGRAPH_URL") or os.environ.get("MAYA_TTS_URL", ""),
        help="Server base URL (or set GOLPOGRAPH_URL)",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("GOLPOGRAPH_API_KEY", ""),
        help="Access token printed by the notebook (or set GOLPOGRAPH_API_KEY)",
    )
    parser.add_argument("--health", action="store_true", help="Check server health")
    parser.add_argument("--list-voices", action="store_true", help="List available voices")

    clone = parser.add_argument_group("voice cloning")
    clone.add_argument("--clone-voice", metavar="VOICE_ID", help="Register a new cloned voice ID")
    clone.add_argument("--ref-audio", type=Path, help="Reference WAV/FLAC audio (3-10 s)")
    clone.add_argument("--ref-text", help="Exact transcript of the reference audio")
    clone.add_argument("--clone-mode", default="icl_spk", choices=["icl_spk", "icl", "spk"])
    clone.add_argument("--replace", action="store_true", help="Overwrite an existing cloned voice")

    synth = parser.add_argument_group("synthesis")
    synth.add_argument("--text", help="Text to synthesize")
    synth.add_argument("--input-file", type=Path, help="UTF-8 .txt script file")
    synth.add_argument("--output", "-o", type=Path, default=Path("output.wav"), help="Output WAV path")
    synth.add_argument("--voice", default="Anirban", help="Voice name, e.g. Anirban, Ahana, Malini, Vaidehi")
    synth.add_argument("--lang", default="bn", help="Language code (bn, en, hi, ...) or 'auto'")
    synth.add_argument("--max-chars", type=int, default=1200, help="Max characters per chunk (server max 4000)")
    synth.add_argument("--pause-ms", type=int, default=250, help="Silence between paragraphs in ms")
    synth.add_argument("--no-normalize", action="store_true", help="Disable server-side text normalisation")
    synth.add_argument("--seed", type=int, help="Fixed random seed")
    synth.add_argument("--temperature", type=float, help="Sampling temperature (0.1..1.5)")
    synth.add_argument("--top-k", type=int, help="Sampling top_k (1..2048)")
    synth.add_argument("--top-p", type=float, help="Sampling top_p (0..1]")
    synth.add_argument("--repetition-penalty", type=float, help="Repetition penalty")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.url:
        parser.error("Provide --url https://xxxx.trycloudflare.com or set GOLPOGRAPH_URL")

    try:
        base_url = validate_base_url(args.url)
        api_key = args.api_key or None

        if args.health:
            status, data = check_health(base_url, api_key)
            print(f"Health HTTP {status}:")
            print(json.dumps(data, indent=2, ensure_ascii=False))
            return 0 if status == 200 else 1

        if args.list_voices:
            voices = fetch_voices(base_url, api_key)
            print(f"Available voices ({len(voices)}):")
            for v in voices:
                meta = v.get("meta") or {}
                extra = ", ".join(str(x) for x in (meta.get("gender"), meta.get("age"), meta.get("description")) if x)
                print(f"  - {v.get('id', ''):<14} [{v.get('mode', '')}] {extra}")
            return 0

        lang = None if args.lang == "auto" else args.lang

        if args.clone_voice:
            if not args.ref_audio or not args.ref_audio.is_file():
                parser.error("--clone-voice requires --ref-audio pointing to an existing WAV/FLAC file")
            result = register_voice(
                base_url,
                args.clone_voice,
                args.ref_audio.read_bytes(),
                args.ref_text,
                lang,
                args.clone_mode,
                args.replace,
                api_key,
            )
            print("Voice registered successfully:")
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0

        if args.input_file:
            text = args.input_file.read_text(encoding="utf-8-sig")
        elif args.text:
            text = args.text
        else:
            parser.error("Provide --text or --input-file (or --health / --list-voices / --clone-voice)")

        synthesize_to_wav(
            base_url=base_url,
            text=text,
            output_path=args.output,
            voice=args.voice,
            lang=lang,
            max_chars=args.max_chars,
            pause_ms=args.pause_ms,
            normalize=not args.no_normalize,
            seed=args.seed,
            temperature=args.temperature,
            top_k=args.top_k,
            top_p=args.top_p,
            repetition_penalty=args.repetition_penalty,
            api_key=api_key,
        )
        return 0
    except (TTSError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"Error: {describe_connection_error(exc)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
