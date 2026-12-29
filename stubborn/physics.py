"""The same table in physics: MuJoCo, the official SO-101 model, a camera, and ten plugs that really have to be pulled.

Nothing here knows how the robot thinks. It gives the game an arm and a camera, and the game, the brain and the
eyes run the same code as on the real robot. What is made up, on purpose: how hard each plug sticks, how slippery the
fingers are, and how far off each hole was taught.
"""
import math
import os
import time

import mujoco
import numpy as np

from .arm import Arm, correct_sag
from .shape import ARM, away, board_axes, gripper, shift, turned

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]

# The board, in metres. "Up" runs from hole 3 to hole 1 and "left" from hole 4 to hole 1, as in the real one.
CENTRE, ANGLE = np.array([0.2186, 0.1398]), math.radians(14.6)
BAR_TOP, BLOCK_TOP = 0.060, 0.070
HOLES = {1: (.038, .025), 2: (0, .025), 3: (-.038, .025), 4: (.038, -.025), 5: (0, -.025), 6: (-.038, -.025),
         7: (.0125, .0072), 8: (.0125, -.0072), 9: (-.0255, .0072), 10: (-.0255, -.0072)}
BLOCKS = {(7, 8): .0125, (9, 10): -.0255}
RADIUS, BELOW, ABOVE = 0.0046, 0.010, 0.027             # a plug: its radius, and how much is in the hole and out of it
BOX = np.array([0.215, -0.125])                          # where the pulled plugs go
# One taught pose of the real arm. Every pose in the simulation is worked out from it.
SEED = {"_1": -0.558, "_2": 0.286, "_3": -0.455, "_4": 1.721, "_5": 0.788, "_6": 0.3}


def on_table(up, left):
    c, s = math.cos(ANGLE), math.sin(ANGLE)
    return CENTRE + np.array([up * c - left * s, up * s + left * c])


def hole_at(h):
    """The middle of a hole at the height where the plug goes in."""
    return np.array([*on_table(*HOLES[h]), BLOCK_TOP if h > 6 else BAR_TOP])


def _box(body, up, left, z, size, rgba, solid=True, **kw):
    x, y = on_table(up, left)
    return body.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, pos=[x, y, z], size=size, rgba=rgba,
                         quat=[math.cos(ANGLE / 2), 0, 0, math.sin(ANGLE / 2)],
                         contype=int(solid), conaffinity=int(solid), **kw)


