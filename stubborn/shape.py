"""Where is the gripper, and how do the joints change to move it a few millimetres?

The numbers come from the official SO-101 model. A real arm is a few millimetres off in absolute
terms, but small moves from a taught position are accurate, and that is all this is used for.
"""
import math

import numpy as np

#          x        y        z         roll     pitch   yaw       of each joint, seen from the one before
CHAIN = [(0.0388353, 0, 0.0624, math.pi, 0, -math.pi),
         (-0.0303992, -0.0182778, -0.0542, -math.pi / 2, -math.pi / 2, 0),
         (-0.11257, -0.028, 0, 0, 0, math.pi / 2),
         (-0.1349, 0.0052, 0, 0, 0, -math.pi / 2),
         (0, -0.0611, 0.0181, math.pi / 2, 0.0486795, math.pi)]
TIP = np.array([-0.0079, -0.000218, -0.0981274])
ARM = ["_1", "_2", "_3", "_4", "_5"]
WRIST_MAX = 1.73                                    # the driver ignores a joint command past its range


def _turn(roll, pitch, yaw):
    cr, sr, cp, sp, cy, sy = (f(a) for a in (roll, pitch, yaw) for f in (math.cos, math.sin))
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


FIXED = [(np.array(c[:3]), _turn(*c[3:])) for c in CHAIN]


def gripper(q):
    """Tip position in metres and the gripper's rotation, for five joint angles."""
    p, r = np.zeros(3), np.eye(3)
    for (xyz, rot), a in zip(FIXED, q):
        p = p + r @ xyz
        r = r @ rot @ np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    return p + r @ TIP, r


def chain(q):
    """Every joint and then the tip, in metres from the base. For drawing the arm."""
    p, r, out = np.zeros(3), np.eye(3), [np.zeros(3)]
    for (xyz, rot), a in zip(FIXED, q):
        p = p + r @ xyz
        r = r @ rot @ np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        out.append(p)
    return out + [p + r @ TIP]


def away(joints):
    """Level direction from the moving finger toward the fixed one."""
    x = -gripper([joints[j] for j in ARM])[1][:, 0]
    x = np.array([x[0], x[1], 0.0])
    return x / (np.linalg.norm(x) + 1e-9)


def _solve(joints, mm, upright):
    q = np.array([joints[j] for j in ARM], float)
    p0, r0 = gripper(q)
    goal, down, top = p0 + np.asarray(mm, float) / 1000, -r0[:, 2], max(WRIST_MAX, joints["_4"])
    for _ in range(150):
        p, r = gripper(q)
        miss = np.r_[goal - p, upright * np.cross(-r[:, 2], down)]
        if np.linalg.norm(miss[:3]) < 2e-4:
            break
        jac = np.zeros((6, 4))                      # four joints, the gripper's own turn stays as taught
        for k in range(4):
            q2 = q.copy()
            q2[k] += 1e-5
            p2, r2 = gripper(q2)
            jac[:, k] = np.r_[p2 - p, upright * np.cross(-r[:, 2], -r2[:, 2])] / 1e-5
        step = jac.T @ np.linalg.solve(jac @ jac.T + 1e-7 * np.eye(6), miss)
        if q[3] + step[3] > top:                    # the wrist stops at its limit and the others make up for it
            j, step[3] = jac[:, :3], top - q[3]
            step[:3] = j.T @ np.linalg.solve(j @ j.T + 1e-7 * np.eye(6), miss - jac[:, 3] * step[3])
        q[:4] += np.clip(step, -0.05, 0.05)
    p, r = gripper(q)
    tilt = math.degrees(math.acos(min(1.0, max(-1.0, float(-r[:, 2] @ down)))))
    return q, 1000 * float(np.linalg.norm(goal - p)), tilt


def shift(joints, mm):
    """The same pose moved by (x, y, z) millimetres, as upright as it can stay. None if out of reach."""
    best = None
    for upright in (0.1, 0.03, 0.01, 0.003):
        q, off, tilt = _solve(joints, mm, upright)
        if off < 1.0 and tilt < 25 and (best is None or tilt < best[1]):
            best = q, tilt
    return best and {**joints, **{j: float(v) for j, v in zip(ARM, best[0])}}


def board_axes(data):
    """Up and left on the board, worked out from the taught corner holes 1, 3, 4 and 6."""
    at = {h: gripper([data[f"hole{h}_in"]["joints"][j] for j in ARM])[0] for h in (1, 3, 4, 6)}
    up = (at[1] - at[3]) / np.linalg.norm(at[1] - at[3]) + (at[4] - at[6]) / np.linalg.norm(at[4] - at[6])
    up[2] = 0
    up /= np.linalg.norm(up)
    return up, np.array([-up[1], up[0], 0.0])


