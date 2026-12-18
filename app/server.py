"""routing-lab: a thin proxy in front of the OpenRouter API for live routing demos.

The browser never sees the API key. The page posts chat requests here; this
process adds the key (read from a mounted Secret file or the environment),
asks OpenRouter for router metadata, and streams the SSE response back.

Only a fixed set of read/infer endpoints is proxied. Prompts are not logged;
one META line per completed request records requested model, served model,
provider and cost.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import re
import sys
import time
import threading
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UPSTREAM = os.environ.get("OPENROUTER_BASE", "https://openrouter.ai/api/v1").rstrip("/")
PORT = int(os.environ.get("ROUTING_LAB_PORT", "8080"))
STATIC = Path(__file__).parent / "static"
MAX_BODY = 512 * 1024
MAX_TOKENS_CAP = int(os.environ.get("ROUTING_LAB_MAX_TOKENS_CAP", "8192"))
TITLE = os.environ.get("ROUTING_LAB_TITLE", "OpenRouter Routing Lab")
REFERER = os.environ.get("ROUTING_LAB_REFERER", "https://routing-lab.ash4d.com")
CACHE_TTL = 600

SLUG_RE = re.compile(r"^[A-Za-z0-9._\-~]+/[A-Za-z0-9._\-~:]+$")
GEN_RE = re.compile(r"^[A-Za-z0-9_\-]{6,80}$")


def api_key() -> str:
    path = os.environ.get("OPENROUTER_API_KEY_FILE")
    if path and Path(path).is_file():
        return Path(path).read_text().strip()
    return os.environ.get("OPENROUTER_API_KEY", "").strip()


AUTH_FILE = os.environ.get("ROUTING_LAB_BASIC_AUTH_FILE")  # holds "user:password"
REALM = "OpenRouter Routing Lab"


def auth_expected() -> bytes | None:
    """The expected "user:password" bytes, b"" if auth is configured but the file
    is unreadable (fail closed), or None when auth is not configured at all."""
    if not AUTH_FILE:
        return None
    try:
        return Path(AUTH_FILE).read_text().strip().encode()
    except OSError:
        return b""


def upstream_headers(extra: dict | None = None) -> dict:
    h = {
        "Authorization": f"Bearer {api_key()}",
        "HTTP-Referer": REFERER,
        "X-OpenRouter-Title": TITLE,
        "User-Agent": "routing-lab/1.0",
    }
    if extra:
        h.update(extra)
    return h


_cache: dict[str, tuple[float, bytes]] = {}
_cache_lock = threading.Lock()


def cached_get(url: str) -> tuple[int, bytes]:
    now = time.time()
    with _cache_lock:
        hit = _cache.get(url)
        if hit and now - hit[0] < CACHE_TTL:
            return 200, hit[1]
    status, body = plain_get(url)
    if status == 200:
        with _cache_lock:
            _cache[url] = (now, body)
    return status, body


def plain_get(url: str) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers=upstream_headers())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # network trouble
        return 502, json.dumps({"error": {"message": f"upstream unreachable: {e}"}}).encode()


def slim_models(raw: bytes) -> bytes:
    data = json.loads(raw).get("data", [])
    out = []
    for m in data:
        p = m.get("pricing") or {}
        out.append({
            "id": m.get("id"),
            "name": m.get("name"),
            "ctx": m.get("context_length"),
            "in": p.get("prompt"),
            "out": p.get("completion"),
        })
    return json.dumps({"data": out}).encode()


class Handler(BaseHTTPRequestHandler):
    server_version = "routing-lab"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quieter access log, no query strings
        sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    # ---- helpers ---------------------------------------------------------
    def send_bytes(self, status: int, body: bytes, ctype="application/json", cache="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, obj):
        self.send_bytes(status, json.dumps(obj).encode())

    def authorized(self) -> bool:
        if urllib.parse.urlparse(self.path).path == "/healthz":
            return True
        want = auth_expected()
        if want is None:
            return True
        hdr = self.headers.get("Authorization", "")
        got = b""
        if hdr[:6].lower() == "basic ":
            try:
                got = base64.b64decode(hdr[6:].strip(), validate=True)
            except Exception:
                got = b""
        if want and got and hmac.compare_digest(got, want):
            return True
        body = b'{"error":{"message":"authentication required"}}'
        self.send_response(401)
        self.send_header("WWW-Authenticate", f'Basic realm="{REALM}", charset="UTF-8"')
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return False

    # ---- GET -------------------------------------------------------------
    def do_GET(self):
        if not self.authorized():
            return
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        path = u.path

        if path == "/healthz":
            return self.send_json(200, {"ok": True, "key": bool(api_key())})

        if path in ("/", "/index.html"):
            body = (STATIC / "index.html").read_bytes()
            return self.send_bytes(200, body, "text/html; charset=utf-8", "no-cache")

        if path == "/api/models":
            status, body = cached_get(f"{UPSTREAM}/models")
            if status == 200:
                body = slim_models(body)
            return self.send_bytes(status, body)

        if path == "/api/providers":
            status, body = cached_get(f"{UPSTREAM}/providers")
            return self.send_bytes(status, body)

        if path == "/api/endpoints":
            model = (q.get("model") or [""])[0].split(":")[0]
            if not SLUG_RE.match(model):
                return self.send_json(400, {"error": {"message": "bad model slug"}})
            status, body = cached_get(f"{UPSTREAM}/models/{model}/endpoints")
            return self.send_bytes(status, body)

        if path == "/api/generation":
            gid = (q.get("id") or [""])[0]
            if not GEN_RE.match(gid):
                return self.send_json(400, {"error": {"message": "bad generation id"}})
            status, body = plain_get(f"{UPSTREAM}/generation?id={urllib.parse.quote(gid)}")
            return self.send_bytes(status, body)

        if path == "/api/config":
            return self.send_json(200, {"title": TITLE, "max_tokens_cap": MAX_TOKENS_CAP, "key": bool(api_key())})

        return self.send_json(404, {"error": {"message": "not found"}})

    # ---- POST /api/chat --------------------------------------------------
    def do_POST(self):
        if not self.authorized():
            return
        if urllib.parse.urlparse(self.path).path != "/api/chat":
            return self.send_json(404, {"error": {"message": "not found"}})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self.send_json(413, {"error": {"message": "body missing or too large"}})
        try:
            body = json.loads(self.rfile.read(n))
        except Exception:
            return self.send_json(400, {"error": {"message": "invalid JSON"}})
        if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
            return self.send_json(400, {"error": {"message": "messages[] required"}})
        model = body.get("model")
        if model is not None and not (isinstance(model, str) and SLUG_RE.match(model)):
            return self.send_json(400, {"error": {"message": "bad model slug"}})
        if not api_key():
            return self.send_json(503, {"error": {"message": "no OpenRouter key mounted"}})

        mt = body.get("max_tokens")
        body["max_tokens"] = min(int(mt) if isinstance(mt, (int, float)) and mt > 0 else 1024, MAX_TOKENS_CAP)
        body["stream"] = True

        req = urllib.request.Request(
            f"{UPSTREAM}/chat/completions",
            data=json.dumps(body).encode(),
            method="POST",
            headers=upstream_headers({
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "X-OpenRouter-Metadata": "enabled",
            }),
        )
        t0 = time.time()
        try:
            resp = urllib.request.urlopen(req, timeout=600)
        except urllib.error.HTTPError as e:
            raw = e.read()
            sys.stderr.write(f"META status={e.code} requested={model}\n")
            return self.send_bytes(e.code, raw or b'{"error":{"message":"upstream error"}}')
        except Exception as e:
            return self.send_json(502, {"error": {"message": f"upstream unreachable: {e}"}})

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        served = provider = cost = None
        try:
            while True:
                line = resp.readline()
                if not line:
                    break
                self.wfile.write(line)
                if line.strip() == b"":
                    self.wfile.flush()
                if line.startswith(b"data: {"):
                    try:
                        ev = json.loads(line[6:])
                        served = ev.get("model") or served
                        provider = ev.get("provider") or provider
                        if ev.get("usage"):
                            cost = ev["usage"].get("cost", cost)
                    except Exception:
                        pass
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            resp.close()
            sys.stderr.write(
                f"META requested={model} served={served} provider={provider} "
                f"cost={cost} secs={time.time() - t0:.2f}\n"
            )


def main():
    if auth_expected() is None:
        sys.stderr.write("WARNING: no ROUTING_LAB_BASIC_AUTH_FILE; page is open to anyone who can reach it\n")
    elif not auth_expected():
        sys.stderr.write("ERROR: auth file unreadable; refusing all requests except /healthz\n")
    if not api_key():
        sys.stderr.write("WARNING: no OpenRouter key (OPENROUTER_API_KEY_FILE / OPENROUTER_API_KEY)\n")
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    sys.stderr.write(f"routing-lab listening on :{PORT}\n")
    srv.serve_forever()


if __name__ == "__main__":
    main()