def build(finger_grip=0.8, picture=(960, 540)):
    """The whole scene as one MuJoCo model."""
    spec = mujoco.MjSpec.from_file(os.path.join(HERE, "so101", "so101.xml"))
    spec.option.timestep = 0.004
    spec.visual.global_.offwidth, spec.visual.global_.offheight = picture
    spec.visual.quality.shadowsize = 2048
    spec.visual.quality.offsamples = 0 if picture[0] < 1200 else 8
    spec.visual.headlight.ambient, spec.visual.headlight.diffuse = [.38, .38, .39], [.08, .08, .08]
    white, black = [.93, .93, .91, 1], [.05, .05, .055, 1]
    for m in spec.materials:
        m.rgba = black if m.name.startswith("sts") else white
    for g in spec.geoms:                                  # the fingers are printed plastic, the plugs are soft rubber
        if g.classname.name.startswith("collision_gripper"):
            g.friction = [finger_grip, .005, .0005]
    for j in spec.joints:                                 # the real wrist bends a little further than the model says
        if j.name == "wrist_flex":
            j.range = [-1.76, 1.76]
    for a in spec.actuators:
        if a.name == "wrist_flex":
            a.ctrlrange = [-1.85, 1.85]
    w = spec.worldbody
    w.add_light(pos=[.5, -.5, 1.4], dir=[-.25, .45, -1], diffuse=[.42, .41, .40], specular=[.15, .15, .15], castshadow=True)
    w.add_light(pos=[-.4, .7, 1.3], dir=[.4, -.4, -1], diffuse=[.14, .15, .17], castshadow=False)
    grey, dark, blue = [.27, .29, .34, 1], [.12, .13, .15, 1], [.03, .16, .62, 1]
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, pos=[.16, .04, -.01], size=[.42, .42, .01], rgba=[.86, .86, .84, 1])
    c = [*CENTRE, 0]
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[c[0], c[1], .010], size=[.062, .010, 0], rgba=dark)
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[c[0], c[1], .033], size=[.060, .013, 0], rgba=blue)
    for side in (1, -1):                                   # two bars with three holes each, and a post on each side
        rows = [.056, .0445, .0315, .0065, -.0065, -.0315, -.0445, -.056]
        for a, b in zip(rows[::2], rows[1::2]):            # solid between the holes
            _box(w, (a + b) / 2, side * .025, BAR_TOP - .006, [(a - b) / 2, .0118, .006], grey)
        for lane in (.0065, .0118):                        # and beside them
            _box(w, 0, side * .025 + (.0065 + .0118) / 2 * (1 if lane > .01 else -1), BAR_TOP - .006, [.056, .00265, .006], grey)
        _box(w, 0, side * .025, BAR_TOP - BELOW - .001, [.056, .0118, .001], dark)
        _box(w, 0, side * .046, BAR_TOP - .006, [.006, .010, .006], grey)
        _box(w, 0, side * .0545, BAR_TOP + .019, [.005, .0016, .025], grey)
    for up in BLOCKS.values():                             # two raised blocks between them, with two holes each
        z = (BAR_TOP + BLOCK_TOP) / 2
        for u in (up + .0105, up - .0105):
            _box(w, u, 0, z, [.0050, .0165, .005], grey)
        for left, size in ((.0144, .0021), (-.0144, .0021)):
            _box(w, up, left, z, [.0056, size, .005], grey)
        _box(w, up, 0, BAR_TOP - .001, [.0155, .0131, .001], dark)
    for h in HOLES:                                       # a ring of small walls, so a plug stands in a round hole
        p = hole_at(h)
        for k in range(8):
            t = k * math.pi / 4
            r = RADIUS + .0003 + .0012
            w.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, pos=[p[0] + r * math.cos(t), p[1] + r * math.sin(t), p[2] - BELOW / 2],
                       size=[.0012, .0022, BELOW / 2], quat=[math.cos(t / 2), 0, 0, math.sin(t / 2)], rgba=[.05, .05, .06, 1],
                       friction=[.1, .005, .0001])
    x, y, t = *BOX, .002                                  # the black box
    for dx, dy, sx, sy in ((.052, 0, t, .092), (-.052, 0, t, .092), (0, .09, .052, t), (0, -.09, .052, t)):
        w.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, pos=[x + dx, y + dy, .024], size=[sx, sy, .024], rgba=[.06, .06, .065, 1])
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, pos=[x, y, .002], size=[.052, .09, .002], rgba=[.05, .05, .055, 1],
               friction=[1.5, .05, .01], solref=[.02, 1.6])
    pink, green = [.80, .36, .47, 1], [.05, .30, .24, 1]
    for h in HOLES:
        b = w.add_body(name=f"plug{h}", pos=[0, 0, 0])
        b.add_joint(name=f"plug{h}", type=mujoco.mjtJoint.mjJNT_FREE, damping=[.0005, 0, 0])
        n = (ABOVE + BELOW) / 2
        soft = dict(friction=[.9, .01, .001], condim=6, solref=[.006, 1.2], solimp=[.85, .97, .002, .5, 2])
        b.add_geom(type=mujoco.mjtGeom.mjGEOM_CAPSULE, pos=[0, 0, -.001], size=[RADIUS, n - RADIUS - .001, 0], rgba=pink, mass=.0016, **soft)
        b.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[0, 0, n - .0055], size=[.0052, .004, 0], rgba=pink, mass=.0008, **soft)
        b.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[0, 0, n - .0008], size=[.0047, .0014, 0], rgba=green, mass=.0004,
                   contype=0, conaffinity=0)
    return spec.compile()


