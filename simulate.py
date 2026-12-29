"""Stubborn in a physics simulation. No robot needed, and the same brain, eyes and moves as on the real one.

    python simulate.py                     one full board of ten, with the robot's reasons
    python simulate.py --boards 20         keep refilling the board, and watch it learn
    python simulate.py --film              the same live page as the real robot, at real speed
    python simulate.py --twin              your Cyberwave twin moves along, in Playground
    python simulate.py --compare 20        does learning help? 20 tables, with and without it
    python simulate.py --tolerance 9       how wrong can the teaching be? 9 tables for each of 0 to 7 mm

The arm is the official SO-101 model in MuJoCo. A plug only comes out if two fingers really squeeze it hard enough.
Every hole is taught a few millimetres wrong on purpose, and every plug sticks a different amount, so it does miss.
"""
import argparse
import json
import os
import sys
import tempfile
import time

if sys.platform.startswith("linux"):
    os.environ.setdefault("MUJOCO_GL", "egl")             # draws without a screen

import numpy as np

from stubborn.brain import Brain, fingerprint
from stubborn.cloud import Cloud
from stubborn.game import Game
from stubborn.memory import Memory
from stubborn.physics import HOLES, PhysicsArm, PhysicsCamera, Table, TaughtPoses, hole_at, teach
from stubborn.store import Store
from stubborn.vision import EMPTY, Eyes, HoleWatcher, StillGate, photo_sets, size_holes
from stubborn.voice import Voice

HERE = os.path.dirname(os.path.abspath(__file__))


def settings():
    with open(os.path.join(HERE, "config.example.json")) as f:
        return {**json.load(f), "units": "radians", "speed": 1.0}


class FixedBrain(Brain):
    """The usual way: always the lowest hole, always the taught grip, whatever happened before."""

    def best_grip(self, hole, full):
        return 0

    def choose(self, full, allowed):
        left = sorted(set(full) & set(allowed))
        return super().choose({left[0]}, {left[0]}) if left else None


class Simulation:
    def __init__(self, seed=0, error_mm=2.0, brain=Brain, size=(960, 540), quiet=True, stick=(1.5, 4.0), draw_arm=True):
        self.cfg, self.dir = settings(), tempfile.mkdtemp()
        self.table = Table(seed, stick, picture=size)
        self.arm = PhysicsArm(self.table)
        self.poses = TaughtPoses(teach(self.table, self.arm, error_mm, rng=np.random.default_rng(1000 + seed)))
        self.arm.start_at({**self.poses.get("box"), "_6": .212})
        self.camera = PhysicsCamera(self.table, size, draw_arm=draw_arm)
        spots = size_holes([self.camera.spot(hole_at(h)) for h in HOLES])
        photos = []
        for states in photo_sets(10).values():            # the same four photos look.py asks for
            self.fill([h for h in HOLES if states[h - 1]])
            photos.append((self.camera.frame(), states))
        self.fill([])
        self.spots, watcher = spots, HoleWatcher(spots, photos)
        self.contrast = watcher.contrast()
        g = self.cfg["grips"]
        eyes = Eyes(self.camera, watcher, StillGate(need=4), votes=3, clock=lambda: self.table.time)
        self.game = Game(self.arm, self.poses, eyes, brain(g, self.cfg["pairs"], {h: fingerprint(self.poses, h, g) for h in HOLES}),
                         Voice(False, seed), Memory(os.path.join(self.dir, "m.json")), Cloud(), Store(os.path.join(self.dir, "t.jsonl")),
                         self.cfg, clock=lambda: self.table.time)
        if quiet:
            self.game.voice.say = lambda *a, **k: ""

    def fill(self, holes):
        """The person: takes every plug away, then puts these ones in."""
        for h in HOLES:
            self.table.take(h)
        for h in holes:
            self.table.put(h)
        self.table.step(.4)

    def close(self):
        """Give the drawing memory back. It matters when many tables are played after each other."""
        self.camera.r.close()
        self.__dict__.clear()                             # nothing points in a circle any more, so it is freed right away

    def board(self, each=None):
        """Fill all ten holes and let it play until nothing is left that it can pull."""
        g = self.game
        self.fill(HOLES)
        g.before, g.blocked, g.misses = None, set(), {}
        rows, t0 = [], self.table.time
        while (r := g.step()):
            truth = not self.table.inside(r["hole"])
            rows.append({**r, "really_out": truth, "in_box": self.table.in_box(r["hole"])})
            if each:
                each(rows[-1])
        left = [h for h in HOLES if self.table.inside(h)]
        return {"tries": len(rows), "out": sum(bool(r["ok"]) for r in rows), "left": left, "rows": rows, "seconds": self.table.time - t0,
                "eyes_wrong": sum(r["ok"] is not None and r["ok"] != r["really_out"] for r in rows)}


