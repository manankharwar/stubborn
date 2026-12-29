import json

import numpy as np
import pytest

import teach
from stubborn.arm import Poses, SimArm, correct_sag
from stubborn.brain import Brain, fingerprint
from stubborn.cloud import Cloud
from stubborn.game import BASICS, Game, taught_holes
from stubborn.memory import Memory
from stubborn.store import Store
from stubborn.vision import EMPTY, FULL, Eyes, HoleWatcher, StillGate, cut, photo_sets
from stubborn.voice import Voice
from world import CFG, GRIPS, HOLES, OPEN, PAIRS, FakePoses, World, picture


def watcher():
    return HoleWatcher(HOLES, [(picture(s, seed=i), s) for i, s in enumerate(photo_sets(10).values())])


def make(tmp_path, truth=None, seed=1, taught=range(1, 11), bump=0.0, history=()):
    poses = FakePoses(taught)
    w = World(poses, truth, seed, bump)
    setups = {h: fingerprint(poses, h, GRIPS) for h in taught}
    g = Game(w, poses, Eyes(w, watcher(), StillGate(need=2), votes=3), Brain(GRIPS, PAIRS, setups, history),
             Voice(False, seed), Memory(str(tmp_path / "m.json")), Cloud(), Store(str(tmp_path / "tries.jsonl")), CFG)
    return w, g


# seeing ---------------------------------------------------------------------
@pytest.mark.parametrize("light", [{"light": -40}, {"light": 20}, {"gain": 0.8}, {"gain": 1.15}, {"shadow": 0.75}])
def test_reads_mixed_boards_when_the_light_changes(light):
    w, rng = watcher(), np.random.default_rng(3)
    for n in range(40):
        full = [bool(x) for x in rng.integers(0, 2, 10)]
        assert w.look(picture(full, seed=n, **light)) == [FULL if f else EMPTY for f in full]


def test_a_hard_shadow_may_make_it_unsure_but_never_wrong():
    w, rng = watcher(), np.random.default_rng(4)
    for n in range(40):
        full = [bool(x) for x in rng.integers(0, 2, 10)]
        for seen, f in zip(w.look(picture(full, seed=n, shadow=0.55)), full):
            assert seen in (FULL if f else EMPTY, "unsure")


def test_photos_separate_every_close_pair():
    odd = photo_sets(10)["odd"]
    for pairs in (PAIRS, json.load(open("config.example.json"))["pairs"]):
        assert all(odd[a - 1] != odd[b - 1] for a, b in pairs)


def test_hand_over_a_full_hole_is_never_called_empty():
    w = watcher()
    for h in range(10):
        assert w.look(picture([True] * 10, hand=h))[h] != EMPTY


def test_gate_waits_for_the_hand_to_leave():
    g = StillGate(need=5)
    for i in range(20):
        assert not g.update(picture([True] * 10, hand=i % 6, seed=i))
    assert any(g.update(picture([True] * 10, seed=i)) for i in range(10))


# playing --------------------------------------------------------------------
def test_clears_the_whole_board(tmp_path):
    w, g = make(tmp_path)
    while g.step():
        pass
    assert w.full == [False] * 10 and w.boxed == 10 and (g.out, g.tries) == (10, 10)
    assert "tries" not in g.voice.log[-1]


def test_travels_high_and_comes_down_from_above(tmp_path):
    w, g = make(tmp_path)
    w.full = [False] * 10
    w.full[2] = True
    g.step()
    t = [x for i, x in enumerate(w.trace) if x and (i == 0 or w.trace[i - 1] != x)]
    assert t == ["carry_board", "hole3_in", "hole3_above", "carry_board", "box"]


def test_free_plugs_come_before_crowded_ones(tmp_path):
    w, g = make(tmp_path)
    order = []
    while (r := g.step()):
        order.append((r["hole"], r["crowded"]))
    assert {h for h, _ in order[:6]} == {1, 2, 3, 4, 5, 6}
    assert [c for _, c in order[6:]] == [True, False, True, False]      # one from a pair, then its freed neighbour


