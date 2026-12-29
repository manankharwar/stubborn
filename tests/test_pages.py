"""Both web pages, checked through real web requests with a pretend camera."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import cv2
import numpy as np
import pytest

from look import Setup
from stubborn.page import handler
from stubborn.show import Live, curve
from stubborn.vision import HoleWatcher, photo_sets
from test_stubborn import make
from world import HOLES, SPOTS, picture


class FakeCamera:
    full = [False] * 10

    def frame(self):
        return picture(self.full)


def get(url, data=None):
    body = None if data is None else json.dumps(data).encode()
    return urllib.request.urlopen(url, body, timeout=5).read()


def test_camera_setup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cam = FakeCamera()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler(Setup(cam, 10), "abc"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    assert b"Stubborn" in get(f"{base}/abc/")
    save = lambda name: json.loads(get(f"{base}/abc/save/{name}", {}))
    assert save("empty") == []
    get(f"{base}/abc/holes", [list(s) for s in SPOTS])
    assert save("full")[0] == "I see no plug in 1, 2, 3, 4, 5, 6, 7, 8, 9, 10."      # pressed too early
    for name, states in photo_sets(10).items():
        cam.full = states
        assert save(name) == []
    assert save("odd") == ["I see no plug in 1, 3, 5, 7, 9.", "I still see a plug in 2, 4, 6, 8, 10."]
    assert b"known=true" in get(f"{base}/abc/")
    assert min(json.loads(get(f"{base}/abc/test", {}))) >= 8
    assert cv2.imdecode(np.frombuffer(get(f"{base}/abc/check"), np.uint8), 1).shape == (720, 1280, 3)
    assert HoleWatcher.load().holes == HOLES
    for bad in ("wrong/live", "abc/save/../config", "abc/config.json"):
        with pytest.raises(urllib.error.HTTPError):
            get(f"{base}/{bad}")
    srv.shutdown()


def test_live_page(tmp_path):
    w, g = make(tmp_path, truth=lambda h, c, k: float(h != 2))
    g.show = live = Live(g, HOLES, port=0, host="127.0.0.1")
    base = f"http://127.0.0.1:{live.port}/{live.key}/"
    assert b"Stubborn" in get(base) and json.loads(get(base + "state"))["phase"] == "starting"
    while g.step():
        pass
    s = json.loads(get(base + "state"))
    assert s["out"] == 9 and s["holes"][1]["stuck"] and "help" in s["text"] and s["remembered"] == g.tries
    assert cv2.imdecode(np.frombuffer(get(base + "board.jpg"), np.uint8), 1).shape == (720, 1280, 3)
    with pytest.raises(urllib.error.HTTPError):
        get(f"http://127.0.0.1:{live.port}/guess/state")
    live.server.shutdown()


def test_curve():
    rows = [{"ok": i >= 10, "bumped": []} for i in range(20)] + [{"ok": None, "bumped": []}]
    c = curve(rows)
    assert c[0] == 0 and c[-1] == 1 and len(c) == 11 and curve([]) == []
