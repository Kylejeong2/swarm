import fcntl
import json
import secrets
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

from team import DIRECT, SCRIPT, messages, pending_requests, validate_request


def snapshot(root):
    data = json.loads((root / "state.json").read_text())
    data.pop("context", None)
    data["board"] = messages(root / "board")
    data["pending"] = pending_requests(data["board"])
    data["events"] = messages(root / "board", "events")[-60:]
    if not data.get("daemon") and not any(
        w["status"] in ("running", "stopping", "pausing")
        for w in data["workers"].values()
    ):
        return data
    with (root / "dispatcher").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            data["daemon"] = None
            for w in data["workers"].values():
                if w["status"] in ("running", "stopping", "pausing"):
                    w["status"] = "orphaned"
    return data


class LocalServer(ThreadingHTTPServer):
    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


def serve(root):
    key = secrets.token_urlsafe(32)
    page = SCRIPT.with_name("dashboard.html").read_bytes()

    class Panel(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, code, body, mime="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            return self.headers.get("Host") == address and secrets.compare_digest(
                self.headers.get("Authorization", "").encode(),
                ("Bearer " + key).encode(),
            )

        def do_GET(self):
            if self.path == "/":
                return self.respond(200, page, "text/html")
            if self.path != "/state" or not self.authorized():
                return self.respond(403, b'"Check the dashboard link"')
            data = snapshot(root)
            self.respond(200, json.dumps(data).encode())

        def do_POST(self):
            if self.path != "/control" or not self.authorized():
                return self.respond(403, b'"Check the dashboard link"')
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 16384:
                    raise ValueError("Invalid size")
                op, *parts = json.loads(self.rfile.read(size))
                if op in ("issue", *DIRECT):
                    validate_request([op, *parts])
                elif (
                    len(parts)
                    != {
                        "pause": 1,
                        "resume": 1,
                        "stop": 1,
                        "model": 2,
                        "provision": 1,
                        "post": 1,
                        "allow": 2,
                        "deny": 2,
                        "detach": 0,
                        "shutdown": 0,
                    }[op]
                ):
                    raise ValueError("Invalid action")
                if op == "post":
                    parts.insert(0, "lead")
                r = subprocess.run(
                    [sys.executable, SCRIPT, root, op, "--", *parts]
                    if parts
                    else [sys.executable, SCRIPT, root, op],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                self.respond(
                    400 if r.returncode else 200,
                    json.dumps(r.stderr or r.stdout).encode(),
                )
            except subprocess.TimeoutExpired:
                self.respond(
                    400, b'"The run is busy. Check for the change, then try again"'
                )
            except (ValueError, KeyError, TypeError, SystemExit):
                self.respond(400, b'"Invalid request"')

    with LocalServer(("127.0.0.1", 0), Panel) as http:
        address = f"127.0.0.1:{http.server_port}"
        print(f"http://{address}/#{key}", flush=True)
        http.serve_forever()