def test_only_touches_holes_it_was_taught(tmp_path):
    w, g = make(tmp_path, taught=[1, 3, 4, 6])
    while g.step():
        pass
    assert [i + 1 for i, f in enumerate(w.full) if not f] == [1, 3, 4, 6]


def test_notices_what_a_person_puts_in(tmp_path):
    w, g = make(tmp_path)
    w.full = [False] * 10
    assert g.step() is None and g.you == 0
    w.full[4] = True
    assert g.step()["hole"] == 5 and g.you == 1
    w.full[0] = w.full[1] = True
    g.step()
    assert g.you == 3 and any(x.startswith("2") for x in g.voice.log)


def test_gives_up_after_three_misses_then_forgives(tmp_path):
    w, g = make(tmp_path, truth=lambda h, c, k: 0.0)
    w.full = [False] * 10
    w.full[1] = True
    for _ in range(3):
        assert g.step()["ok"] is False
    assert g.blocked == {2} and g.step() is None and g.memory.d["help"] == 1
    w.full[1] = False
    g.step()
    assert g.blocked == set() and g.misses == {}


def test_a_knocked_out_neighbour_counts_as_a_bad_pull(tmp_path):
    w, g = make(tmp_path, bump=1.0)
    w.full = [False] * 6 + [True, True, False, False]
    r = g.step()
    assert r["ok"] and r["crowded"] and len(r["bumped"]) == 1
    assert g.brain.own[(r["hole"], True, r["grip"])] == (1, 0)


# learning -------------------------------------------------------------------
def test_one_miss_is_enough_to_try_another_grip(tmp_path):
    w, g = make(tmp_path, truth=lambda h, c, k: float(k == 1))
    w.full = [False] * 10
    w.full[0] = True
    assert g.step()["grip"] == 0
    assert g.step()["grip"] == 1 and not w.full[0]
    w.full[0] = True
    assert g.step()["grip"] == 1                                       # and it remembers next time


def test_memory_survives_a_restart_and_teaching_again_clears_only_that_hole(tmp_path):
    w, g = make(tmp_path, truth=lambda h, c, k: float(k == 1))
    for _ in range(12):
        g.step()
    rows = Store(str(tmp_path / "tries.jsonl")).all()
    assert len(rows) == 12
    setups = dict(g.brain.setups)
    assert Brain(GRIPS, PAIRS, setups, rows).own == g.brain.own
    setups[1] = "taught again"
    fresh = Brain(GRIPS, PAIRS, setups, rows)
    assert not any(k[0] == 1 for k in fresh.own) and any(k[0] == 2 for k in fresh.own)


def test_fingerprint_changes_only_with_the_taught_pose(tmp_path):
    p = FakePoses()
    a = fingerprint(p, 1, GRIPS), fingerprint(p, 2, GRIPS)
    p.data["hole1_in"]["command"] = {"_1": 9}                          # tuning is not teaching
    assert fingerprint(p, 1, GRIPS) == a[0]
    p.data["hole1_in"]["joints"]["_1"] += 0.05
    assert fingerprint(p, 1, GRIPS) != a[0] and fingerprint(p, 2, GRIPS) == a[1]


def test_every_command_stays_in_the_range_the_driver_accepts(tmp_path):
    w, g = make(tmp_path)
    w.poses.data["grip_closed"]["joints"]["_6"] = -0.06              # taught before the fix
    sent = []
    send = w.send
    w.send = lambda q: (sent.append(q.get("_6", 1)), send(q))
    for grip in range(3):
        g.pull(1, grip)
    assert min(sent) == 0.0


def test_unsure_results_teach_nothing():
    b = Brain(GRIPS, PAIRS)
    assert not b.learn({"hole": 1, "crowded": False, "grip": 0, "ok": None}) and b.own == {}


# storage and extras ---------------------------------------------------------
class FakeCollection:
    def __init__(self, rows=(), broken=False):
        self.rows, self.broken = {r["_id"]: r for r in rows}, broken

    def find(self, _):
        if self.broken:
            raise ConnectionError("no wifi")
        return list(self.rows.values())

    def replace_one(self, key, row, upsert):
        if self.broken:
            raise ConnectionError("no wifi")
        self.rows[key["_id"]] = row


