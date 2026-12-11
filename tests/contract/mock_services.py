from __future__ import annotations

import base64
import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDw"
    "AEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@dataclass
class Fault:
    status: int
    code: str
    delay: float = 0.0
    times: int = 1


@dataclass
class RendererMock:
    server: ThreadingHTTPServer | None = None
    faults: list[Fault] = field(default_factory=list)
    requests: list[dict] = field(default_factory=list)
    thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        assert self.server is not None
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> RendererMock:
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                mock.requests.append(
                    {"path": self.path, "headers": dict(self.headers), "body": body}
                )
                if self.headers.get("X-Render-Key") != "test-key":
                    return self._error(401, "UNAUTHENTICATED")
                if mock.faults:
                    fault = mock.faults[0]
                    if fault.delay:
                        time.sleep(fault.delay)
                    fault.times -= 1
                    if fault.times <= 0:
                        mock.faults.pop(0)
                    return self._error(fault.status, fault.code)
                if self.path == "/render/boom":
                    return self._error(500, "RENDER_FAILED")
                json.dumps({"ok": True}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("X-Request-Id", self.headers.get("X-Request-Id", ""))
                self.send_header("Content-Length", str(len(PNG)))
                self.end_headers()
                self.wfile.write(PNG)

            def _error(self, status: int, code: str) -> None:
                data = json.dumps(
                    {
                        "code": code,
                        "message": code,
                        "request_id": self.headers.get("X-Request-Id", ""),
                    }
                ).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: object) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()


@dataclass
class LemonkumaMock:
    server: ThreadingHTTPServer | None = None
    pending: dict[str, str] = field(default_factory=dict)
    approved: set[str] = field(default_factory=set)
    tickets: dict[str, float] = field(default_factory=dict)
    ticket_subjects: dict[str, str] = field(default_factory=dict)
    revoked: list[str] = field(default_factory=list)
    issued: int = 0
    forms: list[dict[str, str]] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    fail_next: int = 0

    @property
    def url(self) -> str:
        assert self.server is not None
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def approve(self, subject_ref: str) -> None:
        self.approved.add(subject_ref)
        for code, ref in self.pending.items():
            if ref == subject_ref:
                self.approved.add(code)

    def issue_ticket(self, subject_ref: str) -> str:
        self.issued += 1
        ticket = f"ticket-{self.issued}"
        self.tickets[ticket] = time.time() + 300
        self.ticket_subjects[ticket] = subject_ref
        self.calls.append(f"ticket:{subject_ref}")
        return ticket

    def start(self) -> LemonkumaMock:
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length)
                if self.headers.get("Content-Type", "").startswith(
                    "application/x-www-form-urlencoded"
                ):
                    form = {
                        key: values[0] for key, values in parse_qs(raw.decode()).items()
                    }
                    body = form
                    mock.forms.append(form)
                else:
                    form = {}
                    body = json.loads(raw or b"{}")
                mock.calls.append(self.path)
                if self.path == "/links/lxns/import":
                    auth = self.headers.get("Authorization", "").removeprefix("Bearer ")
                    if auth not in mock.tickets:
                        return self._json(401, {"code": "UNAUTHENTICATED"})
                    token = body.get("personal_token")
                    if token == "bad":
                        return self._json(400, {"code": "INVALID_ARGUMENT"})
                    if token == "unbound":
                        return self._json(404, {"code": "NOT_FOUND"})
                    if token == "forbidden":
                        return self._json(403, {"code": "FORBIDDEN"})
                    return self._json(
                        200,
                        {
                            "imported": True,
                            "reason": None,
                            "subject": "ref:x",
                            "state": "Active",
                        },
                    )
                if self.path == "/oauth/revoke":
                    if (
                        form.get("client_id") != "bot"
                        or form.get("client_secret") != "secret"
                    ):
                        return self._json(401, {"error": "invalid_client"})
                    subject = form.get("subject")
                    if not subject:
                        return self._json(400, {"error": "invalid_request"})
                    mock.revoked.append(subject)
                    for ticket, owner in list(mock.ticket_subjects.items()):
                        if owner == subject:
                            mock.tickets.pop(ticket, None)
                            mock.ticket_subjects.pop(ticket, None)
                    return self._json(200, {})
                if self.path == "/oauth/device_authorization":
                    code = f"code-{len(mock.pending) + 1}"
                    ref = form["subject_ref"]
                    mock.pending[code] = ref
                    return self._json(
                        200,
                        {
                            "device_code": code,
                            "user_code": "ABCD-EFGH",
                            "verification_uri": "https://example.test/device",
                            "expires_in": 300,
                            "interval": 1,
                        },
                    )
                if self.path == "/oauth/token":
                    grant = form.get("grant_type", "")
                    if grant == "urn:ietf:params:oauth:grant-type:device_code":
                        code = form.get("device_code")
                        if code in mock.approved:
                            ticket = f"at-{code}"
                            mock.tickets[ticket] = time.time() + 300
                            mock.ticket_subjects[ticket] = mock.pending[code]
                            return self._json(
                                200,
                                {"access_token": ticket, "expires_in": 300},
                            )
                        return self._json(400, {"error": "authorization_pending"})
                    if grant == "on-behalf-of":
                        ticket = mock.issue_ticket(form["subject"])
                        return self._json(
                            200, {"access_token": ticket, "expires_in": 300}
                        )
                return self._json(404, {"error": "not_found"})

            def do_GET(self) -> None:
                mock.calls.append(self.path)
                if mock.fail_next > 0:
                    mock.fail_next -= 1
                    return self._json(500, {"code": "UPSTREAM_ERROR"})
                if (
                    self.headers.get("Authorization", "").removeprefix("Bearer ")
                    not in mock.tickets
                ):
                    return self._json(401, {"code": "UNAUTHENTICATED"})
                if self.path.startswith("/players/") and "/records/" in self.path:
                    return self._json(200, {"path": self.path})
                if self.path.startswith("/players/") and self.path.endswith("/bests"):
                    return self._json(200, {"everRecords": [], "currentRecords": []})
                if self.path == "/players/me":
                    return self._json(200, {"name": "tester", "dxRating": 15000})
                return self._json(404, {"code": "NOT_FOUND"})

            def _json(self, status: int, data: dict) -> None:
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: object) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
