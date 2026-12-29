"""Teach the robot. Move the arm, press Enter, and it saves where it is.

    python teach.py 1 3 4 6        teach these holes (and the basics, the first time)
    python teach.py                teach everything that is still missing
    python teach.py hole7_in       teach one pose again
    python teach.py --list         what is taught and what is not
"""
import argparse
import json

from stubborn.arm import Poses, open_arm
from stubborn.game import BASICS, hole_poses, taught_holes
from stubborn.shape import grip_advice, shift

LIFT = 40          # millimetres straight up, enough for a plug to clear its hole
HELP = {
    "home": "A safe resting place. Arm low, away from the board.",
    "box": "Gripper over the box, at least 10 cm above the TABLE, and the whole arm out of the camera's view of the holes.",
    "carry_board": "Gripper high above the middle of the board, so a plug hanging in it clears the standing plugs by 3 cm.",
    "grip_open": "Only the gripper counts. Open just enough to fit around one plug, not wider.",
    "grip_wide": "Only the gripper counts. Open wide, so a plug falls out.",
    "grip_closed": "Only the gripper counts. Close it on a plug, firm but not squashed.",
}


def hint(name):
    if name in HELP:
        return HELP[name]
    n, part = name[4:].split("_")
    if part == "in":
        return f"Plug IN hole {n}. Grip it around the middle, straight from above, and hold still."
    return f"Keep holding the plug. Lift STRAIGHT up until it is fully out of hole {n}, plus 2 cm."


def wanted(words, poses, holes):
    if not words:
        words = [str(h) for h in range(1, holes + 1)]
    names = []
    for w in words:
        if w.isdigit() and 1 <= int(w) <= holes:
            names += hole_poses(int(w))
        elif w in BASICS or any(w in hole_poses(h) for h in range(1, holes + 1)):
            names.append(w)
        else:
            raise SystemExit(f"I don't know {w}. Use a hole number from 1 to {holes}, or a pose name.")
    single = [n for n in names if n in words]            # asked for by name: teach it again
    return poses.missing(BASICS) * (not single) + single + [n for n in names if n not in single and n not in poses.data]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("what", nargs="*")
    p.add_argument("--arm", default="live", choices=["live", "direct", "sim"])
    p.add_argument("--list", action="store_true")
    a = p.parse_args()
    cfg = json.load(open("config.json"))
    poses = Poses()
    if a.list:
        print("Holes ready:", taught_holes(poses, cfg["holes"]) or "none")
        print("Basics missing:", poses.missing(BASICS) or "none")
        for n, d in poses.data.items():
            print(f"  {n:12s}", [round(v, 3) for v in d["joints"].values()])
        raise SystemExit
    names = wanted(a.what, poses, cfg["holes"])
    units = "percent" if a.arm == "direct" else "radians"
    arm = open_arm(a.arm, cfg)
    if a.arm == "direct":
        arm.f.disable_torque()                 # the arm goes limp so you can move it: hold it first
    print(f"Up to {len(names)} poses to teach. Ctrl+C stops, and saved poses are kept.")
    i = 0
    while i < len(names):                      # the list gets shorter when a lift is worked out
        n, i = names[i], i + 1
        import sys, termios; termios.tcflush(sys.stdin, termios.TCIFLUSH)   # ignore keys pressed too early
        input(f"\n[{i}/{len(names)}] {n}\n  {hint(n)}\n  Press Enter to save ")
        q = arm.read()
        if n == "grip_closed":                 # aim a little past the plug, or there is no squeeze
            j = cfg["gripper_joint"]           # but never below zero, the driver ignores that
            q[j] = max(0.0, q[j] - cfg["squeeze"] * (57 if units == "percent" else 1))
        if n.endswith("_in") and units == "radians":
            wrong = grip_advice(poses.data, int(n[4:-3]), q, cfg["pairs"], cfg["gripper_joint"])
            if wrong:
                print("  NOT SAVED YET\n  " + "\n  ".join(wrong))
                if input("  Fix it and press Enter, or type k and Enter to keep it as it was: ").strip().lower() != "k":
                    q = arm.read()
                    wrong = grip_advice(poses.data, int(n[4:-3]), q, cfg["pairs"], cfg["gripper_joint"])
                    if wrong:
                        i -= 1                 # ask for the same hole again
                        print("  Still not right:\n  " + "\n  ".join(wrong))
                        continue
        poses.save(n, q, units)
        print("  saved")
        up = shift(q, (0, 0, LIFT)) if n.endswith("_in") and units == "radians" else None
        if up:                                 # a perfectly straight lift, better than lifting by hand
            poses.save(n[:-3] + "_above", up, units)
            print("  worked out the lift too")
            if n[:-3] + "_above" in names[i:]:
                names.remove(n[:-3] + "_above")
    print("\nHoles ready:", taught_holes(poses, cfg["holes"]))
    if a.arm == "direct":
        arm.f.disconnect(skip_sit_down=True)   # stay limp, don't jump to the resting pose
