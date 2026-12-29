"""Move a taught hole a few millimetres, without teaching it again.

    python nudge.py 3 left 4           hole 3, 4 mm to the left
    python nudge.py 3 left 4 down 2    both at once
Left, right, up and down are as you see the board from above, with hole 1 at the top left.
Also: higher and lower, for the height of the grip.
"""
import sys

from stubborn.arm import Poses
from stubborn.shape import board_axes, shift

if __name__ == "__main__":
    try:
        hole, words = int(sys.argv[1]), sys.argv[2:]
        steps = [(words[i], float(words[i + 1])) for i in range(0, len(words), 2)]
        assert steps and all(w in ("left", "right", "up", "down", "higher", "lower") and 0 < n <= 15 for w, n in steps)
    except (IndexError, ValueError, AssertionError):
        raise SystemExit(__doc__)
    poses = Poses()
    up, left = board_axes(poses.data)
    ways = {"up": up, "down": -up, "left": left, "right": -left, "higher": [0, 0, 1], "lower": [0, 0, -1]}
    mm = sum(n * __import__("numpy").array(ways[w], float) for w, n in steps)
    for name in (f"hole{hole}_in", f"hole{hole}_above"):
        d = poses.data[name]
        new = {part: shift(d[part], mm) for part in ("joints", "command") if part in d}
        if None in new.values():
            raise SystemExit("The arm can't reach that. Nothing changed.")
        d.update(new)
    poses.write()
    print(f"Hole {hole} moved: " + ", ".join(f"{w} {n:g} mm" for w, n in steps))
