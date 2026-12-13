"""Single-controller, ephemeral pairing. Never persist codes or session tokens."""
import hashlib
import hmac
import secrets
import threading
import time

COOKIE_NAME = "__Host-macremote"
MAX_AGE = 8 * 60 * 60
IDLE_TIMEOUT = 5 * 60

def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).digest()

class PairingError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status

class Sessions:
    def __init__(self, release, announce=print, clock=time.monotonic):
        self.lock = threading.RLock()
        self.release = release
        self.announce = announce
        self.clock = clock
        self.code_hash = None
        self.session_hash = None
        self.expires = self.last = self.attempt_window = self.attempts = 0
        self.stopped = False
        self._rotate()

    def _rotate(self):
        code = secrets.token_urlsafe(18)
        self.code_hash = _hash(code)
        self.announce(f"\nEşleştirme kodu (tek kullanımlık): {code}\nYalnızca kendi tabletinizde kullanın.\n")

    def _end(self):
        self.session_hash = None
        self.release()
        if not self.stopped:
            self.announce("Oturum sonlandırıldı. Yeni kod:")
            self._rotate()

    def _expire(self, now):
        if self.session_hash is not None and (now >= self.expires or now - self.last >= IDLE_TIMEOUT):
            self._end()

    def pair(self, code):
        with self.lock:
            now = self.clock()
            self._expire(now)
            if self.stopped:
                raise PairingError(503, "server stopping")
            if self.session_hash is not None:
                raise PairingError(409, "another controller connected")
            if now - self.attempt_window >= 60:
                self.attempt_window, self.attempts = now, 0
            if self.attempts >= 5:
                raise PairingError(429, "try again in one minute")
            self.attempts += 1
            if self.code_hash is None or not hmac.compare_digest(self.code_hash, _hash(code)):
                raise PairingError(401, "invalid pairing code")
            token = secrets.token_urlsafe(32)
            self.session_hash, self.code_hash = _hash(token), None
            self.last, self.expires = now, now + MAX_AGE
            self.announce("Tablet eşleştirildi. Kontrol açık. Erişimi durdurmak için Ctrl+C.")
            return token

    def _valid(self, token):
        now = self.clock()
        self._expire(now)
        if self.stopped or self.session_hash is None or not token:
            return False
        if not hmac.compare_digest(self.session_hash, _hash(token)):
            return False
        self.last = now
        return True

    def valid(self, token):
        with self.lock:
            return self._valid(token)

    def authorized_call(self, token, callback):
        """Serialize forwarding with expiration and logout."""
        with self.lock:
            if not self._valid(token):
                return False
            callback()
            return True

    def logout(self, token):
        with self.lock:
            if not self._valid(token):
                return False
            self._end()
            return True

    def tick(self):
        with self.lock:
            self._expire(self.clock())

    def stop(self):
        with self.lock:
            if self.stopped:
                return
            self.stopped = True
            self.session_hash = self.code_hash = None
            self.release()
