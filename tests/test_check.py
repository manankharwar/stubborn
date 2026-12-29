"""The board check, with the poses taught on the real arm."""
import json

import numpy as np
import pytest

import check
from stubborn.arm import SimArm
from stubborn.shape import ARM, board_axes, gripper

REAL = {"hole1": ([-0.677, 0.758, -1.105, 1.735, -0.096], [-0.677, 0.559, -1.048, 1.73, -0.096]),
        "hole3": ([-0.866, 0.223, -0.331, 1.713, 1.191], [-0.866, -0.01, -0.321, 1.73, 1.191]),
        "hole4": ([-0.495, 0.52, -0.689, 1.592, -1.162], [-0.495, 0.412, -0.801, 1.693, -1.162]),
        "hole6": ([-0.654, -0.002, -0.077, 1.736, 0.249], [-0.654, -0.305, -0.055, 1.736, 0.249])}


def tip(q):
    return gripper([q[j] for j in ARM])[0] * 1000


@pytest.fixture
def table(tmp_path, monkeypatch):
    full = lambda v, g: {"units": "radians", "joints": {f"_{i}": x for i, x in enumerate([*v, g], 1)}}
    d = {f"{h}_{n}": full(v, 0.09) for h, pair in REAL.items() for n, v in zip(("in", "above"), pair)}
    rest = [-0.6, -0.8, 0.4, 1.6, 0.0]
    d |= {n: full(rest, g) for n, g in (("home", .2), ("box", .2), ("carry_board", .2),
                                       ("grip_open", .212), ("grip_wide", .512), ("grip_closed", 0))}
    d["hole1_in"]["command"] = {**d["hole1_in"]["joints"], "_2": 0.77}
    (tmp_path / "poses.json").write_text(json.dumps(d))
    (tmp_path / "config.json").write_text(open("config.example.json").read())
    monkeypatch.chdir(tmp_path)
    return d


class Spy(SimArm):
    def __init__(self):
        super().__init__()
        self.seen = []

    def send(self, joints):
        super().send(joints)
        self.seen.append(dict(self.q))


def run(answers, hole=1):
    arm, left = Spy(), iter(answers)
    check.main(hole, arm, lambda text: next(left))
    return arm, json.load(open("poses.json"))


def test_nothing_changes_without_a_correction(table):
    arm, after = run([""] * 5)
    assert after == table
    low = tip(table["hole1_in"]["command"])
    assert min(np.linalg.norm(tip(q) - low) for q in arm.seen) < 1.5
    assert min(tip(q)[2] for q in arm.seen) > low[2] - 2
    assert min(q["_6"] for q in arm.seen[30:]) > 0.2                  # it never closes


@pytest.mark.parametrize("who, moved", [("all", {"hole1", "hole3", "hole4", "hole6"}), ("one", {"hole1"}), ("no", set())])
def test_a_correction_moves_the_right_holes(table, who, moved):
    _, after = run(["", "left 4", "up 2 lower 1", "", "", "", "", who])
    up, left = board_axes(table)
    want = 4 * left + 2 * up - np.array([0, 0, 1])
    for h in REAL:
        for n in ("in", "above"):
            for part in table[f"{h}_{n}"].keys() - {"units"}:
                d = tip(after[f"{h}_{n}"][part]) - tip(table[f"{h}_{n}"][part])
                assert np.linalg.norm(d - (want if h in moved else 0)) < 1.2


def test_bad_words_and_quitting_are_safe(table):
    _, after = run(["", "sideways 3", "left", "left 40", "right 15", "right 15", "q", "no"])
    assert after == table