def test_database_and_local_file_end_up_the_same(tmp_path):
    f = str(tmp_path / "t.jsonl")
    Store(f).add({"_id": "a", "t": 1})                                 # made while offline
    db = FakeCollection([{"_id": "b", "t": 2}])                        # made on another day
    s = Store(f, collection=db)
    s.add({"_id": "c", "t": 3})
    s.q.join()
    assert [r["_id"] for r in s.all()] == ["a", "b", "c"] and set(db.rows) == {"a", "b", "c"}
    assert [r["_id"] for r in Store(f).all()] == ["a", "b", "c"] and s.status == "MongoDB"


def test_no_internet_never_loses_a_try(tmp_path):
    f, db = str(tmp_path / "t.jsonl"), FakeCollection()
    s = Store(f, collection=db)
    db.broken = True
    s.add({"_id": "a", "t": 1})
    s.q.join()
    assert s.errors == 1 and "ConnectionError" in s.status and "wifi" not in s.status
    db.broken = False
    Store(f, collection=db).q.join()
    assert set(db.rows) == {"a"}
    assert Store(f, collection=FakeCollection(broken=True)).status.startswith("this Pi only")


def test_a_bad_database_address_does_not_stop_the_robot(tmp_path):
    s = Store(str(tmp_path / "t.jsonl"), uri="mongodb+srv://not a real address")
    assert s.col is None and s.status.startswith("this Pi only") and "address" not in s.status


def test_half_a_line_after_a_power_cut_is_skipped(tmp_path):
    f = tmp_path / "t.jsonl"
    f.write_text('{"_id": "a", "t": 1}\n{"_id": "b", "t"')
    s = Store(str(f))
    s.add({"_id": "c", "t": 3})
    assert [r["_id"] for r in Store(str(f)).all()] == ["a", "c"]


def test_learns_your_favourite_hole(tmp_path):
    w, g = make(tmp_path)
    w.full = [False] * 10
    g.step()
    for _ in range(4):
        w.full[3] = True
        g.step()
    assert g.memory.favourite() == 3 and any("4" in x and "hole" in x.lower() for x in g.voice.log)


def test_cloud_trouble_never_stops_the_game(tmp_path):
    class Broken:
        class alerts:
            @staticmethod
            def create(**kw):
                raise ConnectionError("no wifi")
    w, g = make(tmp_path)
    g.cloud = Cloud(twin=Broken())
    assert g.step()["ok"]
    g.cloud.q.join()
    assert g.cloud.errors >= 1


# the arm --------------------------------------------------------------------
def test_moves_are_smooth():
    arm, path = SimArm(), []
    send = arm.send
    arm.send = lambda q: (path.append(q["_1"]), send(q))
    arm.move({"_1": 1.0}, 2.0)
    jumps = [b - a for a, b in zip(path, path[1:])]
    assert len(path) == 40 and path[-1] == 1.0 and min(jumps) >= 0 and max(jumps) < 0.04


REAL = {"_1": -0.843, "_2": -0.174, "_3": 0.269, "_4": 1.279, "_5": -1.399, "_6": 0.144}      # hole 3 on the real arm


def test_small_moves_are_exact_and_keep_the_gripper_upright():
    from stubborn.shape import ARM, away, gripper, shift
    p0, r0 = gripper([REAL[j] for j in ARM])
    for mm in ((5, 0, 0), (0, -5, 0), (0, 0, 40), tuple(away(REAL) * 5)):
        q = shift(REAL, mm)
        p, r = gripper([q[j] for j in ARM])
        assert np.allclose((p - p0) * 1000, mm, atol=0.5) and r[:, 2] @ r0[:, 2] > 0.999
        assert q["_5"] == REAL["_5"] and q["_6"] == REAL["_6"]
    assert shift(REAL, (400, 0, 0)) is None


