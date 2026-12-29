"""A tiny web server for the two pages: the camera setup and the live view. Local network only."""
import json
import socket
from http.server import BaseHTTPRequestHandler


def my_address():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))                      # sends nothing, only picks the right network card
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def handler(app, key):
    """app.get(name) and app.post(name, data) return (body, kind), or None for "not found"."""
    class H(BaseHTTPRequestHandler):
        def _answer(self, found):
            if found is None:
                return self.send_error(404)
            body, kind = found
            if kind == "json":
                body, kind = json.dumps(body).encode(), "application/json"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass                                     # the browser asked for a newer picture

        def _name(self):
            path = self.path.split("?")[0]
            return path[len(key) + 2:] if path.startswith(f"/{key}/") else None   # only with the full address

        def do_GET(self):
            n = self._name()
            self._answer(None if n is None else app.get(n))

        def do_POST(self):
            n = self._name()
            if n is None:
                return self._answer(None)
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "null")
            self._answer(app.post(n, data))

        def log_message(self, *_):
            pass
    return H
