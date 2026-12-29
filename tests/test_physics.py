"""The simulation: real contact, a real camera picture, and the same game as on the table."""
import os
import sys

import pytest

if sys.platform.startswith("linux"):
    os.environ.setdefault("MUJOCO_GL", "egl")
pytest.importorskip("mujoco")

from simulate import FixedBrain, Simulation                               # noqa: E402
from stubborn.physics import HOLES, PhysicsArm, Table, TaughtPoses, teach  # noqa: E402


@pytest.fixture(scope="module")
def sim():
    try:
        return Simulation(0, error_mm=0.0, draw_arm=False)
    except Exception as e:
        pytest.skip(f"no way to draw here: {e}")


def test_nothing_moves_a_plug_but_the_gripper():
    t = Table(1)
    for h in HOLES:
        t.put(h)
    t.step(3)
    assert all(t.inside(h) for h in HOLES)


def test_a_pull_needs_a_good_grip():
    """Taught right it comes out and lands in the box. Taught 13 mm off, it closes on air."""
    from stubborn.game import Game
    from stubborn.shape import shift
    from simulate import settings
    for off, comes_out in ((0, True), (13, False)):
        t = Table(1)
        arm = PhysicsArm(t)
        poses = TaughtPoses(teach(t, arm, tune=False))
        for name in ("hole4_in", "hole4_above"):
            if off:
                poses.data[name]["joints"] = shift(poses.data[name]["joints"], (0, -off, 0))
        arm.start_at({**poses.get("box"), "_6": .212})
        t.put(4)
        t.step(.4)
        Game(arm, poses, None, None, None, None, None, None, settings()).pull(4)
        t.step(.5)
        assert t.inside(4) != comes_out and t.in_box(4) == comes_out


def test_the_eyes_see_the_simulated_board(sim):
    assert min(sim.contrast) > 15
    for full in ([1, 4, 8], [2, 3, 5, 6, 7, 9, 10], []):
        sim.fill(full)
        assert [s == "full" for s in sim.game.eyes.settled()] == [h in full for h in HOLES]


def test_a_whole_board(sim):
    r = sim.board()
    assert r["out"] == 10 and r["left"] == [] and r["eyes_wrong"] == 0


def test_the_twin_moves_along():
    class Twin:
        got = []

        def send(self, q):
            self.got.append(q)
    t = Table(1)
    arm = PhysicsArm(t)
    q = teach(t, arm, tune=False)["box"]["joints"]
    arm.start_at(q)
    arm.twin = Twin()
    arm.move({**q, "_1": q["_1"] + .3}, 1.0)
    assert 15 <= len(Twin.got) <= 21 and abs(Twin.got[-1]["_1"] - q["_1"] - .3) < .02 and len(Twin.got[-1]) == 6


def test_the_fixed_brain_never_changes_its_mind():
    b = FixedBrain([{"name": "a"}, {"name": "b"}], [])
    for _ in range(5):
        p = b.choose({3, 5}, {3, 5})
        assert (p["hole"], p["grip"]) == (3, 0)
        b.learn({"hole": 3, "crowded": False, "grip": 0, "ok": False, "bumped": []})
