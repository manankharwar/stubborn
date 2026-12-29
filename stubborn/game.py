"""See, decide, act, check, learn. This file is the whole behaviour."""
import time
import uuid

from .shape import away, shift
from .vision import EMPTY, FULL, UNSURE

BASICS = ["home", "box", "carry_board", "grip_open", "grip_wide", "grip_closed"]


def hole_poses(hole):
    return [f"hole{hole}_in", f"hole{hole}_above"]     # taught in this order: grip it, then lift it out


def taught_holes(poses, holes):
    """The robot plays with every hole it has been taught. You can start with four and add more."""
    return [h for h in range(1, holes + 1) if not poses.missing(hole_poses(h))]


class Game:
    def __init__(self, arm, poses, eyes, brain, voice, memory, cloud, store, cfg, show=None, clock=time.monotonic):
        self.arm, self.poses, self.eyes, self.brain = arm, poses, eyes, brain
        self.voice, self.memory, self.cloud, self.store = voice, memory, cloud, store
        self.cfg, self.show, self.clock = cfg, show or (lambda **k: None), clock
        self.grip = cfg["gripper_joint"]
        self.holes = taught_holes(poses, cfg["holes"])
        self.blocked, self.misses = set(), {}
        self.before = None                               # what the board looked like after the last move
        self.out = self.tries = self.you = 0
        self.stage = ""                                  # where the current pull is, for the film page
        self.round = uuid.uuid4().hex[:8]

    # movement -----------------------------------------------------------------
    def _go(self, name, gripper, seconds, extra=None):
        q = dict(extra or self.poses.get(name))
        q[self.grip] = self._gripper(gripper)
        self.arm.move(q, seconds * self.cfg["speed"])

    def _gripper(self, name):
        """Never below zero: the driver silently ignores a gripper command outside its range."""
        return max(0.0, self.poses.get(name)[self.grip])

    def _grip_at(self, hole, higher):
        """The taught grip, or a little way up the line to the pose above it."""
        low, high = self.poses.get(f"hole{hole}_in"), self.poses.get(f"hole{hole}_above")
        return {j: v + (high[j] - v) * higher for j, v in low.items() if j in high}

    def _beside(self, q):
        """A few millimetres toward the fixed finger's side. The same pose if the arm can't reach that."""
        if self.cfg.get("units", "radians") != "radians":
            return q
        return shift(q, away(q) * self.cfg.get("back_off_mm", 5)) or q

    def pull(self, hole, grip=0):
        g = self.cfg["grips"][grip]
        closed, low = self._gripper("grip_closed"), self._grip_at(hole, g["higher"])
        wide = self._gripper("grip_open") + self.cfg.get("open_extra", 0.12)
        self.stage = "over"
        self._go("carry_board", "grip_open", 1.3)
        # The fixed finger touches the plug when the grip is taught, so it has no room on the way down.
        # Come down a little to its side, slide in at the bottom, then close.
        for self.stage, q, t in (("over", self._beside(self.poses.get(f"hole{hole}_above")), 0.9),
                                 ("down", self._beside(low), 0.8), ("slide in", low, 0.4)):
            self.arm.move({**q, self.grip: wide}, t * self.cfg["speed"])
        self.arm.sleep(self.cfg["settle_seconds"])           # let the real arm catch up before closing
        self.stage = "grip"
        self.arm.move({self.grip: closed}, self.cfg["grip_seconds"])
        self.arm.sleep(self.cfg["settle_seconds"])
        if g["twist"]:
            j, self.stage = self.cfg["twist_joint"], "twist"
            for turn in (g["twist"], -g["twist"], 0.0):
                self.arm.move({j: low[j] + turn}, 0.35 * self.cfg["speed"])
        for self.stage, name, t in (("lift", f"hole{hole}_above", 0.8), ("carry", "carry_board", 0.8),
                                    ("carry", "box", 1.3)):
            self.arm.move({**self.poses.get(name), self.grip: closed}, t * self.cfg["speed"])
        low = not self.poses.missing(["box_drop"])           # set with check.py box: down into the box, so nothing bounces out
        if low:
            self.stage = "lower"
            self.arm.move({**self.poses.get("box_drop"), self.grip: closed}, 0.9 * self.cfg["speed"])
            self.arm.sleep(self.cfg["settle_seconds"])
        self.stage = "drop"
        self.arm.move({self.grip: self._gripper("grip_wide")}, self.cfg["grip_seconds"])
        self.arm.sleep(self.cfg["settle_seconds"])
        if low:
            self._go("box", "grip_wide", 0.7)

    def rest(self):
        """Over the box, out of the camera's way."""
        self._go("box", "grip_open", 1.3)

    # one full cycle -----------------------------------------------------------
    def look(self):
        """Full holes as numbers, plus the raw answer for every hole."""
        state = self.eyes.settled()
        return {i + 1 for i, s in enumerate(state) if s == FULL}, state

    def _notice(self, full):
        """What did the person do since the last look?"""
        if self.before is None:
            return
        new = sorted(full - self.before)
        self.you += len(new)
        for h in new:
            self.memory.plugged(h - 1)
        if len(new) > 1:
            self.voice.say("many", count=len(new))
        elif new:
            fav = self.memory.favourite()
            self.voice.say("favourite" if fav == new[0] - 1 else "plugged", hole=new[0])
        if new:
            self.cloud.event("Plug added", f"Someone filled {', '.join(map(str, new))}", holes=new)

    def step(self):
        """One look, and one pull if there is something to pull. Returns the try, or None."""
        full, state = self.look()
        self._notice(full)
        self.before = full
        self.blocked = {h for h in self.blocked if state[h - 1] != EMPTY}      # a person sorted it out
        for h in list(self.misses):
            if state[h - 1] == EMPTY:
                del self.misses[h]
        pick = self.brain.choose(full, set(self.holes) - self.blocked)
        if pick is None:
            self.show(phase="waiting", full=full, state=state, pick=None)
            return None
        h = pick["hole"]
        self.show(phase="pulling", full=full, state=state, pick=pick)
        t0 = self.clock()
        self.pull(h, pick["grip"])
        self.show(phase="checking", full=full, state=state, pick=pick)
        after, state2 = self.look()
        if state2[h - 1] == UNSURE:
            after, state2 = self.look()                                       # one more look before judging
        ok = {EMPTY: True, FULL: False}.get(state2[h - 1])
        bumped = sorted(x for x in full - {h} if state2[x - 1] == EMPTY)
        row = {"_id": uuid.uuid4().hex, "t": time.time(), "round": self.round, "hole": h,
               "crowded": pick["crowded"], "grip": pick["grip"], "chance": round(pick["chance"], 3),
               "ok": ok, "bumped": bumped, "full_before": sorted(full), "full_after": sorted(after),
               "seconds": round(self.clock() - t0, 1), "setup": self.brain.setups.get(h)}
        self.store.add(row)
        self.brain.learn(row)
        self.before = after
        self.tries += 1
        self._react(h, ok, bumped, row)
        self.show(phase="learned", full=after, state=state2, pick=pick, row=row)
        return row

    def _react(self, h, ok, bumped, row):
        if ok:
            self.out += 1
            self.misses.pop(h, None)
            self.memory.saved()
            left = len([x for x in self.before if x in self.holes and x not in self.blocked])
            self.voice.say("clear" if not left else "out", hole=h, left=left, out=self.out)
            self.cloud.event("Plug removed", f"Hole {h}", hole=h, grip=row["grip"], seconds=row["seconds"])
        elif ok is False:
            self.misses[h] = self.misses.get(h, 0) + 1
            if self.misses[h] >= self.cfg["give_up_after"]:
                self.blocked.add(h)
                self.memory.needed_help()
                self.voice.say("help", hole=h)
                self.cloud.event("Needs help", f"Hole {h} missed {self.misses[h]} times", "warning", hole=h)
            else:
                self.voice.say("miss", hole=h)
        if bumped:
            self.voice.say("bumped", hole=bumped[0])

    def finish(self):
        self.memory.round_done()
        self.voice.say("end", out=self.out, tries=self.tries)
        self.cloud.ask_coach(tries=self.tries, out=self.out, you=self.you)
