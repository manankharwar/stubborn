"""Play against a pretend table, no robot needed.

    python rehearse.py              one evening of play, with the robot's reasons
    python rehearse.py --compare    does learning help? 300 pretend evenings, with and without it

The pretend table has made up chances, so this checks the thinking, not the real arm.
"""
import random
import sys
import tempfile

sys.path.insert(0, "tests")
from stubborn.brain import Brain, fingerprint
from stubborn.cloud import Cloud
from stubborn.game import Game
from stubborn.memory import Memory
from stubborn.store import Store
from stubborn.vision import Eyes, HoleWatcher, StillGate, photo_sets
from stubborn.voice import Voice
from world import CFG, GRIPS, HOLES, PAIRS, FakePoses, World, picture


def pretend_truth(seed):
    """Real chances the robot never sees. For some holes the taught grip is not the best one."""
    r, table = random.Random(seed), {}
    for h in range(1, 11):
        best = r.choice([0, 0, 0, 1, 2])
        for c in (False, True):
            for g in range(3):
                table[h, c, g] = (r.uniform(0.85, 0.98) if g == best else r.uniform(0.3, 0.8)) - 0.25 * c
    return lambda h, c, g: table[h, c, g]


def compare(evenings=300, boards=12):
    """How many tries it takes to clear ten plugs. Same pretend tables, two ways of choosing."""
    print("Average tries to clear a full board of ten (ten is perfect)")
    for name in ("learning", "fixed order, taught grip"):
        total = [0] * boards
        for e in range(evenings):
            truth, rng, brain = pretend_truth(e), random.Random(1000 + e), Brain(GRIPS, PAIRS)
            for b in range(boards):
                full = set(range(1, 11))
                while full:
                    if name == "learning":
                        p = brain.choose(full, full)
                        h, g, c = p["hole"], p["grip"], p["crowded"]
                    else:
                        h, g = min(full), 0
                        c = brain.crowded(h, full)
                    ok = rng.random() < truth(h, c, g)
                    brain.learn({"hole": h, "crowded": c, "grip": g, "ok": ok, "bumped": []})
                    total[b] += 1
                    full = full - {h} if ok else full
        print(f"  {name:26s} board 1: {total[0] / evenings:.1f}    board {boards}: {total[-1] / evenings:.1f}")


def play(rounds=4):
    poses, tmp = FakePoses(), tempfile.mkdtemp()
    w = World(poses, pretend_truth(3), seed=7)
    eyes = Eyes(w, HoleWatcher(HOLES, [(picture(s), s) for s in photo_sets(10).values()]), StillGate(need=2), votes=3)
    brain = Brain(GRIPS, PAIRS, {h: fingerprint(poses, h, GRIPS) for h in range(1, 11)})
    g = Game(w, poses, eyes, brain, Voice(False, 3), Memory(tmp + "/m.json"), Cloud(), Store(tmp + "/t.jsonl"), CFG)
    g.show = lambda phase, pick, **k: phase == "pulling" and print("\n" + pick["why"])
    for n in range(rounds):
        print(f"\n--- You fill all ten holes. Round {n + 1} ---")
        w.full, g.blocked, g.misses, t = [True] * 10, set(), {}, g.tries
        while g.step():
            pass
        print(f"\nRound {n + 1}: {g.tries - t} tries for 10 plugs")


if __name__ == "__main__":
    compare() if "--compare" in sys.argv else play()
