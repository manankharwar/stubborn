"""Play.

    python run.py                    play until you press Ctrl+C
    python run.py --tries 20         stop after 20 tries and print the score
    python run.py --film             the same, with the big page for filming, and it saves what the camera saw
    python run.py --only 3           pull hole 3 once, no camera. Do this first
    python run.py --arm playground --only 3    the same, but only the twin on screen moves
"""
import argparse
import json
import os
import time

from stubborn.arm import Poses, open_arm
from stubborn.brain import Brain, fingerprint
from stubborn.cloud import Cloud
from stubborn.film import Film
from stubborn.game import BASICS, Game, taught_holes
from stubborn.memory import Memory
from stubborn.show import Live
from stubborn.store import Store
from stubborn.vision import Camera, Eyes, HoleWatcher, StillGate
from stubborn.voice import Voice

p = argparse.ArgumentParser()
p.add_argument("--arm", default="live", choices=["live", "playground", "direct"])
p.add_argument("--only", type=int)
p.add_argument("--grip", type=int, default=0, help="with --only: which grip to use, 0 is the taught one")
p.add_argument("--tries", type=int, default=0)
p.add_argument("--quiet", action="store_true")
p.add_argument("--film", action="store_true", help="the big page for filming, and keep what the camera saw")
a = p.parse_args()
cfg = json.load(open("config.json"))
cfg["units"] = "percent" if a.arm == "direct" else "radians"
poses = Poses()
holes = taught_holes(poses, cfg["holes"])
wrong = poses.wrong_units(cfg["units"])
if poses.missing(BASICS) or wrong or not holes or (a.only and a.only not in holes):
    raise SystemExit(f"Teach first: {poses.missing(BASICS) or wrong or a.only or 'at least one hole'}")

setups = {h: fingerprint(poses, h, cfg["grips"]) for h in holes}
arm = open_arm(a.arm, cfg)
if a.only:
    g = Game(arm, poses, None, None, None, None, None, None, cfg)
    __import__("termios").tcflush(0, 0); input(f"Hole {a.only}, hands clear? Press Enter. ")
    try:
        g.pull(a.only, a.grip)
        g.rest()
    finally:
        arm.close()
    raise SystemExit

store = Store(uri=os.environ.get("MONGODB_URI"))
brain = Brain(cfg["grips"], cfg["pairs"], setups, store.all())
watcher = HoleWatcher.load()
eyes = Eyes(Camera(cfg["camera"]), watcher, StillGate())
cloud = Cloud(getattr(arm, "twin", None), getattr(arm, "cw", None), cfg["workflow_id"])
g = Game(arm, poses, eyes, brain, Voice(not a.quiet), Memory(holes=cfg["holes"]), cloud, store, cfg)
film = Film(g, record="film") if a.film else None
g.show = live = Live(g, watcher.holes, film=film)
if film:
    film.live = live
print(f"Holes: {holes}\nMemory: {store.status}, {brain.used} tries count for this setup\nLive page: {live.address()}"
      + (f"\nFilm page: {live.address()}film" if film else ""))
if film:
    film.start()
__import__("termios").tcflush(0, 0); input("Hands clear of the arm? Press Enter to start. Ctrl+C stops. ")
if film:
    film.t0 = time.monotonic()
try:
    g.rest()
    g.voice.say("start")
    while not a.tries or g.tries < a.tries:
        r = g.step()
        if r:
            print(f"  hole {r['hole']:2d}  grip {r['grip']}  expected {r['chance']:.0%}  "
                  f"{'out' if r['ok'] else 'MISSED' if r['ok'] is False else 'unsure'}  {r['seconds']} s")
except KeyboardInterrupt:
    print("\nstopped")
finally:
    if g.tries:
        g.finish()
        clean = sum(1 for r in store.all() if r["round"] == g.round and r["ok"] and not r["bumped"])
        print(f"\nSCORE: {g.out} plugs out in {g.tries} tries, {clean} of them clean. Memory: {store.status}")
        if cloud.workflow_id:
            cloud.q.join()
            print("coach:", cloud.advice)
    g._go("carry_board", "grip_open", 1.5)
    g._go("home", "grip_open", 2.0)
    if film:
        film.stop()
    arm.close()
