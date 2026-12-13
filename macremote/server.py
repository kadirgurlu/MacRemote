"""HTTPS-only private tablet server. Not a public internet service."""
import http.cookies
import http.server
import json
from pathlib import Path
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit, parse_qs

from .auth import COOKIE_NAME, MAX_AGE, PairingError
from .protocol import validate_batch
from .tls import authority

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    **{f"/icons/{p}": (f"icons/{p}", "image/png") for p in ("icon-192.png", "icon-512.png", "icon-maskable.png")},
}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")

class App:
    def __init__(self, hosts, port, bridge, sessions, web, demo=False, fps=10):
        self.allowed_hosts = {authority(h, port).lower() for h in hosts}
        if port == 443:
            self.allowed_hosts |= {f"{authority(h, port)}:443".lower() for h in hosts}
        self.bridge, self.sessions, self.demo = bridge, sessions, demo
        self.fps = fps
        self.static = {url: ((Path(web)/file).read_bytes(), ct) for url, (file, ct) in STATIC.items()}
        self.rate_lock = threading.Lock()
        self.rate_start = 0
        self.rate_count = 0

    def allow_input(self, n):
        with self.rate_lock:
            now = time.monotonic()
            if now - self.rate_start >= 1:
                self.rate_start, self.rate_count = now, 0
            if self.rate_count+n > 240:
                return False
            self.rate_count += n
            return True

class PrivateHTTPServer(http.server.ThreadingHTTPServer):
    """TLS handshake and request parsing occur in bounded worker threads."""
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, address, app, tls_context):
        self.app, self.tls_context = app, tls_context
        self.slots = threading.BoundedSemaphore(24)
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        wrapped = None
        try:
            request.settimeout(8)
            wrapped = self.tls_context.wrap_socket(request, server_side=True)
            wrapped.settimeout(10)
            self.finish_request(wrapped, client_address)
        except (OSError, ssl.SSLError, TimeoutError):
            pass
        finally:
            try:
                self.shutdown_request(wrapped if wrapped is not None else request)
            finally:
                self.slots.release()

