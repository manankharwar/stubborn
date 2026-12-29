"""A pretend table: the arm, ten plugs, a camera picture and a person who fills the holes."""
import random

import cv2
import numpy as np

from stubborn.arm import SimArm
from stubborn.game import BASICS, hole_poses
from stubborn.vision import size_holes

GRIP = "_6"
WIDE, OPEN, CLOSED = 1.2, 0.9, 0.2
# Two bars with three holes each, and two blocks between them with two close holes each.
SPOTS = [(360, 150), (360, 350), (360, 550), (820, 150), (820, 350), (820, 550),
         (560, 250), (630, 250), (560, 470), (630, 470)]
HOLES = size_holes(SPOTS)
PAIRS = [[7, 8], [9, 10]]
GRIPS = [{"name": "as taught", "higher": 0.0, "twist": 0.0},
         {"name": "a bit higher", "higher": 0.15, "twist": 0.0},
         {"name": "twist it loose first", "higher": 0.0, "twist": 0.15}]
CFG = {"holes": 10, "pairs": PAIRS, "grips": GRIPS, "gripper_joint": GRIP, "twist_joint": "_5", "speed": 1.0, "grip_seconds": 0.5,
       "settle_seconds": 0.3, "give_up_after": 3, "squeeze": 0.15}


class FakePoses:
    def __init__(self, holes=range(1, 11)):
        self.data = {}
        names = BASICS + [n for h in holes for n in hole_poses(h)]
        for k, n in enumerate(names):
            q = {f"_{i}": round(0.011 * (k + 1) * i, 4) for i in range(1, 6)}
            q[GRIP] = {"grip_open": OPEN, "grip_wide": WIDE, "grip_closed": CLOSED}.get(n, 0.5)
            self.data[n] = {"units": "radians", "joints": q}

    def get(self, n):
        return self.data[n]["joints"]

    def missing(self, names):
        return [n for n in names if n not in self.data]


def picture(full, light=0, noise=3, hand=None, seed=0, gain=1.0, shadow=None):
    rng = np.random.default_rng(seed)
    img = np.full((720, 1280, 3), (205, 212, 215), np.float32)                    # pale table
    cv2.rectangle(img, (300, 90), (880, 620), (128, 122, 120), -1)                # grey printed parts
    for x, y in SPOTS:
        cv2.circle(img, (x, y), 17, (45, 42, 40), -1)
    for (x, y), f in zip(SPOTS, full):
        if f:                                                                     # a tall plug leans outward
            dx, dy = int((x - 590) * 0.07), int((y - 350) * 0.07) - 6
            cv2.line(img, (x, y), (x + dx, y + dy), (105, 75, 165), 28)
            cv2.circle(img, (x + dx, y + dy), 14, (70, 110, 35), -1)              # dark green end
    if hand is not None:
        cv2.ellipse(img, (SPOTS[hand][0] + 20, SPOTS[hand][1] + 60), (150, 110), 30, 0, 360, (120, 150, 215), -1)
    if shadow is not None:                                                        # sun through a window
        m = np.ones((720, 1280), np.float32)
        cv2.fillPoly(m, [np.array([[200, 0], [700, 0], [1000, 720], [500, 720]])], shadow)
        img *= cv2.GaussianBlur(m, (0, 0), 6)[..., None]
    img = img * gain + light + rng.normal(0, noise, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


class World(SimArm):
    """truth(hole, crowded, grip) is the real chance of a clean pull. The robot never sees it."""

    def __init__(self, poses, truth=None, seed=1, bump=0.0):
        super().__init__()
        self.poses, self.rng, self.bump = poses, random.Random(seed), bump
        self.truth = truth or (lambda hole, crowded, grip: 1.0)
        self.full, self.held, self.n, self.trace, self.boxed = [True] * 10, None, 0, [], 0
        self.gripping = None                            # (hole, how high, twisted yet?)

    def _hole_at(self):
        """Which hole and grip is the gripper around? Works out the height from the joints."""
        for name in self.poses.data:
            if name.endswith("_in"):
                h = int(name[4:-3])
                low, high = self.poses.get(name), self.poses.get(f"hole{h}_above")
                for up in sorted({g["higher"] for g in GRIPS}):
                    if all(abs(self.q[j] - (low[j] + (high[j] - low[j]) * up)) < 1e-6 for j in low if j != GRIP):
                        return h, up
        return None

    def _name(self):
        for name, p in self.poses.data.items():
            if all(abs(self.q[j] - v) < 1e-6 for j, v in p["joints"].items() if j != GRIP):
                return name
        return None

    def move(self, target, seconds):
        was = self.q[GRIP]
        super().move(target, seconds)
        now, at = self.q[GRIP], self._hole_at()
        self.trace.append(self._name() or (f"hole{at[0]}_in" if at else None))
        if at and now < was - 0.3 and self.full[at[0] - 1]:
            self.gripping = [*at, False]
        elif self.gripping and self.trace[-1] is None:
            self.gripping[2] = True                         # it turned while holding the plug
        elif self.gripping and self.trace[-1] == f"hole{self.gripping[0]}_above":
            (h, up, twisted), self.gripping = self.gripping, None
            grip = next(i for i, g in enumerate(GRIPS) if g["higher"] == up and bool(g["twist"]) == twisted)
            near = [b for p in PAIRS for b in p if h in p and b != h]
            crowded = any(self.full[b - 1] for b in near)
            if self.rng.random() < self.truth(h, crowded, grip):
                self.full[h - 1], self.held = False, h
                if crowded and self.rng.random() < self.bump:
                    self.full[near[0] - 1] = False
        if self.trace[-1] == "box" and now > was and self.held:
            self.held, self.boxed = None, self.boxed + 1

    def frame(self):
        self.n += 1
        return picture(self.full, light=5, seed=self.n)
