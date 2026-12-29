"""Did the board move? Go down to a hole slowly, stop on the way, and correct it by eye.

    python check.py 1
    python check.py 7          a hole that was never taught: it works out a first guess from the camera clicks
    python check.py box        how low to go before letting a plug fall into the box
Put a plug in that hole first. At each stop: press Enter to go on, or type a correction such as
left 2    or    up 3 lower 1    and it moves there straight away. cw 30 or ccw 30 turns the wrist,
clockwise or counterclockwise seen from above. q goes back up. The gripper stays open,
unless you type    grip    at the last stop: then it really tries to pull the plug, and you can correct and try again.
Left, right, up and down are as seen from above, with hole 1 at the top left.
"""
import json
import sys

import numpy as np

from stubborn.arm import Poses, open_arm
from stubborn.game import Game, taught_holes
from stubborn.shape import board_axes, guess_hole, shift, turned


def main(hole, arm=None, ask=input):
    cfg = {**json.load(open("config.json")), "units": "radians"}
    poses = Poses()
    new, limit = hole not in taught_holes(poses, cfg["holes"]), 25
    if new:
        guess = guess_hole(poses.data, json.load(open("holes.json")), hole, close_pairs=cfg["pairs"]) \
            if 1 <= hole <= cfg["holes"] else None
        if guess is None:
            raise SystemExit(f"I can't work out hole {hole}. Teach holes 1, 3, 4 and 6 first, and do the clicks in look.py.")
        joints, command, doubt = guess
        poses.data[f"hole{hole}_in"] = {"units": "radians", "joints": joints, "command": command}
        limit = 60
        print(f"Hole {hole} is new. My guess can be off by about 1 cm, and starts too high on purpose. "
              f"(Taught holes fit within {doubt:.0f} mm.)")
    up, left = board_axes(poses.data)
    ways = {"up": up, "down": -up, "left": left, "right": -left,
            "higher": np.array([0, 0, 1.0]), "lower": np.array([0, 0, -1.0])}
    ask(f"Plug in hole {hole}, hands clear, power switch close. Press Enter. ")
    arm = arm or open_arm("live", cfg)
    g = Game(arm, poses, None, None, None, None, None, None, cfg)
    grip, slow = cfg["gripper_joint"], max(1.5, cfg["speed"])
    wide = g._gripper("grip_open") + cfg.get("open_extra", 0.12)
    low, moved, done, spin = poses.get(f"hole{hole}_in"), np.zeros(3), [], 0.0

    def fixed(joints):
        """A taught pose with today's corrections in it."""
        q = turned(joints, spin)
        return q and shift(q, moved)

    def to(height, beside, seconds):
        q = turned(low, spin)
        q = q and shift(q, moved + [0, 0, height])
        if q is None:
            return False
        arm.move({**(g._beside(q) if beside else q), grip: wide}, seconds * slow)
        return True

    def pulled():
        """Close, lift, and ask. True when the plug came along and is now in the box."""
        closed = g._gripper("grip_closed")
        arm.move({grip: closed}, cfg["grip_seconds"])
        arm.sleep(cfg["settle_seconds"])
        arm.move({**shift(turned(low, spin), moved + [0, 0, 35]), grip: closed}, 0.8 * slow)
        if ask("Is the plug in the fingers? y or n  ").strip().lower().startswith("y"):
            for name in ["carry_board", "box"] + ["box_drop"] * (not poses.missing(["box_drop"])):
                arm.move({**poses.get(name), grip: closed}, 1.2 * slow)
            arm.move({grip: g._gripper("grip_wide")}, cfg["grip_seconds"])
            arm.sleep(cfg["settle_seconds"])
            g._go("box", "grip_wide", 0.8)
            return True
        arm.move({grip: wide}, cfg["grip_seconds"])
        to(35, True, 0.6)
        ask("Put the plug back in straight, hands clear, then press Enter. ")
        to(0, True, 1.2)
        to(0, False, 0.6)
        return False

    stops = [(35, True, "35 mm above. Is it over the plug, a little to one side?"),
             (15, True, "15 mm above. Same question."),
             (0, True, "At the bottom, beside the plug. Is the height right?"),
             (0, False, "Around the plug. Correct it, type grip to try a pull, or Enter to finish.")]
    out = False
    try:
        g._go("carry_board", "grip_open", 1.5)
        for height, beside, text in stops:
            if not to(height, beside, 1.2):
                print("The arm can't reach that. Going back up.")
                break
            done.append((height, beside))
            while (words := ask(f"{text}  ").lower().split()) and words != ["q"]:
                if words == ["grip"] and not beside:
                    out = pulled()
                    if out:
                        break
                    continue
                before, was = moved, spin
                try:
                    if len(words) == 2 and words[0] in ("cw", "ccw"):
                        n = float(words[1])
                        if not 0 < n <= 90:
                            raise ValueError
                        spin += n if words[0] == "cw" else -n
                    else:
                        steps = [(ways[w], float(n)) for w, n in zip(words[::2], words[1::2], strict=True)]
                        if not all(0 < n <= 15 for _, n in steps):
                            raise ValueError
                        moved = moved + sum(n * way for way, n in steps)
                except (KeyError, ValueError):
                    print("Type a direction and millimetres, such as: left 2     or a turn in degrees, such as: cw 30")
                    continue
                if np.linalg.norm(moved) > limit or not to(height, beside, 0.6 if spin == was else 1.2):
                    moved, spin = before, was
                    print("The arm can't do that. That one was ignored.")
            if words == ["q"]:
                break
    finally:
        if not out:
            for height, beside in ([(0, True)] if done and done[-1] == (0, False) else []) + [(35, True)]:
                to(height, beside, 1.0)
        g._go("carry_board", "grip_open", 1.2)
        g._go("home", "grip_open", 2.0)
        arm.close()
    if new:
        d = poses.data[f"hole{hole}_in"]
        there = {p: fixed(d[p]) for p in ("joints", "command")}
        lift = {p: q and shift(q, (0, 0, 40)) for p, q in there.items()}
        if None in [*there.values(), *lift.values()]:
            raise SystemExit("The arm can't lift straight up from there. Nothing was saved.")
        if not ask(f"Save hole {hole}? yes or no  ").strip().lower().startswith("y"):
            return print("Not saved.")
        poses.data[f"hole{hole}_in"] = {"units": "radians", **there}
        poses.data[f"hole{hole}_above"] = {"units": "radians", **lift}
        poses.write()
        return print(f"Saved hole {hole}.")
    if not moved.any() and not spin:
        return print("Nothing was corrected, so nothing was saved.")
    size = f"{abs(moved @ left):.1f} mm {'left' if moved @ left > 0 else 'right'}, " \
           f"{abs(moved @ up):.1f} mm {'up' if moved @ up > 0 else 'down'}, " \
           f"{abs(moved[2]):.1f} mm {'higher' if moved[2] > 0 else 'lower'}"
    print(f"You moved it {size}" + (f", turned {abs(spin):g} degrees {'cw' if spin > 0 else 'ccw'}" if spin else ""))
    answer = ask("Save this for: one or no?  " if spin else "Save this for: all, one, or no?  ").strip().lower()
    if spin and answer == "all":
        return print("A turn is only for one hole. Not saved.")
    if answer not in ("all", "one"):
        return print("Not saved.")
    changed = {}
    for h in taught_holes(poses, cfg["holes"]) if answer == "all" else [hole]:
        for name in (f"hole{h}_in", f"hole{h}_above"):
            d = poses.data[name]
            changed[name] = {p: fixed(d[p]) for p in ("joints", "command") if p in d}
            if None in changed[name].values():
                raise SystemExit(f"The arm can't reach hole {h} there. Nothing was saved.")
    for name, new in changed.items():
        poses.data[name].update(new)
    poses.write()
    print("Saved for", "every taught hole." if answer == "all" else f"hole {hole}.")


