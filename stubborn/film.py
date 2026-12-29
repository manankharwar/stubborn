"""The big page for filming, and a recording of what the camera saw. Only shows real numbers.

It watches the robot and never commands it. If anything here fails, the robot keeps playing.
"""
import json
import math
import os
import shutil
import threading
import time

import cv2

from .shape import ARM, chain

PAGE = os.path.join(os.path.dirname(__file__), "film.html")
ROOM = 2 * 1024 ** 3                                     # stop saving when the card has less than this left


class Film:
    def __init__(self, game, record=None, fps=12, width=1280, label=""):
        self.g, self.fps, self.width, self.label = game, fps, width, label
        self.jpg, self.error, self.live, self.folder = b"", "", None, None
        self.going, self.t0, self.shot = threading.Event(), time.monotonic(), -1
        self.record, self.thread = record, None

    # the camera, between the robot's own looks ---------------------------------
    def start(self):
        self.t0 = time.monotonic()
        try:
            if self.record:
                self.folder = os.path.join(self.record, time.strftime("%Y%m%d_%H%M%S"))
                os.makedirs(self.folder)
                print(f"Saving what the camera sees in {self.folder}")
        except OSError as e:
            self.folder, self.error = None, str(e)
        self.going.set()
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()

    def stop(self):
        self.going.clear()
        if self.thread:
            self.thread.join(3)

    def _picture(self):
        cam = self.g.eyes.camera
        when, img = getattr(cam, "last", (0.0, None))
        return img if img is not None and time.monotonic() - when < 0.05 else cam.frame(skip=1)

    def _work(self):
        pics = log = None
        try:
            if self.folder:
                pics = open(os.path.join(self.folder, "eye.mjpeg"), "wb")
                log = open(os.path.join(self.folder, "log.jsonl"), "w")
            n, failed = 0, 0
            while self.going.is_set():
                t = time.monotonic()
                try:
                    img = self._picture()
                    failed = 0
                except Exception as e:
                    failed += 1
                    if failed > 20:
                        raise e
                    time.sleep(0.2)
                    continue
                h, w = img.shape[:2]
                if w > self.width:
                    img = cv2.resize(img, (self.width, round(h * self.width / w)), interpolation=cv2.INTER_AREA)
                jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes()
                self.jpg = jpg
                if pics:
                    log.write(json.dumps({"at": pics.tell(), "size": len(jpg), "clock": time.time(), **self.now()}) + "\n")
                    pics.write(jpg)
                    if self.live and self.live.shot != self.shot:
                        self.shot = self.live.shot
                        log.write(json.dumps({"view": self.view(self.live)}) + "\n")
                    n += 1
                    if n % 100 == 0 and shutil.disk_usage(self.folder).free < ROOM:
                        print("The card is almost full, so the recording stopped. The robot goes on.")
                        pics.close(), log.close()
                        pics = log = None
                time.sleep(max(0.005, 1 / self.fps - (time.monotonic() - t)))
        except Exception as e:                            # never the robot's problem
            self.error = f"{type(e).__name__}: {e}"
        finally:
            for f in (pics, log):
                if f:
                    f.close()

    # numbers for the page -------------------------------------------------------
    def now(self):
        q = getattr(self.g.arm, "now", None)
        out = {"t": round(time.monotonic() - self.t0, 2), "stage": self.g.stage,
               "phase": self.live.s["phase"] if self.live else "starting"}
        if q and self.g.cfg.get("units", "radians") == "radians" and all(j in q for j in ARM):
            out["deg"] = [round(math.degrees(q[j]), 1) for j in [*ARM, self.g.grip] if j in q]
            out["arm"] = [[round(float(v) * 1000, 1) for v in p] for p in chain([q[j] for j in ARM])]
        return out

    def view(self, live):
        s, g = live.state(), self.g
        with live.lock:
            full, pick = live.s["full"], live.s["pick"]
        img = g.eyes.picture
        s["scores"] = g.eyes.watcher.scores(img) if img is not None else None
        s["grips"] = [x["name"] for x in g.cfg["grips"]]
        s["table"] = [None if h not in g.holes else
                      [round(g.brain.chance(h, g.brain.crowded(h, full), k), 3) for k in range(len(g.brain.grips))]
                      for h in range(1, len(live.spots) + 1)]
        s["pick"] = pick and {k: pick[k] for k in ("hole", "grip", "chance")}
        s["pairs"] = g.cfg["pairs"]
        s["aspect"] = live.size[0] / live.size[1]
        mine = [r for r in g.store.all() if r["round"] == g.round]
        s["rows"] = [{k: r[k] for k in ("hole", "grip", "chance", "ok", "bumped", "seconds")} for r in mine][-40:]
        try:
            s["spots3d"] = {h: [round(float(v) * 1000, 1) for v in chain([g.poses.get(f"hole{h}_in")[j] for j in ARM])[-1]]
                            for h in g.holes}
        except KeyError:
            s["spots3d"] = {}
        return s

    def get(self, name, live):
        self.live = live
        try:
            if name == "film":
                with open(PAGE, "rb") as f:
                    return f.read(), "text/html; charset=utf-8"
            if name == "now":
                return {**self.now(), "shot": live.shot, "error": self.error, "label": self.label}, "json"
            if name == "view":
                return self.view(live), "json"
            if name == "eye.jpg" and self.jpg:
                return self.jpg, "image/jpeg"
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        return None