class Table:
    """The world. It moves on only when the arm moves or the camera takes a picture."""

    def __init__(self, seed=0, stick=(1.5, 4.0), finger_grip=0.8, servo=60.0, picture=(960, 540)):
        self.rng = np.random.default_rng(seed)
        self.m, self.stick = build(finger_grip, picture), stick
        m = self.m
        m.actuator_gainprm[:5, 0], m.actuator_biasprm[:5, 1] = servo, -servo    # small motors sag, like the real ones
        m.actuator_biasprm[:5, 2] = -3.0
        m.actuator_gainprm[5, 0], m.actuator_biasprm[5, 1] = 12.0, -12.0
        self.d = mujoco.MjData(m)
        self.qa = [m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, j)] for j in JOINTS]
        self.plug = {h: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, f"plug{h}") for h in HOLES}
        self.body = {h: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"plug{h}") for h in HOLES}
        self.force = {h: 0.0 for h in HOLES}
        self.listeners = []                               # called after every step, for recording
        for h in HOLES:
            self.take(h)
        mujoco.mj_forward(m, self.d)

    @property
    def time(self):
        return self.d.time

    def _place(self, h, pos):
        q, v = self.m.jnt_qposadr[self.plug[h]], self.m.jnt_dofadr[self.plug[h]]
        self.d.qpos[q:q + 7], self.d.qvel[v:v + 6] = [*pos, 1, 0, 0, 0], 0
        mujoco.mj_kinematics(self.m, self.d)

    def put(self, h):
        """A person puts a plug in this hole."""
        p = hole_at(h)
        self._place(h, [p[0], p[1], p[2] + (ABOVE - BELOW) / 2 + .0002])
        self.force[h] = self.rng.uniform(*self.stick)

    def take(self, h):
        """The plug is put away, out of sight."""
        self._place(h, [-.30 + .02 * h, .40, -.10])
        self.force[h] = 0.0

    def where(self, h):
        q = self.m.jnt_qposadr[self.plug[h]]
        return self.d.qpos[q:q + 3].copy()

    def inside(self, h):
        p, hole = self.where(h), hole_at(h)
        return abs(p[0] - hole[0]) < .006 and abs(p[1] - hole[1]) < .006 and p[2] - (ABOVE + BELOW) / 2 < hole[2] - .002

    def in_box(self, h):
        p = self.where(h)
        return abs(p[0] - BOX[0]) < .055 and abs(p[1] - BOX[1]) < .095 and 0 < p[2] < .06

    def step(self, seconds):
        m, d = self.m, self.d
        for _ in range(max(1, round(seconds / m.opt.timestep))):
            for h, j in self.plug.items():
                v = m.jnt_dofadr[j]
                hidden = d.qpos[m.jnt_qposadr[j] + 2] < -.05
                stuck = self.force[h] if not hidden and self.inside(h) else 0.0
                m.dof_frictionloss[v:v + 3] = 50.0 if hidden else stuck                  # squeezed in: dry friction
                m.dof_frictionloss[v + 3:v + 6] = 5.0 if hidden else 0.0
                m.dof_damping[v + 3:v + 6] = .002 if stuck else 2e-6
                d.qfrc_applied[v + 3:v + 6] = 0
                if stuck:                                 # and rubber stands up again when something pushed it over
                    x, y = d.xmat[self.body[h]][6:8]      # how far the plug leans, seen from the plug itself
                    d.qfrc_applied[v + 3:v + 5] = [-.06 * y, .06 * x]
            mujoco.mj_step(m, d)
            for f in self.listeners:
                f(self)


class PhysicsArm(Arm):
    """The same six numbers as the real arm: joint angles in radians."""

    rate = 50
    zero = {"_6": -0.1745}                                # on the real arm 0 is a closed gripper, in the model it is this

    def __init__(self, table):
        self.t, self.twin, self.told = table, None, -1.0   # give it a Cyberwave twin and the twin moves along

    def read(self):
        return {f"_{i}": float(self.t.d.qpos[a]) - self.zero.get(f"_{i}", 0) for i, a in enumerate(self.t.qa, 1)}

    def send(self, joints):
        for j, v in joints.items():
            self.t.d.ctrl[int(j[1:]) - 1] = v + self.zero.get(j, 0)
        if self.twin is not None and self.t.time - self.told > .045:              # about 17 times a second is plenty
            self.told = self.t.time
            self.twin.send({**getattr(self, "now", {}), **joints})

    def move(self, target, seconds):
        super().move(target, seconds)
        if self.twin is not None:
            self.twin.send(dict(self.now))                # and always where the move ended

    def sleep(self, seconds):
        self.t.step(seconds)

    def start_at(self, joints):
        for i, a in enumerate(self.t.qa, 1):
            self.t.d.qpos[a] = joints[f"_{i}"] + self.zero.get(f"_{i}", 0)
        self.send(joints)
        self.last = dict(joints)
        self.t.step(.3)


