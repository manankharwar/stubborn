"""The film page: it shows real numbers, records, and can never stop the robot."""
import json
import time

import cv2

from film_to_mp4 import convert
from stubborn.film import Film
from stubborn.show import Live
from test_pages import get
from test_stubborn import make, watcher
from world import HOLES, picture


class Cam:
    last = (0.0, None)

    def __init__(self, world):
        self.w = world

    def frame(self, skip=2):
        time.sleep(0.005)
        self.last = (time.monotonic(), self.w.frame())
        return self.last[1]


def test_page_and_recording(tmp_path):
    w, g = make(tmp_path)
    g.eyes.camera = Cam(w)
    f = Film(g, record=str(tmp_path / "film"), fps=30)
    g.show = f.live = live = Live(g, HOLES, port=0, host="127.0.0.1", film=f)
    base = f"http://127.0.0.1:{live.port}/{live.key}/"
    f.start()
    while g.step():
        pass
    v, n = json.loads(get(base + "view")), json.loads(get(base + "now"))
    assert b"Stubborn" in get(base + "film") and b"Stubborn" in get(base)
    assert v["out"] == 10 == len(v["rows"]) and len(v["table"]) == 10 == len(v["scores"]) and max(v["scores"]) < 0.4
    assert len(n["deg"]) == 6 and len(n["arm"]) == 7 and n["error"] == ""
    time.sleep(0.3)
    assert get(base + "eye.jpg")[:2] == b"\xff\xd8"
    f.stop()
    live.server.shutdown()
    path, seconds = convert(f.folder)
    video = cv2.VideoCapture(path)
    assert video.read()[0] and abs(video.get(cv2.CAP_PROP_FRAME_COUNT) / 15 - seconds) < 0.1


def test_a_broken_camera_thread_never_reaches_the_robot(tmp_path):
    w, g = make(tmp_path)
    f = Film(g, record="/proc/nope")
    f._picture = lambda: 1 / 0
    g.show = f.live = live = Live(g, HOLES, port=0, host="127.0.0.1", film=f)
    f.start()
    while g.step():
        pass
    assert g.out == 10 and f.error
    f.stop()
    live.server.shutdown()


def test_scores_agree_with_the_answer():
    w = watcher()
    full = [i % 3 == 0 for i in range(10)]
    assert [s > 0.6 for s in w.scores(picture(full))] == full
