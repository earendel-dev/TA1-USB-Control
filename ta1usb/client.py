"""Control a separate TA1-USB worker from Python over JSON Lines."""

import json
import subprocess
import sys
import threading
from contextlib import suppress
from pathlib import Path


class RemoteError(RuntimeError):
    """An error returned by the device worker or raised by its transport."""


class Client:
    """Maintain a connection and release the worker when the context exits."""

    def __init__(self, device=0, backend="native", log=False, log_file=None, python=None, project=None, library=None):
        self.project = Path(project or Path(__file__).resolve().parent.parent)
        bundled = self.project / ("runtime/windows/python.exe" if sys.platform == "win32" else "runtime/linux/python/bin/python3")
        self.python = str(python or (bundled if bundled.is_file() else sys.executable))
        self.device, self.backend, self.log, self.log_file = device, backend, log, log_file
        self.library = library
        self.process = None
        self.lock = threading.RLock()
        self.counter = 0

    def open(self):
        with self.lock:
            if self.process is not None:
                if self.process.poll() is None:
                    return self
                self.close()
            args = [self.python, "-u", str(self.project / "main.py"), "--device", str(self.device), "--backend", self.backend]
            if self.log_file: args += ["--log-file", str(self.log_file)]
            elif self.log: args += ["--log"]
            if self.library: args += ["--library", str(self.library)]
            args += ["session"]
            self.process = subprocess.Popen(args, cwd=self.project, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=None, text=True, encoding="utf-8", bufsize=1,
                                            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
            try:
                ready = self._read()
                if ready.get("event") != "ready" or not ready.get("ok"):
                    raise RemoteError(ready.get("error", {}).get("message", str(ready)))
            except Exception:
                self.close()
                raise
        return self

    def __enter__(self): return self.open()

    def __exit__(self, *_): self.close()

    def _read(self):
        try:
            line = self.process.stdout.readline()
            if not line:
                raise RemoteError("The device worker exited or closed the connection")
            response = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RemoteError("Invalid response from the device worker") from exc
        if not isinstance(response, dict):
            raise RemoteError("Invalid response from the device worker")
        return response

    def execute(self, command, **params):
        with self.lock:
            if self.process is None: self.open()
            self.counter += 1
            request = {"id": self.counter, "command": command, "params": params}
            try:
                self.process.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
                self.process.stdin.flush()
                response = self._read()
                if response.get("id") != self.counter:
                    raise RemoteError("Received an out-of-order JSON Lines response")
            except OSError as exc:
                self.close()
                raise RemoteError("Lost the connection to the device worker") from exc
            except RemoteError:
                self.close()
                raise
            if not response.get("ok"):
                raise RemoteError(response.get("error", {}).get("message", str(response)))
            return response.get("result")

    def close(self):
        with self.lock:
            process, self.process = self.process, None
            if process is None: return
            try:
                if process.poll() is None:
                    process.stdin.write('{"id":"close","command":"close"}\n')
                    process.stdin.flush()
                    process.stdin.close()
                    process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                if process.poll() is None:
                    with suppress(ProcessLookupError):
                        process.kill()
                process.wait(timeout=5)
            finally:
                for pipe in (process.stdin, process.stdout):
                    if pipe and not pipe.closed:
                        with suppress(OSError):
                            pipe.close()
