"""Three ways to drive the same arm: simulated, through Cyberwave, or straight over USB."""
import json
import math
import os
import time

RATE_HZ = 20


def smooth(t):
    """Ease in and out, so the arm doesn't jerk at the start and end of a move."""
    return t * t * (3 - 2 * t)


class Arm:
    """Subclasses supply read() and send(). Poses are dicts of joint name to value."""

    rate = RATE_HZ

    def read(self):
        raise NotImplementedError

    def send(self, joints):
        raise NotImplementedError

    def sleep(self, seconds):
        time.sleep(seconds)

    def move(self, target, seconds):
        start = getattr(self, "last", None) or self.read()
        steps = max(1, int(seconds * self.rate))
        for i in range(1, steps + 1):
            k = smooth(i / steps)
            q = {j: start.get(j, v) + (v - start.get(j, v)) * k for j, v in target.items()}
            self.send(q)
            self.now = {**start, **q}                    # what was last asked of the arm, for the film page
            self.sleep(1 / self.rate)
        self.last = {**start, **target}

    def close(self):
        pass


class SimArm(Arm):
    """No hardware. Used by the tests and for rehearsing the game."""

    def __init__(self):
        self.q = {f"_{i}": 0.0 for i in range(1, 7)}
        self.sent = 0

    def read(self):
        return dict(self.q)

    def send(self, joints):
        self.q.update(joints)
        self.sent += 1

    def sleep(self, seconds):
        pass


class CyberwaveArm(Arm):
    """Commands go to the digital twin. The Cyberwave driver moves the real arm to match."""

    def __init__(self, twin_id, mode="live"):
        from cyberwave import Cyberwave
        self.cw = Cyberwave()                     # reads CYBERWAVE_API_KEY
        self.cw.affect(mode)                      # "playground" moves only the twin on screen
        self.twin = self.cw.twin(twin_id=twin_id)

    def read(self):
        view = self.twin.get_joints(timeout=5)
        q = {k: float(v) for k, v in dict(view).items()}
        # The SDK returns zeros when no data arrives, and a zero pose would be saved silently.
        if not q or all(abs(v) < 1e-6 for v in q.values()):
            raise RuntimeError("No joint data. Is the arm online, and is the environment in Live?")
        return q

    def send(self, joints):
        self.twin.set_joints(joints)              # radians


class DirectArm(Arm):
    """Plan B: talks to the follower over USB with Cyberwave's open source SO-101 library.

    Stop the Cyberwave driver first, because only one program can use the port.
    Values are percentages of the calibrated range, so teach the poses again in this mode.
    """

    def __init__(self, port, arm_id="follower1"):
        from so101.follower import SO101Follower
        self.f = SO101Follower(port=port, id=arm_id)
        if not self.f.is_calibrated:
            raise RuntimeError("Run so101-calibrate --type follower first")
        self.f.connect()

    def read(self):
        return {k.removesuffix(".pos"): v for k, v in self.f.get_observation().items()}

    def send(self, joints):
        self.f.send_action({f"{k}.pos": v for k, v in joints.items()})

    def close(self):
        self.f.disconnect()


def correct_sag(arm, wanted, start, skip=(), rounds=4, gain=0.8, limit=0.12, wait=0.6):
    """Nudge the command until the arm really arrives. Returns (command, error before, error after)."""
    cmd = dict(start)
    first = left = None
    for i in range(rounds + 1):
        arm.sleep(wait)
        real = arm.read()
        err = {j: wanted[j] - real[j] for j in wanted if j not in skip and j in real}
        left = max(abs(e) for e in err.values())
        first = left if first is None else first
        if i == rounds:
            break
        for j, e in err.items():
            low, high = wanted[j] - limit, wanted[j] + limit
            cmd[j] = min(high, max(low, cmd[j] + gain * e))
        arm.move(cmd, 0.4)
    return cmd, first, left


def open_arm(kind, cfg):
    if kind == "sim":
        return SimArm()
    if kind in ("live", "playground"):
        return CyberwaveArm(os.environ.get("STUBBORN_TWIN_ID") or cfg["twin_id"], kind)
    if kind == "direct":
        return DirectArm(cfg["follower_port"])
    raise ValueError(f"Unknown arm: {kind}")


class Poses:
    """Named poses, saved as JSON. Every pose remembers which arm mode taught it."""

    def __init__(self, path="poses.json"):
        self.path = path
        self.data = {}
        if os.path.exists(path):
            with open(path) as f:
                self.data = json.load(f)

    def save(self, name, joints, units):
        if not all(math.isfinite(v) for v in joints.values()):
            raise ValueError("Bad joint value")
        self.data[name] = {"units": units, "joints": joints}
        self.write()

    def write(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)

    def get(self, name):
        """What to send. tune.py adds "command", which makes up for sagging motors."""
        return self.data[name].get("command") or self.data[name]["joints"]

    def set_command(self, name, joints):
        self.data[name]["command"] = joints
        self.write()

    def missing(self, names):
        return [n for n in names if n not in self.data]

    def wrong_units(self, units):
        return [n for n, p in self.data.items() if p["units"] != units]
