import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "scripts" / "smoke.py"
WORKFLOW = ROOT / ".github" / "workflows" / "smoke.yml"
MAIN = ROOT / "main.py"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_smoke(url: str, timeout: float = 5.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SMOKE), "--url", url, "--timeout", str(timeout)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def wait_http(url: str, process: subprocess.Popen, log_path: Path) -> None:
    deadline = time.time() + 8
    while time.time() < deadline:
        if process.poll() is not None:
            raise AssertionError(f"server exited {process.returncode}: {log_path.read_text(encoding='utf-8')}")
        try:
            with socket.create_connection(("127.0.0.1", int(url.rsplit(":", 1)[1])), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise AssertionError(f"server did not listen: {log_path.read_text(encoding='utf-8')}")


def stop_process(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


class BrokenHandler(BaseHTTPRequestHandler):  # pylint: disable=invalid-name
    """HTTP server that answers every GET with the wrong body."""

    def do_GET(self):  # pylint: disable=invalid-name
        body = b"not the pnp server\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        return


class RecordingHandler(BaseHTTPRequestHandler):  # pylint: disable=invalid-name
    """HTTP server that returns the healthy smoke bodies and records methods."""

    methods = []

    def do_GET(self):  # pylint: disable=invalid-name
        type(self).methods.append(("GET", self.path))
        if self.path == "/":
            body = b"Open PnP Server\n"
        elif self.path == "/pnp/HELLO":
            body = b""
        elif self.path == "/status":
            body = b"[]\n"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # pylint: disable=invalid-name
        type(self).methods.append(("POST", self.path))
        self.send_error(405)

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        return


class SmokeGuardTests(unittest.TestCase):
    """Keep the smoke workflow and script from disappearing unnoticed."""

    def test_workflow_installs_starts_and_runs_smoke(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("pip install -r requirements.txt", text)
        self.assertIn("python3 main.py", text)
        self.assertIn("python3 scripts/smoke.py --url http://127.0.0.1:8080", text)
        self.assertIn("pull_request:", text)
        self.assertIn("branches: [master]", text)
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", str(WORKFLOW.relative_to(ROOT))],
            cwd=ROOT,
            check=False,
        )
        self.assertNotEqual(ignored.returncode, 0, f".gitignore hides {WORKFLOW}")
        self.assertTrue(SMOKE.is_file(), f"missing {SMOKE}")
        self.assertTrue(WORKFLOW.is_file(), f"missing {WORKFLOW}")

    def test_smoke_sends_only_get_to_the_read_only_paths(self):
        RecordingHandler.methods = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            result = run_smoke(f"http://127.0.0.1:{port}")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(
                RecordingHandler.methods,
                [("GET", "/"), ("GET", "/pnp/HELLO"), ("GET", "/status")],
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


class SmokeRuntimeTests(unittest.TestCase):
    """Drive scripts/smoke.py against a real process and against failure cases."""

    def test_smoke_passes_against_a_healthy_running_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            for name in ("configs", "sw_images", "image_map"):
                (run / name).mkdir()
            port = free_port()
            url = f"http://127.0.0.1:{port}"
            log_path = run / "server.log"
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            with log_path.open("w", encoding="utf-8") as log_handle:
                with subprocess.Popen(
                    [
                        sys.executable,
                        str(MAIN),
                        "--bind",
                        "127.0.0.1",
                        "--ip",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--state-file",
                        str(run / "state.json"),
                        "--configs-dir",
                        str(run / "configs"),
                        "--images-dir",
                        str(run / "sw_images"),
                        "--image-map-dir",
                        str(run / "image_map"),
                    ],
                    cwd=ROOT,
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    env=env,
                ) as process:
                    try:
                        wait_http(url, process, log_path)
                        result = run_smoke(url)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        self.assertIn("smoke ok", result.stdout)
                        self.assertIn("ok root GET /", result.stdout)
                        self.assertIn("ok hello GET /pnp/HELLO", result.stdout)
                        self.assertIn("ok status GET /status", result.stdout)
                        self.assertFalse((run / "state.json").exists())
                    finally:
                        stop_process(process)

    def test_smoke_fails_when_the_instance_is_unreachable(self):
        port = free_port()
        result = run_smoke(f"http://127.0.0.1:{port}", timeout=1.0)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("smoke fail", result.stdout)

    def test_smoke_fails_when_the_instance_is_broken(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), BrokenHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            result = run_smoke(f"http://127.0.0.1:{port}")
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("fail root GET /", result.stdout)
            self.assertIn("smoke fail", result.stdout)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_smoke_rejects_a_url_with_a_path(self):
        result = run_smoke("http://127.0.0.1:8080/pnp/HELLO")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("origin", result.stderr)


if __name__ == "__main__":
    unittest.main()
