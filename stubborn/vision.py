"""One question only: is this hole full or empty? Answered from a few reference photos."""
import json
import os
import threading
import time

import cv2
import numpy as np

EMPTY, FULL, UNSURE = "empty", "full", "unsure"


def patch(frame, hole):
    """The square around one hole, small and scaled to the same brightness, so a shadow matters less."""
    x, y, r = hole
    x0, y0 = max(0, x - r), max(0, y - r)
    crop = frame[y0:y + r, x0:x + r]
    small = cv2.resize(crop, (24, 24), interpolation=cv2.INTER_AREA).astype(np.float32)
    return small / (small.mean() + 15) * 110 - 95    # colour and shape stay, the amount of light goes


def far(a, b):
    return float(np.abs(a - b).mean())


def size_holes(clicks):
    """One square size for every hole, reaching almost halfway across the closest pair."""
    gap = min((((x - a) ** 2 + (y - b) ** 2) ** 0.5
               for i, (x, y) in enumerate(clicks) for a, b in clicks[:i]), default=120)
    r = int(min(60, max(10, gap * 0.45)))
    return [(int(x), int(y), r) for x, y in clicks]


def photo_sets(n):
    """The four reference photos, and which holes are full in each.

    Plugs are tall, so one can lean into its neighbour's square. With odd and even holes filled in
    turn, every hole is seen full and empty, with the neighbour both in and out.
    """
    odd = [i % 2 == 1 for i in range(1, n + 1)]
    return {"empty": [False] * n, "full": [True] * n, "odd": odd, "even": [not o for o in odd]}


class HoleWatcher:
    def __init__(self, holes, photos, sure=0.60):
        """photos: a list of (picture, [is hole 1 full, is hole 2 full, ...])."""
        self.holes, self.sure = [tuple(h) for h in holes], sure
        self.empty = [[patch(p, h) for p, s in photos if not s[i]] for i, h in enumerate(self.holes)]
        self.full = [[patch(p, h) for p, s in photos if s[i]] for i, h in enumerate(self.holes)]

    @classmethod
    def load(cls, folder="."):
        with open(os.path.join(folder, "holes.json")) as f:
            holes = json.load(f)
        photos = []
        for name, states in photo_sets(len(holes)).items():
            img = cv2.imread(os.path.join(folder, name + ".png"))
            if img is None:
                raise SystemExit(f"{name}.png is missing. Run look.py again.")
            photos.append((img, states))
        return cls(holes, photos)

    def contrast(self):
        """How different full and empty look for each hole. Under 8 is too weak to trust."""
        return [min(far(a, b) for a in es for b in fs) for es, fs in zip(self.empty, self.full)]

    def _far_from(self, frame):
        """For each hole: how far the picture is from its empty photos, and from its full photos."""
        for h, es, fs in zip(self.holes, self.empty, self.full):
            p = patch(frame, h)
            yield min(far(p, e) for e in es), min(far(p, f) for f in fs)

    def scores(self, frame):
        """0 looks exactly like the empty photo, 1 exactly like the full one."""
        return [round(de / (de + df + 1e-6), 3) for de, df in self._far_from(frame)]

    def look(self, frame):
        out = []
        for (de, df), c in zip(self._far_from(frame), self.contrast_cached()):
            full_score = de / (de + df + 1e-6)
            if min(de, df) > 1.2 * c + 4:
                out.append(UNSURE)                 # looks like neither, probably a hand
            elif full_score > self.sure:
                out.append(FULL)
            elif full_score < 1 - self.sure:
                out.append(EMPTY)
            else:
                out.append(UNSURE)
        return out

    def contrast_cached(self):
        if not hasattr(self, "_c"):
            self._c = self.contrast()
        return self._c


class StillGate:
    """Opens only after nothing has moved in the picture for a number of frames."""

    def __init__(self, need=15, limit=3.0):
        self.need, self.limit = need, limit
        self.reset()

    def reset(self):
        self.prev, self.count = None, 0

    def update(self, frame):
        g = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (9, 9), 0)
        g = cv2.resize(g, (160, 120))
        if self.prev is not None:
            changed = float((cv2.absdiff(g, self.prev) > 12).mean() * 100)   # % of the picture
            self.count = self.count + 1 if changed < self.limit / 10 else 0
        self.prev = g
        return self.count >= self.need


class Eyes:
    """Camera plus stillness check. settled() waits until hands are out of the picture."""

    def __init__(self, camera, watcher, gate, votes=5, timeout=120, clock=None):
        import time
        self.camera, self.watcher, self.gate = camera, watcher, gate
        self.votes, self.timeout, self.clock = votes, timeout, clock or time.monotonic
        self.picture = None                              # the last calm picture, for the live page

    def settled(self):
        self.gate.reset()
        t0 = self.clock()
        while not self.gate.update(self.camera.frame()):
            if self.clock() - t0 > self.timeout:
                raise TimeoutError("The picture never became still. Check the light and the camera mount.")
        frames = [self.camera.frame() for _ in range(self.votes)]
        self.picture = frames[-1]
        out = []
        for column in zip(*(self.watcher.look(f) for f in frames)):
            best = max((EMPTY, FULL), key=column.count)
            out.append(best if column.count(best) > self.votes // 2 else UNSURE)
        return out


def cut(img, crop):
    """Keep only the table, so people walking past do not matter."""
    h, w = img.shape[:2]
    x, y, cw, ch = crop
    return img[int(y * h):int((y + ch) * h), int(x * w):int((x + cw) * w)].copy()


class Camera:
    def __init__(self, index=0, size=(1920, 1080), crop="crop.json"):
        self.crop = [0, 0, 1, 1]                   # the part of the picture to use, as fractions
        if os.path.exists(crop):
            with open(crop) as f:
                self.crop = json.load(f)
        # A name such as /dev/v4l/by-id/... stays the same after a restart, a number may not.
        self.cap = cv2.VideoCapture(index, cv2.CAP_V4L2) if isinstance(index, str) else cv2.VideoCapture(index)
        if not self.cap.isOpened():
            raise RuntimeError(f"Camera {index} did not open. Is another program using it?")
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))   # small enough for a shared USB 2 bus
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
        for _ in range(45):
            self.cap.read()                        # let focus, exposure and colour settle
        self.cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)    # then stop it hunting when a hand comes in
        self.cap.set(cv2.CAP_PROP_AUTO_WB, 0)
        self.lock = threading.Lock()               # the film page reads the same camera between looks
        self.last = (0.0, None)

    def frame(self, skip=2):
        with self.lock:
            for _ in range(skip):
                self.cap.grab()                    # drop buffered frames, we want now
            ok, img = self.cap.read()
            if not ok:
                raise RuntimeError("Camera stopped sending pictures")
            img = cut(img, self.crop)
            self.last = (time.monotonic(), img)
        return img