def test_the_box_drop(table):
    left = iter(["", "lower 30", "lower 200", "lower 20 left 5", ""])
    arm = Spy()
    check.drop(arm, lambda text: next(left))
    after = json.load(open("poses.json"))
    assert after["box"] == table["box"]
    d = tip(after["box_drop"]["joints"]) - tip(table["box"]["joints"])
    assert abs(d[2] + 50) < 1.2 and 3 < np.linalg.norm(d[:2]) < 7
    # and the game goes down before it opens, then back up
    from stubborn.arm import Poses
    from stubborn.game import Game
    cfg = {**json.load(open("config.json")), "units": "radians"}
    arm = Spy()
    g = Game(arm, Poses(), None, None, None, None, None, None, cfg)
    g.pull(1)
    low = tip(after["box_drop"]["joints"])
    opened = next(q for q in arm.seen[len(arm.seen) // 2:] if q["_6"] > 0.3)
    assert np.linalg.norm(tip(opened) - low) < 1
    assert np.linalg.norm(tip(arm.q) - tip(table["box"]["joints"])) < 1


def test_leaving_the_box_alone(table):
    left = iter(["", "lower 30", "q"])
    check.drop(Spy(), lambda text: next(left))
    assert json.load(open("poses.json")) == table


def test_trying_a_pull_from_the_last_stop(table):
    d = json.load(open("poses.json"))
    d["box_drop"] = {"units": "radians", "joints": {**d["box"]["joints"], "_2": -0.7}}
    json.dump(d, open("poses.json", "w"))
    arm, after = run(["", "", "", "", "grip", "n", "", "down 3", "grip", "y", "one"])
    up, _ = board_axes(table)
    assert np.linalg.norm(tip(after["hole1_in"]["command"]) - tip(table["hole1_in"]["command"]) + 3 * up) < 1.2
    closed = [q for q in arm.seen if q["_6"] < 0.02]
    low = tip(after["hole1_in"]["command"])
    assert np.linalg.norm(tip(closed[-1]) - tip(d["box_drop"]["joints"])) < 1      # carried it to the box
    assert min(np.linalg.norm(tip(q) - low) for q in closed) < 1.2                  # and closed at the corrected spot


CLICKS = {1: (723, 764), 2: (717, 681), 3: (707, 610), 4: (615, 765), 5: (614, 687), 6: (609, 615),
          7: (683, 708), 8: (653, 708), 9: (677, 631), 10: (647, 632)}


@pytest.mark.parametrize("hole", [7, 8, 9, 10])
def test_a_hole_that_was_never_taught(table, hole):
    json.dump([[*CLICKS[h], 13] for h in range(1, 11)], open("holes.json", "w"))
    arm, after = run(["", "left 2", "lower 10", "", "", "", "lower 5", "", "yes"], hole)
    up, left = board_axes(table)
    p, r = gripper([after[f"hole{hole}_in"]["joints"][j] for j in ARM])
    corners = np.mean([tip(table[f"hole{h}_in"]["joints"]) for h in (1, 3, 4, 6)], axis=0)
    assert np.linalg.norm((p * 1000 - corners)[:2]) < 35                         # inside the board
    assert abs(r[:, 0] @ left) < 0.1                                             # fingers in line with the bar
    above = tip(after[f"hole{hole}_above"]["joints"])
    assert np.linalg.norm(above - p * 1000 - [0, 0, 40]) < 1.5
    assert all(q["_4"] <= 1.75 and abs(q["_5"]) < 1.7 for q in arm.seen) and {k: v for k, v in after.items() if f"hole{hole}_" not in k} == table


def test_saying_no_to_a_new_hole(table):
    json.dump([[*CLICKS[h], 13] for h in range(1, 11)], open("holes.json", "w"))
    assert run(["", "", "", "", "", "no"], 7)[1] == table


@pytest.mark.parametrize("word, sign", [("cw", -1), ("ccw", 1)])
def test_turning_the_wrist(table, word, sign):
    _, after = run(["", f"{word} 40", "", "", "", "", "one"])
    for part in ("joints", "command"):
        a, b = table["hole1_in"][part], after["hole1_in"][part]
        x, y = (gripper([q[j] for j in ARM])[1][:, 0] for q in (a, b))
        turn = np.degrees(np.arctan2(x[0] * y[1] - x[1] * y[0], x[0] * y[0] + x[1] * y[1]))    # seen from above
        assert abs(turn - sign * 40) < 3 and np.linalg.norm(tip(a) - tip(b)) < 1.2
    assert after["hole3_in"] == table["hole3_in"]