def grip_advice(data, hole, joints, close_pairs, gripper_joint="_6"):
    """What is wrong with a grip that was just taught, in plain words. An empty list means it is good."""
    out = []
    if joints.get(gripper_joint, 1) < 0.04:
        out.append("The gripper is almost shut. Is the plug really between the fingers?")
    if any(f"hole{h}_in" not in data for h in (1, 3, 4, 6)):
        return out                                       # the board's direction is not known yet
    p, r = gripper([joints[j] for j in ARM])
    up, left = board_axes(data)
    turn = math.degrees(math.atan2(r[:, 0] @ left, r[:, 0] @ up))        # loose finger, 0 is up the board
    turn = (turn + 90) % 180 - 90                                        # up or down are both fine
    if abs(turn) > 30:
        out.append(f"The fingers are not in line with the bar. Turn the wrist about {abs(turn):.0f} degrees "
                   f"{'clockwise' if turn > 0 else 'counterclockwise'}, seen from above.")
    raised = {h for pair in close_pairs for h in pair}
    others = [gripper([d["joints"][j] for j in ARM])[0][2] for n, d in data.items()
              if n.endswith("_in") and int(n[4:-3]) != hole and int(n[4:-3]) not in raised]
    if hole not in raised and others and (high := (p[2] - min(others)) * 1000) > 10:
        out.append(f"The gripper is about {high:.0f} mm higher than at your lowest hole. Go lower on the plug.")
    return out


def guess_hole(data, clicks, hole, higher=15, close_pairs=()):
    """Where a hole that was never taught should be, from the camera clicks and the taught holes around it.

    Good to about a centimetre. The fingers are turned in line with the bar, and it starts a little too high,
    so check.py can bring it down by eye. Returns (joints, command, millimetres of doubt), or None.
    """
    import cv2
    raised = {h for pair in close_pairs for h in pair}
    known = [h for h in range(1, len(clicks) + 1) if f"hole{h}_in" in data and h not in raised and h != hole]
    if len(known) < 4 or any(h not in known for h in (1, 3, 4, 6)):
        return None
    tips = np.array([gripper([data[f"hole{h}_in"]["joints"][j] for j in ARM])[0] * 1000 for h in known])
    spots = np.array([clicks[h - 1][:2] for h in known], np.float64)
    to_mm, _ = cv2.findHomography(spots, tips[:, :2])
    look = lambda p: cv2.perspectiveTransform(np.array([p], np.float64).reshape(-1, 1, 2), to_mm)[:, 0]
    doubt = float(np.abs(look(spots) - tips[:, :2]).max())
    xy = look(clicks[hole - 1][:2])[0]
    slope = np.linalg.lstsq(np.c_[tips[:, :2], np.ones(len(known))], tips[:, 2], rcond=None)[0]   # the board, as the arm feels it
    goal = np.array([*xy, slope @ [*xy, 1] + higher])
    near = data[f"hole{known[int(np.argmin(np.linalg.norm(tips[:, :2] - xy, axis=1)))]}_in"]
    q, (up, left) = dict(near["joints"]), board_axes(data)
    for _ in range(4):                                   # turn the fingers, then move, until both are right
        _, r = gripper([q[j] for j in ARM])
        turn = math.atan2(r[:, 0] @ left, r[:, 0] @ up)
        turn = (turn + math.pi / 2) % math.pi - math.pi / 2
        best = None
        for sign in (1, -1):
            t = {**q, "_5": q["_5"] + sign * turn}
            _, r2 = gripper([t[j] for j in ARM])
            left_over = abs((math.atan2(r2[:, 0] @ left, r2[:, 0] @ up) + math.pi / 2) % math.pi - math.pi / 2)
            if best is None or left_over < best[0]:
                best = left_over, t
        q = best[1]
        while abs(q["_5"]) > math.pi / 2:                # half a turn puts the fingers on the same line
            q["_5"] -= math.copysign(math.pi, q["_5"])   # and stays away from the wrist's end stop
        p = gripper([q[j] for j in ARM])[0] * 1000
        q = shift(q, goal - p)
        if q is None:
            return None
    sag = {j: near["command"][j] - near["joints"][j] for j in ARM} if "command" in near else dict.fromkeys(ARM, 0.0)
    return q, {**q, **{j: q[j] + sag[j] for j in ARM}}, doubt


def turned(joints, degrees):
    """The wrist turned clockwise, seen from above, with the fingertips staying where they are. None if it can't."""
    if not degrees:
        return joints
    p, r = gripper([joints[j] for j in ARM])
    ways = []
    for sign in (1, -1):
        q = {**joints, "_5": joints["_5"] + sign * math.radians(degrees)}
        p2, r2 = gripper([q[j] for j in ARM])
        did = math.degrees(math.atan2(r[0, 0] * r2[1, 0] - r[1, 0] * r2[0, 0], r[0, 0] * r2[0, 0] + r[1, 0] * r2[1, 0]))
        ways.append((abs((did + degrees + 180) % 360 - 180), q, p2))      # clockwise from above is a negative angle
    _, q, p2 = min(ways, key=lambda w: w[0])
    return shift(q, (p - p2) * 1000) if abs(q["_5"]) < 2.6 else None