class RequestError(Exception):
    def __init__(self, status, message, headers=()):
        super().__init__(message)
        self.status, self.headers = status, headers

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MacRemote/0.1.0"
    sys_version = ""

    @property
    def app(self):
        return self.server.app

    def log_message(self, *_):
        # Do not log URLs, codes, input or session identifiers.
        pass

    def _reply(self, status, data=b"", content_type="application/json; charset=utf-8", headers=()):
        self.send_response(status)
        for key, value in (
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("X-Frame-Options", "DENY"),
            ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", CSP),
            ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
            ("Cross-Origin-Resource-Policy", "same-origin"),
            ("Content-Type", content_type),
            ("Content-Length", str(len(data))),
            *headers,
        ):
            self.send_header(key, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if data and self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, status, data, headers=()):
        self._reply(status, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), headers=headers)

    def _one(self, name):
        values = self.headers.get_all(name, [])
        if len(values) > 1:
            raise RequestError(400, "duplicate header")
        return values[0] if values else ""

    def _check(self):
        host = self._one("Host")
        if host.lower() not in self.app.allowed_hosts:
            raise RequestError(421, "host not configured")
        if len(self.path) > 2048 or not self.path.startswith("/") or self.path.startswith("//"):
            raise RequestError(400, "invalid path")
        if self.headers.get("Transfer-Encoding"):
            raise RequestError(400, "transfer encoding is not supported")
        if sum(len(k)+len(v) for k,v in self.headers.items()) > 16384:
            raise RequestError(431, "headers too large")
        length = self._one("Content-Length")
        if self.command == "GET" and length not in ("", "0"):
            raise RequestError(400, "GET body not allowed")
        result = urlsplit(self.path)
        if result.scheme or result.netloc or result.fragment:
            raise RequestError(400, "invalid path")
        if result.path.startswith("/api/") and self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            raise RequestError(403, "cross-origin request")
        if self.command == "POST":
            if self._one("Origin") != "https://" + host:
                raise RequestError(403, "same-origin request required")
            if self._one("Content-Type").split(";", 1)[0].strip().lower() != "application/json":
                raise RequestError(415, "JSON required")
        return result

    def _body(self, limit):
        n_raw = self._one("Content-Length")
        if not re.fullmatch(r"[0-9]{1,8}", n_raw or ""):
            raise RequestError(411, "valid content length required")
        n = int(n_raw)
        if n > limit:
            raise RequestError(413, "request too large")
        try:
            raw = self.rfile.read(n)
            if len(raw) != n:
                raise ValueError
            # Strict JSON: reject NaN, Infinity and ambiguous duplicate fields.
            def reject_constant(_): raise ValueError("non-finite number")
            def object_pairs(pairs):
                d = {}
                for key, value in pairs:
                    if key in d: raise ValueError("duplicate JSON key")
                    d[key] = value
                return d
            return json.loads(raw.decode("utf-8"), parse_constant=reject_constant, object_pairs_hook=object_pairs)
        except (ValueError, UnicodeError, RecursionError):
            raise RequestError(400, "invalid JSON") from None

    def _token(self):
        try:
            c = http.cookies.SimpleCookie(self._one("Cookie"))
            token = c[COOKIE_NAME].value if COOKIE_NAME in c else ""
            return token if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) else ""
        except http.cookies.CookieError:
            return ""

    def _require(self):
        token = self._token()
        if not self.app.sessions.valid(token):
            raise RequestError(401, "pairing required")
        return token

    def _dispatch(self):
        try:
            url = self._check()
            if self.command == "GET":
                self._get(url)
            elif self.command == "POST":
                self._post(url)
            else:
                raise RequestError(405, "method not allowed", (("Allow", "GET, POST"),))
        except RequestError as e:
            # A rejected POST may still have an unread body. Close to prevent
            # interpreting it as the next HTTP request.
            self.close_connection = True
            self._json(e.status, {"error": str(e)}, headers=e.headers)
        except PairingError as e:
            self.close_connection = True
            extra = (("Retry-After", "60"),) if e.status == 429 else ()
            self._json(e.status, {"error": str(e)}, extra)
        except (ValueError, UnicodeError, RecursionError):
            self.close_connection = True
            self._json(400, {"error": "invalid request"})
        except (ConnectionError, TimeoutError, OSError):
            self.close_connection = True

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def do_HEAD(self):
        self._dispatch()

    def _get(self, url):
        if url.path in self.app.static:
            data, ct = self.app.static[url.path]
            self._reply(200, data, ct)
        elif url.path == "/api/status":
            self._require()
            self._json(200, {"paired": True, "ready": self.app.bridge.frame() is not None,
                             "demo": self.app.demo, "fpsTarget": self.app.fps, "version": "0.1.0"})
        elif url.path == "/api/frame":
            self._require()
            frame = self.app.bridge.frame()
            if frame is None:
                raise RequestError(503, "screen capture unavailable")
            headers = (("X-Frame-Number", str(frame.number)),)
            if parse_qs(url.query).get("after") == [str(frame.number)]:
                self._reply(204, headers=headers)
            else:
                self._reply(200, frame.jpeg, "image/jpeg", headers)
        else:
            raise RequestError(404, "not found")

    def _post(self, url):
        if url.query:
            raise RequestError(400, "unexpected query")
        if url.path == "/api/pair":
            obj = self._body(1024)
            if not isinstance(obj, dict) or set(obj) != {"code"} or not isinstance(obj["code"], str):
                raise RequestError(400, "invalid pairing request")
            code = obj["code"].strip()
            token = self.app.sessions.pair(code if re.fullmatch(r"[A-Za-z0-9_-]{24}", code) else "")
            cookie = f"{COOKIE_NAME}={token}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={MAX_AGE}"
            self._json(200, {"paired": True}, (("Set-Cookie", cookie),))
        elif url.path == "/api/input":
            token = self._require()
            events = validate_batch(self._body(65536))
            only_release = events == [{"type": "release"}]
            if not only_release and not self.app.allow_input(len(events)):
                raise RequestError(429, "input rate limited")
            def forward():
                if not only_release and self.app.bridge.frame() is None:
                    raise RequestError(503, "screen capture unavailable")
                try:
                    self.app.bridge.input(events)
                except RuntimeError:
                    self.app.bridge.release()
                    raise RequestError(503, "native input unavailable") from None
            if not self.app.sessions.authorized_call(token, forward):
                raise RequestError(401, "pairing required")
            self._reply(204)
        elif url.path == "/api/logout":
            if self._body(128) != {}:
                raise RequestError(400, "invalid logout")
            if not self.app.sessions.logout(self._token()):
                raise RequestError(401, "pairing required")
            self._reply(204, headers=(("Set-Cookie", f"{COOKIE_NAME}=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0"),))
        else:
            raise RequestError(404, "not found")
