"""A server with the API of OpenAI that gives fixed answers. There is no model."""

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class ChatServer(ThreadingHTTPServer):
    """``answer`` gets the instructions and the message, and returns the text."""

    daemon_threads = True

    def __init__(self, answer: Callable[[str, str], str]) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.answer = answer
        self.requests: list[dict] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/v1"

    def __enter__(self) -> "ChatServer":
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_error: object) -> None:
        self.shutdown()
        self.server_close()


class _Handler(BaseHTTPRequestHandler):
    server: ChatServer

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        names = {"key": "Authorization", "program": "User-Agent"}
        headers = {key: self.headers.get(name) for key, name in names.items()}
        self.server.requests.append(request | headers)
        role, message = (part["content"] for part in request["messages"])
        text = self.server.answer(role, message)
        # Four characters for each token is a common approximation.
        usage = {"prompt_tokens": len(role + message) // 4, "completion_tokens": len(text) // 4}
        choices = [{"message": {"role": "assistant", "content": text}}]
        body = json.dumps({"choices": choices, "usage": usage}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_arguments: object) -> None:
        pass