def test_comes_down_beside_the_plug_then_slides_in(tmp_path):
    from stubborn.shape import ARM, away, gripper
    w, g = make(tmp_path)
    w.poses.data["hole3_in"]["joints"] = dict(REAL)
    path = []
    move = w.move
    w.move = lambda q, s: (path.append(dict(q)), move(q, s))
    g.pull(3)
    at = [gripper([q[j] for j in ARM])[0] * 1000 if "_1" in q else None for q in path]
    beside, there = at[2], at[3]
    assert np.allclose(beside - there, away(REAL) * 5, atol=0.5)
    assert path[2]["_6"] > OPEN and "_1" not in path[4] and path[4]["_6"] < path[3]["_6"]


def test_teaching_list(tmp_path):
    p = Poses(str(tmp_path / "p.json"))
    assert teach.wanted(["1", "3"], p, 10) == BASICS + ["hole1_in", "hole1_above", "hole3_in", "hole3_above"]
    for n in BASICS + ["hole1_in", "hole1_above"]:
        p.save(n, {"_1": 0.5}, "radians")
    assert taught_holes(p, 10) == [1]
    assert teach.wanted(["1", "3"], p, 10) == ["hole3_in", "hole3_above"]
    assert teach.wanted(["hole1_in"], p, 10) == ["hole1_in"]          # by name means again
    assert len(teach.wanted([], p, 10)) == 18
    with pytest.raises(SystemExit):
        teach.wanted(["11"], p, 10)
    assert all(teach.hint(n) for n in BASICS + ["hole10_in", "hole10_above"])


def test_tuning_removes_the_sag():
    class Sagging(SimArm):
        def read(self):
            return {j: v * 0.98 - 0.03 for j, v in self.q.items()}     # never quite gets there
    arm = Sagging()
    want = {"_2": -0.4, "_3": 0.7, "_4": 1.1}
    arm.move(want, 1.0)
    cmd, before, after = correct_sag(arm, want, want)
    assert before > 0.04 and after < 0.002
    assert all(abs(cmd[j] - want[j]) <= 0.12 for j in want)


def test_tuned_command_is_used_and_teaching_again_clears_it(tmp_path):
    p = Poses(str(tmp_path / "p.json"))
    p.save("hole1_in", {"_1": 0.5}, "radians")
    p.set_command("hole1_in", {"_1": 0.53})
    assert Poses(p.path).get("hole1_in") == {"_1": 0.53}
    p.save("hole1_in", {"_1": 0.6}, "radians")
    assert p.get("hole1_in") == {"_1": 0.6}


def test_config_matches_the_game():
    assert set(CFG) <= set(json.load(open("config.example.json")))


def test_cut_keeps_only_the_table():
    img = np.zeros((1080, 1920, 3), np.uint8)
    assert cut(img, [0.25, 0.5, 0.5, 0.25]).shape == (270, 960, 3)


TAUGHT = {1: [-0.677, 0.758, -1.105, 1.735, -0.096, 0.088], 3: [-0.843, -0.174, 0.269, 1.279, -1.399, 0.144],
        4: [-0.495, 0.52, -0.689, 1.592, -1.162, 0.065], 6: [-0.641, 0.061, -0.043, 1.732, 0.113, 0.126]}


def test_grip_advice_on_real_positions():
    from stubborn.shape import grip_advice
    joints = lambda v: {f"_{i}": x for i, x in enumerate(v, 1)}
    data = {f"hole{h}_in": {"joints": joints(v)} for h, v in TAUGHT.items()}
    ask = lambda h, v: " ".join(grip_advice(data, h, joints(v), PAIRS))
    bad = ask(2, [-0.756, 0.416, -0.64, 1.727, 0.734, 0.011])
    assert "almost shut" in bad and "clockwise" in bad and "counter" not in bad and "higher" in bad
    turned = [-0.756, 0.416, -0.64, 1.727, 0.734 - 1.1, 0.09]                    # the wrist as advised
    assert "clockwise" not in ask(2, turned) and "shut" not in ask(2, turned)
    assert ask(1, TAUGHT[1]) == ask(6, TAUGHT[6]) == ""
    assert grip_advice({}, 1, joints(TAUGHT[1]), PAIRS) == []
    assert "higher" not in ask(7, turned)                                         # the middle blocks are raised
