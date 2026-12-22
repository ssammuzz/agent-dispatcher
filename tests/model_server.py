"""Answers like the services of Anthropic and OpenAI, always the same. There is no model.

The first answer asks the program to write ``hello.txt`` and the second one says goodbye,
which is enough to try the real programs without accounts.
"""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FILE, CONTENT = "hello.txt", "hello\n"
Events = list[dict]


def anthropic(folder: str, finished: bool) -> Events:
    """The Messages API, used by Claude Code."""
    if finished:
        block = {"type": "text", "text": ""}
        delta = {"type": "text_delta", "text": "Done."}
        reason, output = "end_turn", 5
    else:
        arguments = json.dumps({"file_path": f"{folder}/{FILE}", "content": CONTENT})
        block = {"type": "tool_use", "id": "tool", "name": "Write", "input": {}}
        delta = {"type": "input_json_delta", "partial_json": arguments}
        reason, output = "tool_use", 40
    usage = {
        "input_tokens": 100,
        "cache_creation_input_tokens": 20,
        "cache_read_input_tokens": 30,
        "output_tokens": 1,
    }
    message = {
        "id": "message",
        "type": "message",
        "role": "assistant",
        "model": "fixed",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": usage,
    }
    ending = {"stop_reason": reason, "stop_sequence": None}
    return [
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": block},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": ending, "usage": {"output_tokens": output}},
        {"type": "message_stop"},
    ]


def responses(_folder: str, finished: bool) -> Events:
    """The Responses API of OpenAI, used by Codex."""
    if finished:
        content = [{"type": "output_text", "text": "Done.", "annotations": []}]
        item = {"type": "message", "id": "message", "role": "assistant", "content": content}
    else:
        arguments = json.dumps({"cmd": f"echo hello > {FILE}"})
        item = {"type": "function_call", "id": "call", "call_id": "call", "name": "exec_command"}
        item["arguments"] = arguments
    usage = {
        "input_tokens": 100,
        "input_tokens_details": {"cached_tokens": 30},
        "output_tokens": 40,
        "output_tokens_details": {"reasoning_tokens": 7},
        "total_tokens": 140,
    }
    response = {"id": "response", "status": "completed", "output": [item], "usage": usage}
    return [
        {"type": "response.created", "response": {"id": "response"}},
        {"type": "response.output_item.added", "output_index": 0, "item": item},
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": "response.completed", "response": response},
    ]


def chat(folder: str, finished: bool) -> Events:
    """The Chat Completions API of OpenAI, used by OpenCode with other providers."""
    if finished:
        delta, reason = {"role": "assistant", "content": "Done."}, "stop"
    else:
        arguments = json.dumps({"filePath": f"{folder}/{FILE}", "content": CONTENT})
        call = {"index": 0, "id": "call", "type": "function"}
        call["function"] = {"name": "write", "arguments": arguments}
        delta, reason = {"role": "assistant", "tool_calls": [call]}, "tool_calls"
    usage = {
        "prompt_tokens": 100,
        "completion_tokens": 40,
        "total_tokens": 140,
        "prompt_tokens_details": {"cached_tokens": 30},
    }
    chunk = {"id": "chat", "object": "chat.completion.chunk", "created": 1, "model": "fixed"}
    return [
        chunk | {"choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
        chunk | {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}], "usage": usage},
    ]


APIS = {"/messages": anthropic, "/responses": responses, "/chat/completions": chat}
# How each program sends back the result of a tool.
RESULT = re.compile(r'"tool_result"|"function_call_output"|"role": "tool"')
COPY = re.compile(r'[^\s"\\<>]*/\.agent-dispatcher/work/\d+/[\w-]+')


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        text = self.rfile.read(int(self.headers["Content-Length"])).decode()
        path = self.path.split("?")[0]
        api = next((api for end, api in APIS.items() if path.endswith(end)), None)
        if not api:
            return self.send_error(404)
        request = json.dumps(json.loads(text))
        folder = COPY.search(request)
        # Some programs also ask for a title, without tools. That is a normal text.
        finished = bool(RESULT.search(request)) or not (json.loads(text).get("tools") and folder)
        body = "".join(
            f"event: {event.get('type', 'message')}\ndata: {json.dumps(event)}\n\n"
            for event in api(folder[0] if folder else "", finished)
        )
        body = (body + ("data: [DONE]\n\n" if api is chat else "")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.send_error(404)

    def log_message(self, *_arguments: object) -> None:
        pass


class ModelServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"

    def __enter__(self) -> "ModelServer":
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_error: object) -> None:
        self.shutdown()
        self.server_close()
