"""Small motors sag, so the arm ends up a little lower than you taught it. This fixes that.

Take all the plugs out first. The arm visits every hole it was taught, compares where it is with
where you taught it, and saves a corrected command.    python tune.py --arm live
"""
import argparse
import json

from stubborn.arm import Poses, correct_sag, open_arm
from stubborn.game import hole_poses, taught_holes

p = argparse.ArgumentParser()
p.add_argument("holes", nargs="*", type=int, help="only these holes")
p.add_argument("--arm", default="live", choices=["live", "direct", "sim"])
a = p.parse_args()
cfg = json.load(open("config.json"))
poses, arm, grip = Poses(), open_arm(a.arm, cfg), cfg["gripper_joint"]
input("Plugs out, hands clear, power switch close. Press Enter. ")
unit = 1.0 if a.arm == "direct" else 57.3
limit = 6.0 if a.arm == "direct" else 0.12
try:
    arm.move({**poses.get("carry_board"), grip: poses.get("grip_open")[grip]}, 2.5)
    for h in [x for x in taught_holes(poses, cfg["holes"]) if not a.holes or x in a.holes]:
        for name in reversed(hole_poses(h)):                     # above first, then down
            want = {k: v for k, v in poses.data[name]["joints"].items() if k != grip}
            arm.move(want, 1.5)
            cmd, before, after = correct_sag(arm, want, want, limit=limit)
            poses.set_command(name, {**poses.data[name]["joints"], **cmd})
            print(f"{name:12s} off by {before * unit:4.1f} before, {after * unit:4.1f} after")
        arm.move({k: v for k, v in poses.get(f"hole{h}_above").items() if k != grip}, 1.0)
        arm.move({k: v for k, v in poses.get("carry_board").items() if k != grip}, 1.0)
finally:
    arm.move({k: v for k, v in poses.get("home").items() if k != grip}, 2.5)
    arm.close()
