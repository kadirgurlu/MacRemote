"""Bounded subprocess bridge. Network clients cannot run arbitrary commands."""
from dataclasses import dataclass
import json
import queue
import struct
import subprocess
import threading
from pathlib import Path

MAX_FRAME = 8 * 1024 * 1024

@dataclass(frozen=True)
class Frame:
    jpeg: bytes
    number: int

def _read_exact(pipe, n):
    buf = bytearray()
    while len(buf) < n:
        block = pipe.read(n - len(buf))
        if not block:
            raise EOFError
        buf.extend(block)
    return bytes(buf)

class NativeBridge:
    def __init__(self, helper, width, fps, quality):
        self.process = subprocess.Popen(
            [str(Path(helper).resolve()), str(width), str(fps), str(quality)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None,
            bufsize=0, start_new_session=True,
        )
        self.latest = None
        self.queue = queue.Queue(maxsize=32)
        self.failed = threading.Event()
        self.closed = threading.Event()
        self.reader = threading.Thread(target=self._read, name="capture", daemon=True)
        self.writer = threading.Thread(target=self._write, name="input", daemon=True)
        self.reader.start()
        self.writer.start()

    def _read(self):
        seq = 0
        try:
            while not self.closed.is_set():
                size, = struct.unpack(">I", _read_exact(self.process.stdout, 4))
                if not 4 <= size <= MAX_FRAME:
                    raise ValueError("invalid frame size")
                data = _read_exact(self.process.stdout, size)
                if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
                    raise ValueError("invalid JPEG")
                seq += 1
                self.latest = Frame(data, seq)
        except (EOFError, OSError, ValueError):
            pass
        finally:
            self.failed.set()
            self.latest = None

    def _write(self):
        try:
            while True:
                try:
                    events = self.queue.get(timeout=0.25)
                except queue.Empty:
                    if self.closed.is_set() or self.failed.is_set():
                        break
                    continue
                if events is None:
                    break
                for event in events:
                    line = (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
                    # FileIO.write can perform partial writes on a pipe.
                    view = memoryview(line)
                    while view:
                        n = self.process.stdin.write(view)
                        if not n:
                            raise BrokenPipeError
                        view = view[n:]
        except (OSError, ValueError):
            self.failed.set()
        finally:
            try:
                self.process.stdin.close()
            except OSError:
                pass

    def frame(self):
        return None if self.failed.is_set() or self.process.poll() is not None else self.latest

    def input(self, events):
        if self.closed.is_set() or self.failed.is_set() or self.process.poll() is not None:
            raise RuntimeError("native helper is not available")
        try:
            self.queue.put_nowait(events)
        except queue.Full as exc:
            raise RuntimeError("native input queue full") from exc

    def release(self):
        # If the queue fills, stop accepting pending input. The native watchdog
        # and EOF release any held keys/buttons independently.
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break
        try:
            self.input([{"type": "release"}])
        except RuntimeError:
            self.closed.set()
            while True:
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    break
            try:
                self.queue.put_nowait(None)
            except queue.Full:
                pass

    def close(self):
        self.release()
        self.closed.set()
        try:
            self.queue.put_nowait(None)
        except queue.Full:
            pass
        self.writer.join(2)
        try:
            self.process.wait(3)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.reader.join(1)
        for stream in (self.process.stdin, self.process.stdout):
            try:
                stream.close()
            except OSError:
                pass

class DemoBridge:
    """Only a synthetic frame. No capture or input injection."""
    def __init__(self, path):
        self.data = Path(path).read_bytes()
        self.number = 0
        self.lock = threading.Lock()

    def frame(self):
        with self.lock:
            self.number += 1
            return Frame(self.data, self.number)

    def input(self, events):
        pass

    def release(self):
        pass

    def close(self):
        pass