def quick(sim):
    """Fewer pictures for each look. There are no hands and there is no flicker here, so the answers stay the same."""
    sim.game.eyes.gate.need, sim.game.eyes.votes = 2, 1
    return sim


def compare(tables, boards, error_mm):
    """Does learning help? The same tables twice, the second time always the lowest hole and the taught grip."""
    print(f"{tables} tables, {boards} boards of ten on each, every hole taught about {error_mm:g} mm wrong")
    for name, brain in (("learning", Brain), ("fixed order, taught grip", FixedBrain)):
        missed = left = 0
        for s in range(tables):
            sim = quick(Simulation(s, error_mm, brain, draw_arm=False))      # the arm rests outside the board anyway
            for _ in range(boards):
                r = sim.board()
                missed += sum(t["ok"] is False for t in r["rows"])
                left += len(r["left"])
            sim.close()
        print(f"  {name:26s} missed {missed} times, and left {left} of {10 * tables * boards} plugs behind", flush=True)


def tolerance(tables):
    """How far off can a hole be taught before it stops working? One board of ten on every table."""
    print("off     first try   in the end   in the box      (normal spread on each axis, a little less in height)")
    for mm in range(8):
        first = out = box = 0
        for k in range(tables):
            sim = quick(Simulation(mm * tables + k, float(mm), draw_arm=False))
            r, seen = sim.board(), set()
            out += 10 - len(r["left"])
            for t in r["rows"]:
                first += t["ok"] is True and t["hole"] not in seen
                box += t["really_out"] and bool(t["in_box"])
                seen.add(t["hole"])
            sim.close()
        n = 10 * tables
        print(f"{mm} mm  {first:3d} of {n} {first / n:4.0%}  {out:3d} {out / n:4.0%}  {box:3d} {box / n:4.0%}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--boards", type=int, default=1)
    p.add_argument("--error", type=float, default=2.0, help="how many millimetres off each hole was taught")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--film", action="store_true", help="show the live page")
    p.add_argument("--twin", action="store_true", help="needs your twin in config.json and CYBERWAVE_API_KEY")
    p.add_argument("--compare", type=int, metavar="TABLES")
    p.add_argument("--tolerance", type=int, metavar="TABLES")
    a = p.parse_args()
    if a.compare:
        raise SystemExit(compare(a.compare, a.boards if a.boards > 1 else 4, a.error))
    if a.tolerance:
        raise SystemExit(tolerance(a.tolerance))
    sim = Simulation(a.seed, a.error, quiet=False)
    print("Simulation, not the real robot. Camera scores:", " ".join(f"{c:.0f}" for c in sim.contrast), "(8 is enough)")
    if a.film or a.twin:                                  # no faster than a real arm
        sim.table.listeners.append(lambda t, start=time.monotonic() - sim.table.time: time.sleep(max(0, start + t.time - time.monotonic())))
    if a.twin:
        from stubborn.arm import CyberwaveArm
        with open("config.json") as f:
            sim.arm.twin = CyberwaveArm(json.load(f)["twin_id"], "playground")
        sim.game.cloud = Cloud(sim.arm.twin.twin)
    if a.film:
        from stubborn.film import Film
        from stubborn.show import Live
        film = Film(sim.game, label="Simulation")
        film._picture = lambda: sim.camera.last[1]        # only this thread may draw, the page just shows the newest picture
        sim.table.listeners.append(lambda t, seen=[0.0]: t.time - seen[0] > .1 and (seen.__setitem__(0, t.time), sim.camera.snap()))
        sim.game.show = film.live = live = Live(sim.game, sim.spots, host="127.0.0.1", film=film)
        film.start()
        input(f"Open http://localhost:{live.port}/{live.key}/film in your browser, then press Enter here. ")
    for n in range(a.boards):
        print(f"\nBoard {n + 1}")
        r = sim.board(lambda r: print(f"  hole {r['hole']:2d}  {sim.cfg['grips'][r['grip']]['name']:20s} expected {r['chance']:.0%}  "
                                      f"{'out' if r['ok'] else 'MISSED' if r['ok'] is False else 'unsure'}  {r['seconds']} s"))
        print(f"SCORE: {r['out']} plugs out in {r['tries']} tries, {r['seconds']:.0f} simulated seconds"
              + (f". It needs help with {r['left']}" if r["left"] else ""))
