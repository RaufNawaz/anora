"""A stand-in AI for the browser checks (docs/PLAN_1_0.md, F7): an HTTP server on 127.0.0.1 that answers in the
OpenAI chat-completions format, which Anora speaks to any address through the AI's base_url setting
(src/anora/ai/settings.py, providers.py). No key, no outside host, no model: its answers are fixed.

    python tools/ci/fake_ai.py <port>          # then connect Anora's AI to http://127.0.0.1:<port>/v1, model "fake"

GET  /v1/models            -> one model, "fake".
POST /v1/chat/completions  -> when the last message is the person's, a call of the "variables" tool (structure, the
                              first kind of access, which Anora asks the person to grant); when it is the tool's
                              result, a reply naming how many characters of it arrived. Each request is printed.
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "fake"


def reply(messages: list[dict]) -> dict:
    """The fixed answer to a conversation: a tool call after the person's message, text after the tool's result."""
    last = messages[-1] if messages else {}
    if last.get("role") == "tool":
        content = last.get("content") or ""
        message = {"role": "assistant", "content": f"Fake AI: the variables tool sent back {len(content)} characters."}
    else:
        message = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{len(messages)}", "type": "function", "function": {"name": "variables", "arguments": "{}"}}]}
    return {"id": f"fake-{len(messages)}", "object": "chat.completion", "model": MODEL,
            "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if message.get("tool_calls") else "stop"}]}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path.rstrip("/").endswith("/models"):
            return self._send(200, {"object": "list", "data": [{"id": MODEL, "object": "model"}]})
        self._send(404, {"error": {"message": f"no {self.path}"}})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if not self.path.rstrip("/").endswith("/chat/completions"):
            return self._send(404, {"error": {"message": f"no {self.path}"}})
        self._send(200, reply(body.get("messages") or []))

    def log_message(self, fmt: str, *args) -> None:
        print(f"fake_ai: {self.command} {self.path}", flush=True)


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not argv[0].isdigit():
        print(__doc__)
        return 2
    server = ThreadingHTTPServer(("127.0.0.1", int(argv[0])), Handler)
    print(f"fake_ai: answering at http://127.0.0.1:{argv[0]}/v1", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