def drop(arm=None, ask=input):
    """Straight down from the pose over the box. Saved as its own pose, so the one above stays as it was."""
    cfg = {**json.load(open("config.json")), "units": "radians"}
    poses = Poses()
    up, left = board_axes(poses.data)
    ways = {"up": up, "down": -up, "left": left, "right": -left,
            "higher": np.array([0, 0, 1.0]), "lower": np.array([0, 0, -1.0])}
    ask("Box in its place, hands clear, power switch close. Press Enter. ")
    arm = arm or open_arm("live", cfg)
    g = Game(arm, poses, None, None, None, None, None, None, cfg)
    slow, moved, base, keep = max(1.5, cfg["speed"]), np.zeros(3), poses.get("box"), None
    try:
        g._go("carry_board", "grip_wide", 1.5)
        g._go("box", "grip_wide", 1.5)
        while words := ask("Over the box. Type for example: lower 20. Enter saves, q leaves it as it was.  ").lower().split():
            if words == ["q"]:
                keep = None
                break
            try:
                step = sum(float(n) * ways[w] for w, n in zip(words[::2], words[1::2], strict=True))
                if not 0 < np.linalg.norm(step) <= 45:
                    raise ValueError
            except (KeyError, ValueError):
                print("Type a direction and up to 40 millimetres, such as: lower 20")
                continue
            q = shift(base, moved + step) if np.linalg.norm(moved + step) <= 150 else None
            if q is None:
                print("The arm can't reach that. That one was ignored.")
                continue
            moved, keep = moved + step, q
            arm.move({**q, g.grip: g._gripper("grip_wide")}, 0.8 * slow)
    finally:
        g._go("box", "grip_wide", 1.0)                     # straight up first, clear of the rim
        g._go("carry_board", "grip_open", 1.5)
        g._go("home", "grip_open", 2.0)
        arm.close()
    if keep is None:
        return print("Nothing saved.")
    poses.save("box_drop", keep, "radians")
    print(f"Saved. It now goes {-moved[2]:.0f} mm lower before it lets go.")


if __name__ == "__main__":
    if sys.argv[1:] == ["box"]:
        raise SystemExit(drop())
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        raise SystemExit(__doc__)
    main(int(sys.argv[1]))
