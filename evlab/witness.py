"""A notary that only ever appends.

`Witness` is the in-process version used by the experiments. `WitnessServer` is the same
thing behind HTTP so the notary can live in another process, or another machine.
`link_up` models the network between the recorder and the notary: when it is down, notes
are lost and the notary never learns about them.
"""
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Witness:
    def __init__(self):
        self.heads = []
        self.actions = []
        self.link_up = True
        self._lock = threading.Lock()

    def note_head(self, seq, head):
        if not self.link_up:
            return False
        with self._lock:
            self.heads.append({"seq": seq, "head": head})
        return True

    def note_action(self, idx, name, args):
        if not self.link_up:
            return False
        with self._lock:
            self.actions.append({"idx": idx, "name": name, "args": args})
        return True

    def set_link(self, up):
        self.link_up = bool(up)

    def snapshot(self):
        with self._lock:
            return {"heads": [dict(h) for h in self.heads],
                    "actions": [dict(a) for a in self.actions]}


class _Handler(BaseHTTPRequestHandler):
    witness = None

    def _send(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/snapshot":
            self._send(200, self.witness.snapshot())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/head":
            self._send(200, {"ok": self.witness.note_head(req["seq"], req["head"])})
        elif self.path == "/action":
            self._send(200, {"ok": self.witness.note_action(req["idx"], req["name"], req["args"])})
        elif self.path == "/link":
            self.witness.set_link(req["up"])
            self._send(200, {"ok": True})
        else:
            self._send(404, {"error": "not found"})

    def log_message(self, *args):
        pass


class WitnessServer:
    def __init__(self):
        self.witness = Witness()
        handler = type("BoundHandler", (_Handler,), {"witness": self.witness})
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self._thread.start()
        return self.port

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class WitnessClient:
    """Same interface as Witness, talking to a WitnessServer over HTTP."""

    def __init__(self, port):
        self.base = "http://127.0.0.1:%d" % port

    def _post(self, path, obj):
        req = urllib.request.Request(self.base + path, data=json.dumps(obj).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8")).get("ok", False)
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def note_head(self, seq, head):
        return self._post("/head", {"seq": seq, "head": head})

    def note_action(self, idx, name, args):
        return self._post("/action", {"idx": idx, "name": name, "args": args})

    def set_link(self, up):
        return self._post("/link", {"up": bool(up)})

    def snapshot(self):
        with urllib.request.urlopen(self.base + "/snapshot", timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))
