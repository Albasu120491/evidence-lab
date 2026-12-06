"""A fake model behind the same HTTP interface, so the agent loop can be tested without a key.

Hand it a list of turns. A turn is either a final answer ({"content": ...}) or a list of
tool calls ({"calls": [{"name": ..., "args": {...}}, ...]}). When the script runs out the
server answers "done". A turn may also set "finish" (for example "length", to act as a reply
cut off by the token limit) and "reasoning" (text for the reasoning_content field).
"""
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class _Handler(BaseHTTPRequestHandler):
    server_version = "MockLLM/1.0"
    state = None

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        self.state.requests.append(body)
        if not self.path.endswith("/chat/completions"):
            self._send(404, {"error": "not found"})
            return
        turn = self.state.script.pop(0) if self.state.script else {"content": "done"}
        if "calls" in turn:
            # Thinking models answer a tool call with their reasoning attached, like this.
            message = {"role": "assistant", "content": None,
                       "reasoning_content": turn.get("reasoning", "thinking about %s" % turn["calls"][0]["name"]),
                       "tool_calls": [{"id": "call_%d" % self.state.calls, "type": "function",
                                       "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                                      for c in turn["calls"]]}
            self.state.calls += len(turn["calls"])
            finish = turn.get("finish", "tool_calls")
        else:
            message = {"role": "assistant", "content": turn["content"]}
            if turn.get("reasoning"):
                message["reasoning_content"] = turn["reasoning"]
            finish = turn.get("finish", "stop")
        n_messages = len(body.get("messages") or [])
        self._send(200, {"id": "chatcmpl-mock", "model": self.state.model, "system_fingerprint": "fp_mock",
                         "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                         "usage": {"prompt_tokens": 100 * n_messages, "completion_tokens": 20}})

    def _send(self, code, obj):
        data = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class _State:
    def __init__(self, script, model):
        self.script = list(script)
        self.model = model
        self.requests = []
        self.calls = 0


class MockLLMServer:
    def __init__(self, script, model="mock-model"):
        self.state = _State(script, model)
        handler = type("BoundHandler", (_Handler,), {"state": self.state})
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self._thread.start()
        return "http://127.0.0.1:%d/v1" % self.port

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def get(url):
    """Small helper for tests."""
    with urllib.request.urlopen(url, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))
