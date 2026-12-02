"""Bearer-token reverse proxy that guards the TTS server behind a public tunnel.

``maya3.server`` has no authentication, and a Cloudflare quick tunnel makes it
reachable by anyone who learns the random URL. Run this proxy in front of it
(the Kaggle notebook does) so every request needs ``Authorization: Bearer <token>``::

    python -m golpograph.auth_proxy --listen-port 8081 --upstream 127.0.0.1:8080 --token SECRET

Only ``/health`` and ``/v1/...`` are forwarded; everything else is a 404. Response
bodies are streamed, so live PCM synthesis keeps working. Standard library only.
"""

from __future__ import annotations

import argparse
import hmac
import http.client
import json
import os
import secrets
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALLOWED_PREFIXES = ("/health", "/v1/")
MAX_BODY_BYTES = 40 * 1024 * 1024
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
    "trailers", "transfer-encoding", "upgrade", "host", "content-length", "authorization",
}


class AuthProxy(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, listen: tuple[str, int], upstream: tuple[str, int], token: str):
        if not token:
            raise ValueError("A non-empty token is required.")
        super().__init__(listen, _ProxyHandler)
        self.upstream = upstream
        self.token = token


class _ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "GolpoGraphAuthProxy/1.0"

    def log_message(self, *_args) -> None:
        pass

    def _reply(self, status: int, data: dict, extra: dict[str, str] | None = None) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization") or ""
        scheme, _, supplied = header.partition(" ")
        if scheme.lower() != "bearer":
            return False
        return hmac.compare_digest(supplied.strip().encode(), self.server.token.encode())  # type: ignore[attr-defined]

    def _forward(self) -> None:
        if not self._authorized():
            time.sleep(0.25)  # blunt brute-force attempts
            self._reply(HTTPStatus.UNAUTHORIZED, {"error": "Unauthorized: missing or wrong access token."},
                        {"WWW-Authenticate": "Bearer"})
            return
        path = self.path.split("?", 1)[0]
        if not path.startswith(ALLOWED_PREFIXES):
            self._reply(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY_BYTES:
            self._reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Request body too large"})
            return
        body = self.rfile.read(length) if length else None

        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
        host, port = self.server.upstream  # type: ignore[attr-defined]
        conn = http.client.HTTPConnection(host, port, timeout=600)
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in HOP_BY_HOP:
                    self.send_header(k, v)
            clen = resp.getheader("Content-Length")
            chunked = clen is None
            if clen is not None:
                self.send_header("Content-Length", clen)
            else:
                self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            while True:
                piece = resp.read1(65536)
                if not piece:
                    break
                if chunked:
                    self.wfile.write(f"{len(piece):x}\r\n".encode("ascii") + piece + b"\r\n")
                else:
                    self.wfile.write(piece)
                self.wfile.flush()
            if chunked:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except (OSError, http.client.HTTPException) as exc:
            try:
                self._reply(HTTPStatus.BAD_GATEWAY, {"error": f"Upstream unavailable: {exc}"})
            except OSError:
                self.close_connection = True
        finally:
            conn.close()

    do_GET = do_POST = do_DELETE = do_PUT = _forward


def parse_upstream(value: str) -> tuple[str, int]:
    host, _, port = value.rpartition(":")
    if not host or not port.isdigit():
        raise argparse.ArgumentTypeError("upstream must look like host:port, e.g. 127.0.0.1:8080")
    return host, int(port)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bearer-token auth proxy for maya3.server")
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=8081)
    parser.add_argument("--upstream", type=parse_upstream, default=("127.0.0.1", 8080))
    parser.add_argument("--token", default=os.environ.get("GOLPOGRAPH_TOKEN", ""),
                        help="Access token (or set GOLPOGRAPH_TOKEN); a random one is generated if omitted")
    args = parser.parse_args(argv)

    token = args.token or secrets.token_urlsafe(24)
    proxy = AuthProxy((args.listen_host, args.listen_port), args.upstream, token)
    if not args.token:
        print(f"Generated access token: {token}")
    print(f"Auth proxy listening on {args.listen_host}:{args.listen_port} -> {args.upstream[0]}:{args.upstream[1]}")
    try:
        proxy.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        proxy.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