class PhysicsCamera:
    """Looks at the table from above, the way the real one does: the arm at the top, the board turned around."""

    def __init__(self, table, size=(960, 540), noise=2.0, draw_arm=True):
        self.t, self.size, self.noise = table, size, noise
        self.r = mujoco.Renderer(table.m, size[1], size[0])
        self.o = mujoco.MjvOption()
        self.o.geomgroup[:] = [1, int(draw_arm), int(draw_arm), 0, 0, 0]
        self.cam = mujoco.MjvCamera()
        self.cam.lookat[:] = [.170, .040, .02]
        self.cam.distance, self.cam.azimuth, self.cam.elevation = .60, 180 + math.degrees(ANGLE), -76
        self.rng, self.last = np.random.default_rng(1), (0.0, None)

    def frame(self, skip=2):
        self.t.step((skip + 1) / 30)                      # a real camera takes time too
        return self.snap()

    def snap(self):
        """A picture of this very moment."""
        self.r.update_scene(self.t.d, self.cam, self.o)
        img = self.r.render()[:, :, ::-1].astype(np.float32)
        img = np.clip(img + self.rng.normal(0, self.noise, img.shape), 0, 255).astype(np.uint8)
        self.last = (time.monotonic(), img)
        return img

    def spot(self, point):
        """Which pixel shows this point? The person who clicks the holes in look.py does this by eye."""
        self.r.update_scene(self.t.d, self.cam, self.o)
        g = self.r.scene.camera[0]
        eye, fwd, up = (np.array(v, float) for v in (g.pos, g.forward, g.up))
        for other in (self.r.scene.camera[1],):           # the two eyes of a stereo pair, their middle is the camera
            eye = (eye + np.array(other.pos, float)) / 2
        right = np.cross(fwd, up)
        v = np.asarray(point, float) - eye
        f = self.size[1] / 2 / math.tan(math.radians(self.t.m.vis.global_.fovy) / 2)
        return (self.size[0] / 2 + f * (v @ right) / (v @ fwd), self.size[1] / 2 - f * (v @ up) / (v @ fwd))


def pose_at(axis, z, along, seed=SEED, spin=0.0):
    """Joints that hold a plug standing at this point: fingertips at height z, one finger on each side along the bar."""
    q, axis = dict(seed), np.asarray(axis, float)
    for _ in range(8):
        r = gripper([q[j] for j in ARM])[1][:, 0]
        off = math.degrees(math.atan2(r[0] * along[1] - r[1] * along[0], r[0] * along[0] + r[1] * along[1])) + spin
        off = (off + 90) % 180 - 90
        q = turned(q, -off) or q
        want = np.array([axis[0], axis[1], z]) + away(q) * RADIUS        # the fixed finger touches the plug
        q2 = shift(q, (want - gripper([q[j] for j in ARM])[0]) * 1000)
        if q2 is None:
            raise ValueError("The arm can't reach that")
        q = q2
    return q


def teach(table, arm, error_mm=0.0, tune=True, rng=None):
    """What teach.py, check.py and tune.py do on the real table. error_mm is how far off the person was."""
    rng = rng or np.random.default_rng(0)
    along = on_table(1, 0) - on_table(0, 0)
    data = {}

    def save(name, q, grip):
        data[name] = {"units": "radians", "joints": {**{j: float(q[j]) for j in ARM}, "_6": grip}}

    for h in HOLES:
        p = hole_at(h)
        slip = rng.normal(0, error_mm / 1000, 3) if error_mm else np.zeros(3)
        q = pose_at(p[:2] + slip[:2], p[2] + .009 + slip[2] * .7, along)
        save(f"hole{h}_in", q, .2)
        save(f"hole{h}_above", shift(q, (0, 0, 40)), .2)
    over = pose_at(CENTRE, BLOCK_TOP + .072, along)
    box = pose_at(BOX, .115, [0, 1], seed={**SEED, "_1": .45})
    for name, q in (("carry_board", over), ("box", box), ("box_drop", shift(box, (0, 0, -45))),
                    ("home", shift(box, (-45, 0, 25)) or box)):
        save(name, q, .2)
    for name, g in (("grip_open", .212), ("grip_wide", .512), ("grip_closed", 0.0)):
        save(name, over, g)
    if tune:
        arm.start_at({**data["carry_board"]["joints"], "_6": .212})
        for h in HOLES:
            for name in (f"hole{h}_above", f"hole{h}_in"):
                want = {j: v for j, v in data[name]["joints"].items() if j != "_6"}
                arm.move(want, .8)
                cmd, _, _ = correct_sag(arm, want, want, wait=.35)
                data[name]["command"] = {**data[name]["joints"], **cmd}
            arm.move({j: v for j, v in data[f"hole{h}_above"]["joints"].items() if j != "_6"}, .5)
    return data


class TaughtPoses:
    """The same few questions that Poses answers, without a file."""

    def __init__(self, data):
        self.data = data

    def get(self, name):
        return self.data[name].get("command") or self.data[name]["joints"]

    def missing(self, names):
        return [n for n in names if n not in self.data]
