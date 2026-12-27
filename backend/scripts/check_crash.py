"""Kills the app in the middle of a TMS booking, starts it again, and checks that the parcel is
booked exactly once and the customer still hears "Done!". Two cases, at the same time:
  saved      the TMS saved the booking, but we died before its answer came
  not saved  we died before the TMS did anything
Everything is local: a pretend TMS, a temporary database and a real copy of the app that gets
killed. Uses the LLM twice.
    python scripts/check_crash.py"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "tests"))
from fake_tms import FakeTms  # noqa: E402

WAIT = 100  # seconds; the app retries unfinished updates about once a minute


class SlowTms(FakeTms):
    """The first booking hangs, so that there is a moment to kill the app."""

    def __init__(self, save_first: bool):
        super().__init__(1)
        self.save_first = save_first
        self.hanging = threading.Event()
        self.bookings: list[str] = []  # request number of every booking that arrived

    def answer(self, request: httpx.Request) -> httpx.Response | None:
        if not request.url.path.endswith("/reattempt"):
            return self(request)
        self.bookings.append(request.headers["Idempotency-Key"])
        if len(self.bookings) > 1:
            return self(request)
        if self.save_first:
            self(request)
        self.hanging.set()
        return None


def serve(tms: SlowTms) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def handle_any(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            answer = tms.answer(httpx.Request(self.command, f"http://tms{self.path}",
                                              headers=dict(self.headers), content=body))
            if answer is None:
                time.sleep(8)  # by then the app is dead
                return
            self.send_response(answer.status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer.content)))
            self.end_headers()
            self.wfile.write(answer.content)

        do_GET = do_POST = do_PATCH = do_PUT = handle_any

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def start_app(folder: str, tms_port: int, log) -> tuple[subprocess.Popen, str]:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = {**os.environ, "TMS_BASE_URL": f"http://127.0.0.1:{tms_port}", "RUN_WORKERS": "false",
           "DEMO_PAGE": "true", "DATABASE_URL": f"sqlite:///{Path(folder, 'crash.db').as_posix()}"}
    app = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.asgi:app", "--port", str(port)],
                           cwd=BACKEND, env=env, stdout=log, stderr=log)
    url = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            httpx.get(f"{url}/api/health")
            return app, url
        except httpx.TransportError:
            time.sleep(0.25)
    kill(app)
    raise RuntimeError("The app did not start")


def kill(app: subprocess.Popen) -> None:
    """Like pulling the plug: the app gets no chance to tidy up. On Windows, python.exe in a
    .venv only starts the real one, so the whole family has to go."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)
    else:
        app.kill()
    app.wait()


def check(name: str, save_first: bool) -> bool:
    tms = SlowTms(save_first)
    server = serve(tms)
    app = None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
            open(Path(folder, "app.log"), "w") as log:
        try:
            app, url = start_app(folder, server.server_port, log)
            chat = httpx.post(f"{url}/api/demo/chats", json={"reason_code": "CUSTOMER_NOT_REACHABLE"},
                              timeout=60).raise_for_status().json()["id"]
            address = f"/api/chat/{chat}"
            plan = httpx.post(f"{url}{address}/messages", json={"text": "any day is fine, in the evening"},
                              timeout=90).raise_for_status().json()["messages"]
            assert "Shall I confirm?" in plan[-1]["text"], plan

            def say_yes():
                try:
                    httpx.post(f"{url}{address}/messages", json={"text": "yes"}, timeout=60)
                except httpx.HTTPError:
                    pass  # we killed the app
            threading.Thread(target=say_yes, daemon=True).start()
            assert tms.hanging.wait(30), "the booking never reached the TMS"
            kill(app)
            saved_at_crash = [s["timeline"].count("reattempt") for s in tms.shipments.values()]

            app, url = start_app(folder, server.server_port, log)
            started, done = time.monotonic(), []
            while not done and time.monotonic() - started < WAIT:
                time.sleep(1)
                texts = [m["text"] for m in httpx.get(url + address).json()["messages"]]
                done = [t for t in texts if t.startswith("Done!")]
            waited = time.monotonic() - started
        finally:
            if app:
                kill(app)
            server.shutdown()
    booked = sum(s["timeline"].count("reattempt") for s in tms.shipments.values())
    ok = (sum(saved_at_crash) == int(save_first) and booked == 1 and len(done) == 1
          and len(tms.bookings) >= 2 and len(set(tms.bookings)) == 1)
    print(f"{'OK ' if ok else 'BAD'} {name}: sent {len(tms.bookings)} times with "
          f"{len(set(tms.bookings))} request number(s), booked {booked} time(s), "
          f"{len(done)} \"Done!\" message(s) {waited:.0f}s after the restart")
    return ok


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda case: check(*case), [("saved", True), ("not saved", False)]))
    print("ALL GOOD" if all(results) else "PROBLEM")
    sys.exit(not all(results))
