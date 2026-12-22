"""A web page on this computer that shows the work. It only reads."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from agent_dispatcher.config import Config
from agent_dispatcher.history import AlreadyRunning, History, Lock, Outcome
from agent_dispatcher.notes import NoteError, Status, parse_note
from agent_dispatcher.report import as_data, summarize

LOG_CHARACTERS = 100_000
STATUS_NAMES = {
    Status.READY: "ready",
    Status.RUNNING: "running",
    Status.DONE: "done",
    Status.BLOCKED: "blocked",
}


class Dashboard(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, note: Path, config: Config, port: int) -> None:
        # Only this computer can connect.
        super().__init__(("127.0.0.1", port), _Handler)
        self.note = note
        self.config = config
        config.state.mkdir(exist_ok=True)
        self.history = History(config.state / "history.db")
        self.page = files("agent_dispatcher").joinpath("dashboard.html").read_text("utf-8")

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    def state(self) -> dict:
        return {
            "note": self.note.name,
            "working": self._is_working(),
            **self._tasks(),
            "agents": self._agents(),
            "attempts": [
                dict(row)
                for row in self.history.query("SELECT * FROM attempts ORDER BY id DESC LIMIT 100")
            ],
        }

    def logs(self, attempt: int) -> str | None:
        """What the agent and the check wrote, the end of it if it is long."""
        folders = list((self.config.state / "logs").glob(f"{attempt:05}-*"))
        if not folders:
            return None
        parts = []
        for name in ("setup.log", "agent.log", "agent.errors.log", "check.log", "change.diff"):
            path = folders[0] / name
            if path.is_file() and (text := path.read_text("utf-8", "replace").strip()):
                title = name.rpartition(".")[0]
                parts.append(f"=== {title} ===\n{text[-LOG_CHARACTERS:]}")
        return "\n\n".join(parts) or "Nothing was written."

    def _tasks(self) -> dict:
        try:
            tasks = parse_note(self.note.read_text("utf-8"))
        except (NoteError, OSError, UnicodeDecodeError) as error:
            return {"tasks": [], "problem": str(error)}
        fields = ("id", "title", "skill", "priority", "tokens", "after")
        return {
            "tasks": [
                {name: getattr(task, name) for name in fields}
                | {"status": STATUS_NAMES[task.status]}
                for task in tasks
            ],
            "problem": None,
        }

    def _agents(self) -> list[dict]:
        spent = self.history.spent()
        reports = {report["agent"]: report for report in as_data(summarize(self.history))}
        running = self.history.query(
            "SELECT agent, task FROM attempts WHERE outcome IN (?, ?)",
            *(Outcome.RUNNING, Outcome.MERGING),
        )
        return [
            {
                "name": agent.name,
                "skills": sorted(agent.skills),
                "budget": agent.budget,
                "spent": spent.get(agent.name, (0, 0))[0],
                "running": [row["task"] for row in running if row["agent"] == agent.name],
                "report": reports.get(agent.name),
            }
            for agent in self.config.agents
        ]

    def _is_working(self) -> bool:
        try:
            Lock(self.config.state / "lock.db").free()
        except AlreadyRunning:
            return True
        return False


class _Handler(BaseHTTPRequestHandler):
    server: Dashboard

    def do_GET(self) -> None:
        # Another website could point its own name at this computer to read the page.
        if self.headers.get("Host") not in (
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        ):
            return self._answer(403, "text/plain", "Open the address that the dispatcher printed.")
        path = urlsplit(self.path).path
        if path == "/":
            nonce = secrets.token_urlsafe(16)
            policy = f"default-src 'none'; connect-src 'self'; script-src 'nonce-{nonce}'"
            policy += f"; style-src 'nonce-{nonce}'; frame-ancestors 'none'"
            page = self.server.page.replace("NONCE", nonce)
            return self._answer(200, "text/html", page, policy)
        if path == "/state":
            return self._answer(200, "application/json", json.dumps(self.server.state()))
        number = path.removeprefix("/logs/")
        if number.isdecimal() and (logs := self.server.logs(int(number))) is not None:
            return self._answer(200, "text/plain", logs)
        return self._answer(404, "text/plain", "Not found")

    def _answer(self, status: int, kind: str, text: str, policy: str = "default-src 'none'"):
        body = text.encode("utf-8", "replace")
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", policy)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_arguments: object) -> None:
        """Do not print a line for each request."""
