"""Seed -> task. A task is the layout of a robot scene, a plain-English rule that says when the task is done, a
reference `success(scene)` and test scenes whose answers are known. Everything is a pure function of (family, seed).

How the answers are known: a rule is a list of conditions that must all hold. Each condition owns one part of the scene
(an object's position, its orientation, a joint, the grippers), and can place that part so that the condition holds or
fails, never closer than a margin to the boundary the rule draws. A test scene is built by choosing, per condition,
whether it holds; the scene is done exactly when all of them do. The reference function then labels the scene, and a
scene is kept only if that label agrees with the choice, so the generator and the reference check each other."""
import math
import random

M = 0.006   # metres: no position is placed within 6 mm of a boundary the rule draws
MA = 2.0    # degrees: no angle is placed within 2 degrees of one
XR, YR = (0.20, 0.70), (-0.40, 0.40)  # the part of the table objects are scattered over (metres)
N_DONE, N_NOT_DONE = 12, 12

COLOURS = ["red", "blue", "green", "yellow", "white", "black", "orange", "purple"]
CYL = {"mug": (4.0, 9.5), "can": (3.3, 12.0), "bottle": (3.5, 22.0), "jar": (4.5, 11.0), "cup": (3.8, 11.0),
       "tube": (1.5, 11.5), "beaker": (3.5, 9.0), "canister": (5.0, 16.0)}  # radius, height (cm)
BOX = {"block": (5.0, 5.0, 5.0), "book": (21.0, 15.0, 3.0), "carton": (9.5, 6.5, 19.5), "sponge": (11.0, 7.0, 3.0),
       "case": (16.0, 12.0, 8.0), "brick": (20.0, 10.0, 6.0), "remote": (17.0, 4.5, 2.0), "cartridge": (12.0, 8.0, 4.0)}  # x, y, z (cm)
CONTAINER = {"bin": (30, 20, 12, 0.5), "tray": (35, 25, 4, 0.5), "crate": (40, 30, 18, 1.0), "basket": (28, 22, 14, 0.5),
             "tote": (36, 26, 15, 0.5)}  # inner length, inner width, wall height, floor above the table (cm)
SUPPORT = {"shelf": (40, 20, 15), "stand": (22, 22, 10), "platform": (30, 25, 6), "scale": (18, 18, 7),
           "riser": (26, 16, 12)}  # top length, top width, top above the table (cm)
SLIDING = {"drawer": 30, "slide": 20, "rail": 25}  # travel (cm)
HINGED = {"lid": 110, "door": 120, "flap": 100, "hatch": 95}  # travel (degrees)
TURNING = ["dial", "knob", "valve"]
ZONES = ["drop zone", "staging area", "target area", "outbox", "inspection area", "loading area"]
SPOTS = [(0.32, -0.28), (0.32, 0.0), (0.32, 0.28), (0.56, -0.28), (0.56, 0.0), (0.56, 0.28)]
SIDES = {"further to the robot's left than": (1, 1), "further to the robot's right than": (1, -1),
         "farther from the robot than": (0, 1), "closer to the robot than": (0, -1)}  # axis, sign
FACINGS = {"away from the robot": 0, "to the robot's left": 90, "toward the robot": 180, "to the robot's right": -90}

HELPERS = {
    "_rot": '''def _rot(q, v):
    """Rotate vector v by the quaternion q = [x, y, z, w]."""
    x, y, z, w = q
    tx, ty, tz = 2 * (y * v[2] - z * v[1]), 2 * (z * v[0] - x * v[2]), 2 * (x * v[1] - y * v[0])
    return (v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx)
''',
    "_tilt": '''def _tilt(q):
    """Angle in degrees between the object's own z axis and straight up."""
    return math.degrees(math.acos(max(-1.0, min(1.0, _rot(q, (0, 0, 1))[2]))))
''',
    "_heading": '''def _heading(q):
    """Direction in degrees, in the table plane, of the object's own x axis (0 is world +x, 90 is world +y)."""
    ax = _rot(q, (1, 0, 0))
    return math.degrees(math.atan2(ax[1], ax[0]))
''',
    "_local": '''def _local(frame, p):
    """Horizontal offset of point p from a fixture, along the fixture's own x and y axes."""
    yaw = math.radians(_heading(frame["quat"]))
    dx, dy = p[0] - frame["pos"][0], p[1] - frame["pos"][1]
    return (math.cos(yaw) * dx + math.sin(yaw) * dy, -math.sin(yaw) * dx + math.cos(yaw) * dy)
''',
    "_span": '''def _span(a, c, p):
    """Where p falls along the line from a to c (0 at a, 1 at c), and p's horizontal distance from that line."""
    ux, uy = c[0] - a[0], c[1] - a[1]
    n = ux * ux + uy * uy
    return ((p[0] - a[0]) * ux + (p[1] - a[1]) * uy) / n, abs((p[0] - a[0]) * uy - (p[1] - a[1]) * ux) / math.sqrt(n)
''',
}
NEEDS = {"_rot": [], "_tilt": ["_rot"], "_heading": ["_rot"], "_local": ["_heading"], "_span": []}
ORDER = ["_rot", "_tilt", "_heading", "_local", "_span"]
NS = {"math": math}
for _h in ORDER:
    exec(HELPERS[_h], NS)

SYSTEM = ("You write success checks for robot manipulation tasks. You are given how the scene's state is laid out, the "
          "objects in it and a rule that says when the task is done. Reply with one Python code block that defines "
          "`success(scene)`, returning True when the rule holds for that scene and False when it does not. You may "
          "import only `math`. Do not read files or print. Only your last code block is run.")
LAYOUT = """SCENE STATE
`scene` is a dict with three keys.
- scene["objects"][name] is {"pos": [x, y, z], "quat": [qx, qy, qz, qw]} for every object and fixture. Positions are in metres in the world frame: x points away from the robot, y points to the robot's left, z points up, and the table top is z = 0. `quat` is a unit quaternion, scalar last, that rotates the object's own axes into the world frame.
- scene["joints"][name] is a number: metres for a sliding joint, radians for a hinged or turning joint. 0 is fully closed; for a turning joint 0 is its zero mark and the angle lies between -pi and pi.
- scene["grippers"]["left"] and scene["grippers"]["right"] are each {"pos": [x, y, z], "holding": name or None}."""


class R:
    """Random numbers built only from random.random(), so a seed gives the same task on every Python version."""

    def __init__(self, seed):
        self.r = random.Random(int(seed))

    def f(self, a, b):
        return a + (b - a) * self.r.random()

    def i(self, a, b):
        return a + int(self.r.random() * (b - a + 1))

    def pick(self, xs):
        return xs[int(self.r.random() * len(xs))]

    def chance(self, p):
        return self.r.random() < p

    def sign(self):
        return 1 if self.r.random() < 0.5 else -1

    def shuffle(self, xs):
        xs = list(xs)
        for k in range(len(xs) - 1, 0, -1):
            j = int(self.r.random() * (k + 1))
            xs[k], xs[j] = xs[j], xs[k]
        return xs


def num(x):
    s = ("%.4f" % round(float(x), 4)).rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def cm(metres):
    return num(metres * 100)


def q_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def q_yaw(deg):
    h = math.radians(deg) / 2
    return [0.0, 0.0, math.sin(h), math.cos(h)]


def q_tilt(tilt, azimuth, spin):
    """Spin about the object's own z axis, then tip that axis `tilt` degrees away from straight up."""
    h, a = math.radians(tilt) / 2, math.radians(azimuth)
    return q_mul([math.cos(a) * math.sin(h), math.sin(a) * math.sin(h), 0.0, math.cos(h)], q_yaw(spin))


def wrap(deg):
    d = (deg + 180.0) % 360.0 - 180.0
    return 180.0 if d == -180.0 else d


def rad(deg):
    return round(min(3.1415, max(-3.1415, math.radians(deg))), 4)


def set_pos(st, name, x, y, z):
    st["objects"][name]["pos"] = [round(x, 4), round(y, 4), round(z, 4)]


def set_quat(st, name, q):
    st["objects"][name]["quat"] = [round(c, 5) for c in q]


def to_world(frame, lx, ly):
    yaw = math.radians(NS["_heading"](frame["quat"]))
    return (frame["pos"][0] + math.cos(yaw) * lx - math.sin(yaw) * ly, frame["pos"][1] + math.sin(yaw) * lx + math.cos(yaw) * ly)


def within(rng, half):
    """A coordinate inside [-half, half], at least M from either end, often near an end."""
    edge = half - M
    if edge > 0.02 and rng.chance(0.35):
        return rng.sign() * (edge - rng.f(0, 0.015))
    return rng.f(-edge, edge)


def beyond(rng, half, far=0.05):
    return rng.sign() * (half + rng.f(M, M + far))


def ref(name):
    return 'o["%s"]' % name


class Atom:
    """One condition of a rule."""
    phase = 1  # 1 positions, 2 orientations, 3 joints, 4 grippers: later phases may read what earlier ones placed
    helpers = ()

    def text(self):
        return self.said("`%s`" % self.o)

    def holds(self, st):
        if not hasattr(self, "_code"):
            self._code = compile(self.expr(ref), "<condition>", "eval")
        return bool(eval(self._code, dict(NS, o=st["objects"], j=st["joints"], g=st["grippers"])))

    def variants(self):
        """Wrong versions of this condition that a good set of test scenes must catch: (label, expression)."""
        return [("ignores it", "True")]


class InZone(Atom):
    def __init__(self, o, half, zone, zname):
        self.o, self.half, self.zone, self.zname = o, half, zone, zname

    def expr(self, ref):
        x0, x1, y0, y1 = self.zone
        return '%s <= %s["pos"][0] <= %s and %s <= %s["pos"][1] <= %s' % (num(x0), ref(self.o), num(x1), num(y0), ref(self.o), num(y1))

    def said(self, subj):
        x0, x1, y0, y1 = self.zone
        return "%s is in the %s: its centre lies within the rectangle from x = %s cm to %s cm and y = %s cm to %s cm" % (
            subj, self.zname, cm(x0), cm(x1), cm(y0), cm(y1))

    def sample(self, rng, st, want):
        x0, x1, y0, y1 = self.zone
        hx, hy = (x1 - x0) / 2, (y1 - y0) / 2
        if want:
            dx, dy = within(rng, hx), within(rng, hy)
        elif rng.chance(0.6):
            dx, dy = (beyond(rng, hx), within(rng, hy)) if rng.chance(0.5) else (within(rng, hx), beyond(rng, hy))
        else:
            dx, dy = rng.f(XR[0], XR[1]) - (x0 + x1) / 2, rng.f(YR[0], YR[1]) - (y0 + y1) / 2
        set_pos(st, self.o, (x0 + x1) / 2 + dx, (y0 + y1) / 2 + dy, self.half)


class Inside(Atom):
    helpers = ("_local",)

    def __init__(self, o, half, c, dims):
        self.o, self.half, self.c = o, half, c
        self.L, self.W, self.H = dims

    def expr(self, ref):
        O, C = ref(self.o), 'o["%s"]' % self.c
        return 'abs(_local(%s, %s["pos"])[0]) <= %s and abs(_local(%s, %s["pos"])[1]) <= %s and 0 <= %s["pos"][2] - %s["pos"][2] <= %s' % (
            C, O, num(self.L / 2), C, O, num(self.W / 2), O, C, num(self.H))

    def said(self, subj):
        return "%s is inside `%s`: its centre is within `%s`'s inner footprint, and between the inside floor and the rim" % (subj, self.c, self.c)

    def sample(self, rng, st, want):
        r = 0.0 if want else rng.f(0, 1)
        lx, ly, dz = within(rng, self.L / 2), within(rng, self.W / 2), rng.f(0.012, self.H - 0.008)
        if not want and r < 0.45:  # beside the container, at a height that would pass
            if rng.chance(0.5):
                lx = beyond(rng, self.L / 2)
            else:
                ly = beyond(rng, self.W / 2)
        elif not want and r < 0.8:  # over the container, above its rim
            dz = self.H + rng.f(0.008, 0.15)
        elif not want:  # somewhere else on the table
            set_pos(st, self.o, rng.f(XR[0], XR[1]), rng.f(YR[0], YR[1]), self.half)
            return
        x, y = to_world(st["objects"][self.c], lx, ly)
        set_pos(st, self.o, x, y, st["objects"][self.c]["pos"][2] + dz)


class On(Atom):
    helpers = ("_local",)

    def __init__(self, o, half, s, dims):
        self.o, self.half, self.s = o, half, s
        self.L, self.W = dims

    def expr(self, ref):
        O, S = ref(self.o), 'o["%s"]' % self.s
        return 'abs(_local(%s, %s["pos"])[0]) <= %s and abs(_local(%s, %s["pos"])[1]) <= %s and abs(%s["pos"][2] - %s - %s["pos"][2]) <= 0.01' % (
            S, O, num(self.L / 2), S, O, num(self.W / 2), O, num(self.half), S)

    def said(self, subj):
        return "%s is resting on `%s`: its centre is over `%s`'s top face and its underside is within 1 cm of that face (it stays upright)" % (subj, self.s, self.s)

    def sample(self, rng, st, want):
        r = 0.0 if want else rng.f(0, 1)
        lx, ly, dz = within(rng, self.L / 2), within(rng, self.W / 2), rng.f(-0.004, 0.004)
        if not want and r < 0.45:  # beside the support, at the height that would pass
            if rng.chance(0.5):
                lx = beyond(rng, self.L / 2)
            else:
                ly = beyond(rng, self.W / 2)
        elif not want and r < 0.85:  # held over the support
            dz = rng.f(0.02, 0.15)
        elif not want:  # on the table
            set_pos(st, self.o, rng.f(XR[0], XR[1]), rng.f(YR[0], YR[1]), self.half)
            return
        x, y = to_world(st["objects"][self.s], lx, ly)
        set_pos(st, self.o, x, y, st["objects"][self.s]["pos"][2] + self.half + dz)


class Near(Atom):
    def __init__(self, o, half, p, d, far):
        self.o, self.half, self.p, self.d, self.far = o, half, p, d, far

    def expr(self, ref):
        O, P = ref(self.o), 'o["%s"]' % self.p
        return 'math.hypot(%s["pos"][0] - %s["pos"][0], %s["pos"][1] - %s["pos"][1]) %s %s' % (O, P, O, P, ">=" if self.far else "<=", num(self.d))

    def said(self, subj):
        how = "at least %s cm away from" if self.far else "no more than %s cm from"
        return "%s is %s `%s`, measured horizontally between their centres" % (subj, how % cm(self.d), self.p)

    def sample(self, rng, st, want):
        if want != self.far:
            dist = self.d - rng.f(M, M + 0.02) if rng.chance(0.4) else rng.f(0.02, self.d - M)
        else:
            dist = self.d + (rng.f(M, M + 0.03) if rng.chance(0.5) else rng.f(M, 0.25))
        a, p = rng.f(0, 2 * math.pi), st["objects"][self.p]["pos"]
        set_pos(st, self.o, p[0] + dist * math.cos(a), p[1] + dist * math.sin(a), self.half)

    def variants(self):
        return [("ignores it", "True"), ("has it backwards", "not (%s)" % self.expr(ref))]


class SideOf(Atom):
    def __init__(self, o, half, p, word, d):
        self.o, self.half, self.p, self.word, self.d = o, half, p, word, d
        self.axis, self.sign = SIDES[word]

    def expr(self, ref):
        a, b = '%s["pos"][%d]' % (ref(self.o), self.axis), 'o["%s"]["pos"][%d]' % (self.p, self.axis)
        return "%s - %s >= %s" % (((a, b) if self.sign > 0 else (b, a)) + (num(self.d),))

    def said(self, subj):
        return "%s is at least %s cm %s `%s`, comparing their centres" % (subj, cm(self.d), self.word, self.p)

    def sample(self, rng, st, want):
        r = rng.f(0, 1)
        if want:
            s = self.d + (rng.f(M, M + 0.02) if r < 0.4 else rng.f(M, 0.25))
        elif r < 0.45:
            s = self.d - rng.f(M, M + 0.02)
        elif r < 0.75:  # the right distance on the wrong side
            s = -(self.d + rng.f(M, 0.2))
        else:
            s = rng.f(-0.25, self.d - M)
        p = list(st["objects"][self.p]["pos"])
        other = p[1 - self.axis] + rng.f(-0.15, 0.15)
        along = p[self.axis] + self.sign * s
        set_pos(st, self.o, along if self.axis == 0 else other, other if self.axis == 0 else along, self.half)

    def variants(self):
        flipped = self.expr(ref).split(" >= ")[0].split(" - ")
        return [("ignores it", "True"), ("has the side backwards", "%s - %s >= %s" % (flipped[1], flipped[0], num(self.d)))]


class Lifted(Atom):
    def __init__(self, o, half, h):
        self.o, self.half, self.h = o, half, h

    def expr(self, ref):
        return '%s["pos"][2] - %s >= %s' % (ref(self.o), num(self.half), num(self.h))

    def said(self, subj):
        return "%s is lifted clear of the table: its lowest point is at least %s cm above the table top (it stays upright)" % (subj, cm(self.h))

    def sample(self, rng, st, want):
        if want:
            up = self.h + (rng.f(M, M + 0.02) if rng.chance(0.4) else rng.f(M, 0.25))
        else:
            up = self.h - rng.f(M, M + 0.015) if rng.chance(0.5) else rng.f(0, self.h - M)
        p = st["objects"][self.o]["pos"]
        set_pos(st, self.o, p[0], p[1], self.half + up)

    def variants(self):
        wrong = [("measures from the centre", '%s["pos"][2] >= %s' % (ref(self.o), num(self.h)))]
        return [("ignores it", "True")] + (wrong if self.half >= 0.03 else [])


class Tilt(Atom):
    phase = 2
    helpers = ("_tilt",)
    SAID = {"upright": "%s is upright: its own z axis is within %d degrees of straight up",
            "side": "%s is lying on its side: its own z axis is within %d degrees of horizontal",
            "inverted": "%s is upside down: its own z axis is within %d degrees of straight down"}

    def __init__(self, o, mode, th):
        self.o, self.mode, self.th = o, mode, th

    def expr(self, ref):
        t = '_tilt(%s["quat"])' % ref(self.o)
        return {"upright": "%s <= %d" % (t, self.th), "side": "abs(%s - 90) <= %d" % (t, self.th),
                "inverted": "%s >= %d" % (t, 180 - self.th)}[self.mode]

    def said(self, subj):
        return self.SAID[self.mode] % (subj, self.th)

    def sample(self, rng, st, want):
        th, r = self.th, rng.f(0, 1)
        if self.mode == "side":
            if want:
                t = 90 + rng.sign() * (th - rng.f(MA, MA + 4)) if r < 0.4 else rng.f(90 - th + MA, 90 + th - MA)
            elif r < 0.5:
                t = 90 + rng.sign() * (th + rng.f(MA, MA + 8))
            else:
                t = rng.f(0, 90 - th - MA) if rng.chance(0.5) else rng.f(90 + th + MA, 180)
        else:  # upright, or inverted as its mirror image
            if want:
                t = th - rng.f(MA, MA + 4) if r < 0.4 else rng.f(0, th - MA)
            elif r < 0.4:
                t = th + rng.f(MA, MA + 8)
            elif r < 0.7:
                t = rng.f(80, 100)
            else:
                t = rng.f(th + MA, 180)
            if self.mode == "inverted":
                t = 180 - t
        set_quat(st, self.o, q_tilt(min(180.0, max(0.0, t)), rng.f(0, 360), rng.f(0, 360)))


class Faces(Atom):
    phase = 2
    helpers = ("_heading",)

    def __init__(self, o, word, th):
        self.o, self.word, self.th = o, word, th

    def expr(self, ref):
        return 'abs((_heading(%s["quat"]) - %d + 180) %% 360 - 180) <= %d' % (ref(self.o), FACINGS[self.word], self.th)

    def said(self, subj):
        return "%s faces %s: its front points that way within %d degrees, measured in the table plane" % (subj, self.word, self.th)

    def sample(self, rng, st, want):
        th, r = self.th, rng.f(0, 1)
        if want:
            d = rng.sign() * (th - rng.f(MA, MA + 4)) if r < 0.4 else rng.f(-(th - MA), th - MA)
        else:
            d = rng.sign() * (th + rng.f(MA, MA + 10) if r < 0.5 else rng.f(th + MA, 180))
        set_quat(st, self.o, q_yaw(FACINGS[self.word] + d))

    def variants(self):
        return [("ignores it", "True"), ("forgets that angles wrap round", 'abs(_heading(%s["quat"]) - %d) <= %d' % (ref(self.o), FACINGS[self.word], self.th))][:2 if FACINGS[self.word] == 180 else 1]


class Aligned(Atom):
    phase = 2
    helpers = ("_heading",)

    def __init__(self, o, p, th):
        self.o, self.p, self.th = o, p, th

    def expr(self, ref):
        return 'abs((_heading(%s["quat"]) - _heading(o["%s"]["quat"]) + 90) %% 180 - 90) <= %d' % (ref(self.o), self.p, self.th)

    def said(self, subj):
        return "%s is parallel to `%s`: their fronts point along the same line within %d degrees, in the same or in opposite directions, measured in the table plane" % (subj, self.p, self.th)

    def sample(self, rng, st, want):
        th, r = self.th, rng.f(0, 1)
        if want:
            d = rng.sign() * (th - rng.f(MA, MA + 4)) if r < 0.4 else rng.f(-(th - MA), th - MA)
        else:
            d = rng.sign() * (th + rng.f(MA, MA + 10) if r < 0.5 else rng.f(th + MA, 90))
        base = NS["_heading"](st["objects"][self.p]["quat"])
        set_quat(st, self.o, q_yaw(base + d + (180 if rng.chance(0.5) else 0)))


class Joint(Atom):
    """A joint is closed (at most `v`), open at least `v`, or (turning joints) pointing at a mark."""
    phase = 3

    def __init__(self, o, kind, mode, v, top, tol=0):
        self.o, self.kind, self.mode, self.v, self.top, self.tol = o, kind, mode, v, top, tol  # v, top: cm or degrees

    def expr(self, ref):
        J = 'j["%s"]' % self.o
        if self.mode == "at":
            return "abs((math.degrees(%s) - %d + 180) %% 360 - 180) <= %d" % (J, self.v, self.tol)
        bound = num(self.v / 100.0) if self.kind == "sliding" else "math.radians(%d)" % self.v
        return "%s %s %s" % (J, "<=" if self.mode == "closed" else ">=", bound)

    def said(self, subj):
        unit = "%s cm" % num(self.v) if self.kind == "sliding" else "%d degrees" % self.v
        if self.mode == "at":
            return "%s points at its %d degree mark, within %d degrees either way" % (subj, self.v, self.tol)
        return ("%s is closed: open no more than %s" if self.mode == "closed" else "%s is open at least %s") % (subj, unit)

    def sample(self, rng, st, want):
        r = rng.f(0, 1)
        if self.mode == "at":
            if want:
                d = rng.sign() * (self.tol - rng.f(MA, MA + 4)) if r < 0.4 else rng.f(-(self.tol - MA), self.tol - MA)
            else:
                d = rng.sign() * (self.tol + rng.f(MA, MA + 10) if r < 0.5 else rng.f(self.tol + MA, 180))
            st["joints"][self.o] = rad(wrap(self.v + d))
            return
        m = 0.3 if self.kind == "sliding" else 1.5  # margin, in cm or degrees
        below = want == (self.mode == "closed")
        if below:
            x = self.v - rng.f(m, m * 3) if r < 0.4 and self.v > m * 3 else rng.f(0, self.v - m)
        else:
            x = min(self.top, self.v + rng.f(m, m * 4)) if r < 0.5 else rng.f(self.v + m, self.top)
        st["joints"][self.o] = round(x / 100.0, 4) if self.kind == "sliding" else rad(x)

    def variants(self):
        J = 'j["%s"]' % self.o
        if self.mode == "at":
            return [("ignores it", "True")] + ([("forgets that angles wrap round", "abs(math.degrees(%s) - %d) <= %d" % (J, self.v, self.tol))] if abs(self.v) == 180 else [])
        wrong = "%s %s %s" % (J, "<=" if self.mode == "closed" else ">=", num(self.v) if self.kind == "sliding" else str(self.v))
        return [("ignores it", "True"), ("forgets to convert units", wrong)]


class Grip(Atom):
    """The grippers have let go of an object, one of them holds it, or both are clear of it."""
    phase = 4

    def __init__(self, o, mode, side="left", d=0.0, others=()):
        self.o, self.mode, self.side, self.d, self.others = o, mode, side, d, list(others)

    def expr(self, ref):
        if self.mode == "released":
            return 'g["left"]["holding"] != "%s" and g["right"]["holding"] != "%s"' % (self.o, self.o)
        if self.mode == "held":
            return 'g["%s"]["holding"] == "%s"' % (self.side, self.o)
        return 'min(math.dist(g[s]["pos"], %s["pos"]) for s in ("left", "right")) >= %s' % (ref(self.o), num(self.d))

    def said(self, subj):
        if self.mode == "released":
            return "%s has been let go: neither gripper is holding it" % subj
        if self.mode == "held":
            return "%s is held by the %s gripper" % (subj, self.side)
        return "%s is clear of the grippers: each gripper's position is at least %s cm from its centre" % (subj, cm(self.d))

    def sample(self, rng, st, want):
        g, p = st["grippers"], st["objects"][self.o]["pos"]
        other = "right" if self.side == "left" else "left"

        def hold(side, name):
            g[side]["holding"] = name
            q = st["objects"][name]["pos"]
            g[side]["pos"] = [round(q[0], 4), round(q[1], 4), round(q[2] + 0.03, 4)]

        if self.mode == "clear":
            close = None if want else rng.pick(["left", "right"])
            for side in ("left", "right"):
                if side == close:
                    dist = self.d - rng.f(M, M + 0.02) if rng.chance(0.5) else rng.f(0.02, self.d - M)
                else:
                    dist = self.d + (rng.f(M, M + 0.02) if rng.chance(0.4) else rng.f(M, 0.3))
                a, e = rng.f(0, 2 * math.pi), rng.f(0.2, 1.4)  # direction: any way round, above the object
                g[side] = {"pos": [round(p[0] + dist * math.cos(e) * math.cos(a), 4), round(p[1] + dist * math.cos(e) * math.sin(a), 4),
                                   round(p[2] + dist * math.sin(e), 4)], "holding": None}
            return
        g["left"]["holding"] = g["right"]["holding"] = None
        if self.mode == "released":
            if not want:
                hold(rng.pick(["left", "right"]), self.o)
            elif self.others and rng.chance(0.35):  # still done: a gripper holds something else
                hold(rng.pick(["left", "right"]), rng.pick(self.others))
        elif want:
            hold(self.side, self.o)
        else:
            r = rng.f(0, 1)
            if r < 0.4:
                hold(other, self.o)
            elif r < 0.65 and self.others:
                hold(self.side, rng.pick(self.others))


class Either(Atom):
    """Two conditions on the same part of the scene, of which at least one must hold."""

    def __init__(self, a, b):
        self.a, self.b, self.o, self.turn = a, b, a.o, 0
        self.phase, self.helpers = a.phase, tuple(a.helpers) + tuple(b.helpers)

    def expr(self, ref):
        return "(%s) or (%s)" % (self.a.expr(ref), self.b.expr(ref))

    def text(self):
        return "either %s, or %s" % (self.a.text(), self.b.text())

    def sample(self, rng, st, want):
        if want:
            self.turn += 1
            (self.a if self.turn % 2 else self.b).sample(rng, st, True)
            return
        for _ in range(40):
            self.a.sample(rng, st, False)
            if not self.b.holds(st):
                return

    def variants(self):
        return [("ignores it", "True"), ("drops the first choice", self.b.expr(ref)), ("drops the second choice", self.a.expr(ref))]


class Count(Atom):
    """How many of several like objects meet one condition."""
    WORDS = {"all": "every one", "none": "none", "least": "at least %d", "exactly": "exactly %d", "most": "at most %d"}

    def __init__(self, inners, op, m, noun):
        self.inners, self.op, self.m, self.noun = inners, op, m, noun
        self.o, self.phase, self.helpers = inners[0].o, inners[0].phase, inners[0].helpers
        n = len(inners)
        self.test = {"all": ("==", n), "none": ("==", 0), "least": (">=", m), "exactly": ("==", m), "most": ("<=", m)}[op]

    def expr(self, ref, bound=None):
        names = ", ".join('"%s"' % a.o for a in self.inners)
        return "sum(1 for n in (%s) if %s) %s %d" % (names, self.inners[0].expr(lambda _: "o[n]"), self.test[0], self.test[1] if bound is None else bound)

    def text(self):
        many = self.WORDS[self.op] % self.m if "%d" in self.WORDS[self.op] else self.WORDS[self.op]
        names = ", ".join("`%s`" % a.o for a in self.inners)
        verb = "meet" if self.op in ("least", "most") or (self.op == "exactly" and self.m != 1) else "meets"
        return "%s of the %d %ss (%s) %s this condition: %s" % (many, len(self.inners), self.noun, names, verb, self.inners[0].said("the " + self.noun))

    def ok(self, k):
        return {"==": k == self.test[1], ">=": k >= self.test[1], "<=": k <= self.test[1]}[self.test[0]]

    def sample(self, rng, st, want):
        ks = [k for k in range(len(self.inners) + 1) if self.ok(k) == want]
        ks = [k for k in ks for _ in range(3 if abs(k - self.test[1]) <= 1 else 1)]  # mostly just inside or just outside
        k = rng.pick(ks)
        chosen = set(rng.shuffle(range(len(self.inners)))[:k])
        for i, a in enumerate(self.inners):
            a.sample(rng, st, i in chosen)

    def variants(self):
        n, out = len(self.inners), [("ignores it", "True")]
        for b in (self.test[1] - 1, self.test[1] + 1):
            if 0 <= b <= n:
                out.append(("counts to %d, not %d" % (b, self.test[1]), self.expr(ref, b)))
        return out


# ---- Conditions that no training task and no task of the main eval uses. They exist for the transfer eval only. ----
# Each cycles through its ways of failing, so that even a few not-done scenes cover the wrong versions listed.


class Stacked(Atom):
    """One movable object rests on another."""

    def __init__(self, o, half, p, phalf, r):
        self.o, self.half, self.p, self.phalf, self.r, self.miss = o, half, p, phalf, r, 0

    def expr(self, ref, height="faces"):
        O, P = ref(self.o), 'o["%s"]' % self.p
        flat = 'math.hypot(%s["pos"][0] - %s["pos"][0], %s["pos"][1] - %s["pos"][1]) <= %s' % (O, P, O, P, num(self.r))
        if height == "none":
            return flat
        if height == "centres":
            return '%s and abs(%s["pos"][2] - %s["pos"][2]) <= 0.01' % (flat, O, P)
        return '%s and abs(%s["pos"][2] - %s - (%s["pos"][2] + %s)) <= 0.01' % (flat, O, num(self.half), P, num(self.phalf))

    def said(self, subj):
        return ("%s is stacked on `%s`: its centre is no more than %s cm from `%s`'s centre, measured horizontally, and its "
                "underside is within 1 cm of `%s`'s top face (both stay upright)") % (subj, self.p, cm(self.r), self.p, self.p)

    def sample(self, rng, st, want):
        p = st["objects"][self.p]["pos"]
        dist = self.r - rng.f(M, M + 0.01) if rng.chance(0.4) else rng.f(0, self.r - M)
        dz, a = rng.f(-0.004, 0.004), rng.f(0, 2 * math.pi)
        if not want:
            self.miss += 1
            if self.miss % 3 == 1:    # held over the lower object
                dz = rng.f(0.02, 0.15)
            elif self.miss % 3 == 2:  # beside it, at the height that would pass
                dist = self.r + rng.f(M, M + 0.05)
            else:                     # on the table next to it
                dist = self.r + rng.f(0.03, 0.2)
                set_pos(st, self.o, p[0] + dist * math.cos(a), p[1] + dist * math.sin(a), self.half)
                return
        set_pos(st, self.o, p[0] + dist * math.cos(a), p[1] + dist * math.sin(a), p[2] + self.phalf + self.half + dz)

    def variants(self):
        return [("ignores it", "True"), ("forgets the height", self.expr(ref, "none")),
                ("compares the heights of the two centres", self.expr(ref, "centres"))]


class Between(Atom):
    """An object lies between two others."""
    helpers = ("_span",)

    def __init__(self, o, half, a, c, d):
        self.o, self.half, self.a, self.c, self.d, self.miss = o, half, a, c, d, 0

    def _span(self, ref):
        return '_span(o["%s"]["pos"], o["%s"]["pos"], %s["pos"])' % (self.a, self.c, ref(self.o))

    def expr(self, ref):
        s = self._span(ref)
        return "0 <= %s[0] <= 1 and %s[1] <= %s" % (s, s, num(self.d))

    def said(self, subj):
        return ("%s lies between `%s` and `%s`: the point on the straight line through their two centres that is closest to "
                "its centre falls between those centres, and its centre is no more than %s cm from that line (all measured "
                "horizontally)") % (subj, self.a, self.c, cm(self.d))

    def sample(self, rng, st, want):
        L, th = rng.f(0.22, 0.42), rng.f(0, 2 * math.pi)
        ux, uy = math.cos(th), math.sin(th)
        ax, ay = rng.f(0.3, 0.6) - ux * L / 2, rng.f(-0.2, 0.2) - uy * L / 2
        set_pos(st, self.a, ax, ay, st["objects"][self.a]["pos"][2])
        set_pos(st, self.c, ax + ux * L, ay + uy * L, st["objects"][self.c]["pos"][2])
        end = M + rng.f(0, 0.015)
        s = (end if rng.chance(0.5) else L - end) if rng.chance(0.4) else rng.f(M, L - M)
        side = rng.sign() * (self.d - M - rng.f(0, 0.01)) if rng.chance(0.35) else rng.f(-(self.d - M), self.d - M)
        if not want:
            self.miss += 1
            if self.miss % 2:  # in line with the two, but past one of them
                s = -rng.f(M, M + 0.08) if rng.chance(0.5) else L + rng.f(M, M + 0.08)
            else:              # level with the gap between them, but too far to the side
                side = rng.sign() * (self.d + rng.f(M, M + 0.06))
        set_pos(st, self.o, ax + ux * s - uy * side, ay + uy * s + ux * side, self.half)

    def variants(self):
        s = self._span(ref)
        return [("ignores it", "True"), ("only checks the distance from the line", "%s[1] <= %s" % (s, num(self.d))),
                ("only checks that it is level with the gap", "0 <= %s[0] <= 1" % s)]


class Ordered(Atom):
    """Three objects stand in a stated order along one direction, each a minimum gap past the one before."""
    WORDS = {"left": (1, -1), "away": (0, 1)}  # axis, and whether the coordinate rises or falls along the order

    def __init__(self, names, halves, word, gap):
        self.names, self.halves, self.word, self.gap, self.o, self.miss = list(names), list(halves), word, gap, names[0], 0
        self.axis, self.sign = self.WORDS[word]

    def expr(self, ref, gap=None, backwards=False):
        seq = self.names[::-1] if backwards else self.names
        g = num(self.gap if gap is None else gap)
        at = lambda n: 'o["%s"]["pos"][%d]' % (n, self.axis)
        step = lambda a, b: "%s - %s >= %s" % ((at(b), at(a), g) if self.sign > 0 else (at(a), at(b), g))
        return " and ".join(step(seq[i], seq[i + 1]) for i in range(len(seq) - 1))

    def text(self):
        names = ", ".join("`%s`" % n for n in self.names)
        if self.word == "left":
            return ("going from the robot's left to its right, the order is %s: each one's centre is at least %s cm further "
                    "to the right than the centre of the one before it") % (names, cm(self.gap))
        return ("going away from the robot, the order is %s: each one's centre is at least %s cm farther from the robot than "
                "the centre of the one before it") % (names, cm(self.gap))

    def sample(self, rng, st, want):
        g = self.gap
        gaps = [g + (rng.f(M, M + 0.02) if rng.chance(0.4) else rng.f(M, 0.08)) for _ in range(2)]
        order = [0, 1, 2]
        if not want:
            self.miss += 1
            if self.miss % 3 == 1:    # in the right order, but one pair too close together
                gaps[rng.pick([0, 1])] = g - rng.f(M, M + 0.015)
            elif self.miss % 3 == 2:  # two neighbours have changed places
                k = rng.pick([0, 1])
                order[k], order[k + 1] = order[k + 1], order[k]
            else:                     # the whole order is reversed
                order = [2, 1, 0]
        lo, hi = XR if self.axis == 0 else YR
        if self.sign < 0:
            lo, hi = -hi, -lo
        start = rng.f(lo, max(lo, hi - gaps[0] - gaps[1]))
        along = [start, start + gaps[0], start + gaps[0] + gaps[1]]  # rising along the stated order
        olo, ohi = YR if self.axis == 0 else XR
        for slot, k in enumerate(order):
            v, other = self.sign * along[slot], rng.f(olo, ohi)
            set_pos(st, self.names[k], v if self.axis == 0 else other, other if self.axis == 0 else v, self.halves[k])

    def variants(self):
        return [("ignores it", "True"), ("has the order backwards", self.expr(ref, backwards=True)),
                ("ignores the minimum gap", self.expr(ref, gap=0))]


class JointBand(Atom):
    """A sliding or hinged joint is partly open: between two limits."""
    phase = 3

    def __init__(self, o, kind, lo, hi, top):
        self.o, self.kind, self.lo, self.hi, self.top, self.miss = o, kind, lo, hi, top, 0  # cm or degrees

    def expr(self, ref, raw=False, lower=True, upper=True):
        J = 'j["%s"]' % self.o
        f = (lambda v: num(v)) if raw else (lambda v: num(v / 100.0)) if self.kind == "sliding" else (lambda v: "math.radians(%d)" % v)
        return " and ".join((["%s >= %s" % (J, f(self.lo))] if lower else []) + (["%s <= %s" % (J, f(self.hi))] if upper else []))

    def said(self, subj):
        unit = "cm" if self.kind == "sliding" else "degrees"
        return "%s is partly open: open at least %s %s and at most %s %s" % (subj, num(self.lo), unit, num(self.hi), unit)

    def sample(self, rng, st, want):
        m = 0.3 if self.kind == "sliding" else 1.5  # margin, in cm or degrees
        if want:
            edge = rng.f(m, 2 * m)
            x = (self.lo + edge if rng.chance(0.5) else self.hi - edge) if rng.chance(0.4) else rng.f(self.lo + m, self.hi - m)
        else:
            self.miss += 1
            if self.miss % 2:  # not open enough
                x = self.lo - rng.f(m, 3 * m) if rng.chance(0.5) else rng.f(0, self.lo - m)
            else:              # open too far
                x = min(self.top, self.hi + rng.f(m, 4 * m)) if rng.chance(0.5) else rng.f(self.hi + m, self.top)
        st["joints"][self.o] = round(x / 100.0, 4) if self.kind == "sliding" else rad(x)

    def variants(self):
        return [("ignores it", "True"), ("forgets to convert units", self.expr(ref, raw=True)),
                ("only checks the lower limit", self.expr(ref, upper=False)), ("only checks the upper limit", self.expr(ref, lower=False))]


class Hands(Atom):
    """What the grippers themselves are doing: both empty, one raised, or both raised."""
    phase = 4

    def __init__(self, mode, names, side, h):
        self.mode, self.names, self.side, self.h, self.o, self.miss = mode, list(names), side, h, "grippers", 0

    def expr(self, ref, only=None, raw=False):
        sides = [only] if only else [self.side] if self.mode == "raised" else ["left", "right"]
        if self.mode == "empty":
            return " and ".join('g["%s"]["holding"] is None' % s for s in sides)
        return " and ".join('g["%s"]["pos"][2] >= %s' % (s, num(self.h * 100) if raw else num(self.h)) for s in sides)

    def text(self):
        if self.mode == "empty":
            return "both grippers are empty: neither one is holding anything"
        if self.mode == "raised":
            return "the %s gripper is raised: its position is at least %s cm above the table top" % (self.side, cm(self.h))
        return "both grippers are raised: the position of each is at least %s cm above the table top" % cm(self.h)

    def sample(self, rng, st, want):
        g = st["grippers"]
        low = None
        if not want:
            self.miss += 1
            low = self.side if self.mode == "raised" else ("right" if self.miss % 2 else "left")
        if self.mode == "empty":
            g["left"]["holding"] = g["right"]["holding"] = None
            if low:
                name = rng.pick(self.names)
                q = st["objects"][name]["pos"]
                g[low] = {"pos": [round(q[0], 4), round(q[1], 4), round(q[2] + 0.03, 4)], "holding": name}
            return
        for s in ([self.side] if self.mode == "raised" else ["left", "right"]):
            if s == low:
                z = self.h - (rng.f(M, M + 0.02) if rng.chance(0.5) else rng.f(M, self.h - 0.02))
            else:
                z = self.h + (rng.f(M, M + 0.02) if rng.chance(0.4) else rng.f(M, 0.2))
            g[s]["pos"][2] = round(z, 4)

    def variants(self):
        out = [("ignores it", "True")]
        if self.mode != "empty":
            out.append(("forgets to convert units", self.expr(ref, raw=True)))
        if self.mode != "raised":
            out += [("only checks the left gripper", self.expr(ref, only="left")), ("only checks the right gripper", self.expr(ref, only="right"))]
        return out


class AxisPoints(Atom):
    """An object lies on its side with its top pointing a stated way."""
    phase = 2
    helpers = ("_rot",)

    def __init__(self, o, word, th):
        self.o, self.word, self.th, self.miss = o, word, th, 0

    def _part(self, ref, flip=False):
        a = math.radians(FACINGS[self.word])
        dx, dy = int(round(math.cos(a))), int(round(math.sin(a)))
        k, s = (0, dx) if dx else (1, dy)
        return '%s_rot(%s["quat"], (0, 0, 1))[%d]' % ("-" if (s < 0) != flip else "", ref(self.o), k)

    def expr(self, ref, flip=False):
        return "math.degrees(math.acos(max(-1.0, min(1.0, %s)))) <= %d" % (self._part(ref, flip), self.th)

    def said(self, subj):
        return "%s is lying with its top pointing %s: its own z axis is within %d degrees of that direction" % (subj, self.word, self.th)

    def sample(self, rng, st, want):
        th, round_it = self.th, rng.f(0, 360)
        if want:
            off = th - rng.f(MA, MA + 4) if rng.chance(0.4) else rng.f(0, th - MA)
        else:
            self.miss += 1
            if self.miss % 2:  # flat on its side, but pointing some other way
                off, round_it = rng.f(th + MA + 3, 180), rng.pick([0, 180]) + rng.f(-8, 8)
            else:
                off = th + rng.f(MA, MA + 10) if rng.chance(0.5) else rng.f(th + MA, 180)
        d, s, p = math.radians(off), math.radians(round_it), math.radians(FACINGS[self.word])
        vx = math.cos(d) * math.cos(p) - math.sin(d) * math.cos(s) * math.sin(p)  # a unit vector `off` degrees from the stated direction
        vy = math.cos(d) * math.sin(p) + math.sin(d) * math.cos(s) * math.cos(p)
        vz = math.sin(d) * math.sin(s)
        tilt = math.degrees(math.acos(max(-1.0, min(1.0, vz))))
        set_quat(st, self.o, q_tilt(tilt, math.degrees(math.atan2(vy, vx)) + 90.0, rng.f(0, 360)))

    def variants(self):
        flat = 'abs(_rot(%s["quat"], (0, 0, 1))[2]) <= %s' % (ref(self.o), num(math.sin(math.radians(self.th))))
        return [("ignores it", "True"), ("has the direction backwards", self.expr(ref, flip=True)),
                ("only checks that it lies on its side", flat)]


class Builder:
    """Draws the objects, fixtures and conditions of one task."""

    def __init__(self, rng):
        self.rng = rng
        self.objects, self.fixtures, self.joints = {}, {}, {}  # name -> description (insertion order is scene order)
        self.used, self.gripped = set(), False
        self.spots, self.zones = rng.shuffle(SPOTS), rng.shuffle(ZONES)

    # -- things in the scene
    def movable(self, shape=None, kind=None, colour=None):
        rng = self.rng
        for _ in range(200):
            k = kind or rng.pick(sorted(CYL) + sorted(BOX) if shape is None else sorted(CYL) + ["carton"] if shape == "axis" else sorted(BOX))
            name = "%s_%s" % (colour or rng.pick(COLOURS), k)
            if name not in self.objects:
                break
            colour = None
        if k in CYL:
            r, h = CYL[k]
            self.objects[name] = {"kind": k, "shape": "cyl", "half": h / 200.0,
                                  "says": "a cylinder, radius %s cm, height %s cm. Its own z axis runs along its axis, out of its top. `pos` is its centre." % (num(r), num(h))}
        else:
            x, y, z = BOX[k]
            self.objects[name] = {"kind": k, "shape": "box", "half": z / 200.0,
                                  "says": "a box, %s cm (own x) by %s cm (own y) by %s cm (own z). Its own x axis points out of its front and its own z axis out of its top. `pos` is its centre." % (num(x), num(y), num(z))}
        return name

    def fixture(self, table):
        rng = self.rng
        kind = rng.pick([k for k in sorted(table) if k not in self.fixtures])
        turns = rng.chance(0.75)
        moves = "It may be moved and turned about the vertical axis from scene to scene." if turns else "It may be moved from scene to scene but stays square to the world axes."
        if table is CONTAINER:
            L, W, H, floor = table[kind]
            says = "an open-top container. Inside it is %d cm long (own x) by %d cm wide (own y), and its walls rise %d cm above its inside floor. `pos` is the centre of its inside floor. %s" % (L, W, H, moves)
            self.fixtures[kind] = {"dims": (L / 100.0, W / 100.0, H / 100.0), "z": floor / 100.0, "turns": turns, "spot": self.spots.pop(), "says": says}
        else:
            L, W, top = table[kind]
            says = "a support with a flat top face, %d cm (own x) by %d cm (own y). `pos` is the centre of its top face. %s" % (L, W, moves)
            self.fixtures[kind] = {"dims": (L / 100.0, W / 100.0), "z": top / 100.0, "turns": turns, "spot": self.spots.pop(), "says": says}
        return kind

    def joint(self, kind):
        rng = self.rng
        table = {"sliding": sorted(SLIDING), "hinged": sorted(HINGED), "turning": TURNING}[kind]
        name = rng.pick([n for n in table if n not in self.joints])
        top = SLIDING[name] if kind == "sliding" else HINGED[name] if kind == "hinged" else 180
        says = {"sliding": "a sliding joint with %d cm of travel." % top, "hinged": "a hinged joint with %d degrees of travel." % top,
                "turning": "a turning joint that can point at any angle."}[kind]
        self.joints[name] = {"kind": kind, "top": top, "says": says}
        return name

    def half(self, o):
        return self.objects[o]["half"]

    def claim(self, o, *slots):
        for s in slots:
            assert (s, o) not in self.used, (s, o)
            self.used.add((s, o))

    def free(self, o, *slots):
        return all((s, o) not in self.used for s in slots)

    # -- conditions
    def zone_atom(self, o):
        rng = self.rng
        wx, wy = rng.i(12, 26) / 100.0, rng.i(14, 30) / 100.0
        x0, y0 = rng.i(22, int(round(68 - wx * 100))) / 100.0, rng.i(-38, int(round(38 - wy * 100))) / 100.0
        self.claim(o, "pos")
        return InZone(o, self.half(o), (x0, round(x0 + wx, 2), y0, round(y0 + wy, 2)), self.zones.pop())

    def inside_atom(self, o, c=None):
        c = c or self.fixture(CONTAINER)
        self.claim(o, "pos")
        return Inside(o, self.half(o), c, self.fixtures[c]["dims"])

    def on_atom(self, o, s=None):
        s = s or self.fixture(SUPPORT)
        self.claim(o, "pos", "ori")
        return On(o, self.half(o), s, self.fixtures[s]["dims"])

    def anchor(self):
        """Something to measure from: a fixture already in the scene, or a new object that no condition moves."""
        if self.fixtures and self.rng.chance(0.4):
            return self.rng.pick(sorted(self.fixtures))
        p = self.movable()
        self.claim(p, "pos")
        return p

    def near_atom(self, o):
        p = self.anchor()
        self.claim(o, "pos")
        return Near(o, self.half(o), p, self.rng.i(8, 30) / 100.0, self.rng.chance(0.4))

    def side_atom(self, o):
        p = self.anchor()
        self.claim(o, "pos")
        return SideOf(o, self.half(o), p, self.rng.pick(sorted(SIDES)), self.rng.i(2, 15) / 100.0)

    def lift_atom(self, o):
        self.claim(o, "pos", "ori")
        return Lifted(o, self.half(o), self.rng.i(3, 20) / 100.0)

    def place_atom(self, o=None, kinds=("zone", "inside", "on", "near", "side", "lift")):
        o = o or self.movable()
        kinds = [k for k in kinds if k not in ("on", "lift") or self.free(o, "ori")]
        return getattr(self, self.rng.pick(kinds) + "_atom")(o)

    def tilt_atom(self, o=None, mode=None):
        o = o or self.movable("axis")
        self.claim(o, "ori")
        return Tilt(o, mode or self.rng.pick(["upright", "upright", "side", "inverted"]), self.rng.pick([10, 15, 20, 25, 30]))

    def faces_atom(self, o=None):
        o = o or self.movable("box")
        self.claim(o, "ori")
        return Faces(o, self.rng.pick(sorted(FACINGS)), self.rng.pick([10, 15, 20, 30, 45]))

    def aligned_atom(self, o=None):
        o = o or self.movable("box")
        p = self.movable("box")
        self.claim(o, "ori")
        self.claim(p, "ori")
        return Aligned(o, p, self.rng.pick([10, 15, 20, 30]))

    def turn_atom(self):
        return self.rng.pick([self.tilt_atom, self.tilt_atom, self.faces_atom, self.aligned_atom])()

    def joint_atom(self):
        rng = self.rng
        kind = rng.pick(["sliding", "hinged", "turning"])
        j = self.joint(kind)
        top = self.joints[j]["top"]
        if kind == "turning":
            return Joint(j, kind, "at", rng.pick([0, 45, 90, 135, 180, 180, -45, -90, -135]), 180, rng.pick([10, 15, 20]))
        if rng.chance(0.4):
            return Joint(j, kind, "closed", 1 if kind == "sliding" else 5, top)
        return Joint(j, kind, "open", rng.i(8, top - 6) if kind == "sliding" else rng.pick([30, 45, 60, 75, 90]), top)

    def grip_atom(self, o):
        assert not self.gripped
        self.gripped = True
        mode = self.rng.pick(["released", "released", "held", "clear"])
        return Grip(o, mode, self.rng.pick(["left", "right"]), self.rng.i(8, 25) / 100.0, [n for n in self.objects if n != o])

    def either_atom(self):
        rng, kind = self.rng, self.rng.pick(["two containers", "container or zone", "two zones", "either end", "two marks"])
        if kind == "either end":
            o = self.movable("axis")
            self.claim(o, "ori")
            th = rng.pick([10, 15, 20])
            return Either(Tilt(o, "upright", th), Tilt(o, "inverted", th))
        if kind == "two marks":
            j = self.joint("turning")
            a, tol = rng.pick([0, 45, 90, -45, -90]), rng.pick([10, 15, 20])
            return Either(Joint(j, "turning", "at", a, 180, tol), Joint(j, "turning", "at", int(wrap(a + 180)), 180, tol))
        o = self.movable()
        first = self.inside_atom(o) if kind != "two zones" else self.zone_atom(o)
        self.used.discard(("pos", o))
        second = self.inside_atom(o) if kind == "two containers" else self.zone_atom(o)
        return Either(first, second)

    def count_atom(self):
        rng = self.rng
        n, inner = rng.i(3, 5), rng.pick(["zone", "inside", "on", "near", "upright"])
        kind = rng.pick(sorted(CYL) if inner == "upright" else sorted(CYL) + sorted(BOX))
        names = [self.movable(kind=kind, colour=c) for c in rng.shuffle(COLOURS)[:n]]
        if inner == "upright":
            th = rng.pick([10, 15, 20, 25, 30])
            for o in names:
                self.claim(o, "ori")
            inners = [Tilt(o, "upright", th) for o in names]
        else:
            first = getattr(self, inner + "_atom")(names[0])
            inners = [first]
            for o in names[1:]:
                self.claim(o, "pos")
                twin = first.__class__.__new__(first.__class__)
                twin.__dict__.update(first.__dict__)
                twin.o = o
                inners.append(twin)
        op = rng.pick(["all", "none", "least", "exactly", "most"])
        m = rng.i(1, n - 1)
        return Count(inners, op, m, kind)

    # -- conditions of the transfer eval only
    def stacked_atom(self):
        rng = self.rng
        p = self.movable(kind=rng.pick(["book", "case", "brick", "block", "sponge", "cartridge"]))
        o = self.movable(kind=rng.pick(["mug", "can", "cup", "jar", "beaker", "block", "tube"]))
        x, y, _ = BOX[self.objects[p]["kind"]]
        self.claim(p, "pos", "ori")
        self.claim(o, "pos", "ori")
        return Stacked(o, self.half(o), p, self.half(p), max(2.0, math.floor(min(x, y) / 2)) / 100.0)

    def between_atom(self):
        o, a, c = self.movable(), self.movable(), self.movable()
        for n in (o, a, c):
            self.claim(n, "pos")
        return Between(o, self.half(o), a, c, self.rng.i(3, 10) / 100.0)

    def ordered_atom(self):
        names = [self.movable() for _ in range(3)]
        for n in names:
            self.claim(n, "pos")
        return Ordered(names, [self.half(n) for n in names], self.rng.pick(["left", "away"]), self.rng.i(4, 10) / 100.0)

    def band_atom(self):
        rng = self.rng
        kind = rng.pick(["sliding", "hinged"])
        j = self.joint(kind)
        top = self.joints[j]["top"]
        if kind == "sliding":
            lo = rng.i(3, top - 13)
            hi = rng.i(lo + 4, top - 5)
        else:
            lo = rng.pick([15, 20, 30, 40])
            hi = rng.pick([h for h in (45, 60, 75, 80) if lo + 20 <= h <= top - 15])
        return JointBand(j, kind, lo, hi, top)

    def hands_atom(self):
        assert not self.gripped
        self.gripped = True
        if not self.objects:
            self.movable()
        return Hands(self.rng.pick(["empty", "raised", "both"]), list(self.objects), self.rng.pick(["left", "right"]), self.rng.i(15, 35) / 100.0)

    def axis_atom(self):
        o = self.movable("axis")
        self.claim(o, "ori")
        return AxisPoints(o, self.rng.pick(sorted(FACINGS)), self.rng.pick([15, 20, 25, 30]))


def fam_place(b):
    return [b.place_atom(kinds=("zone", "near", "side", "lift")) for _ in range(b.rng.pick([1, 2, 2]))]


def fam_contain(b):
    o = b.movable()
    atoms = [b.place_atom(o, kinds=("inside", "on"))]
    r = b.rng.f(0, 1)
    if r < 0.3:
        atoms.append(b.place_atom(kinds=("inside", "on")))
    elif r < 0.55:
        atoms.append(b.grip_atom(o))
    elif r < 0.7:
        atoms.append(b.place_atom(kinds=("zone", "near", "side")))
    return atoms


def fam_orient(b):
    first = b.turn_atom()
    atoms, r = [first], b.rng.f(0, 1)
    if r < 0.4 and b.free(first.o, "pos"):
        atoms.append(b.place_atom(first.o, kinds=("zone", "inside", "near")))
    elif r < 0.7:
        atoms.append(b.turn_atom())
    return atoms


def fam_joint(b):
    atoms, r = [b.joint_atom()], b.rng.f(0, 1)
    if r < 0.45:
        atoms.append(b.joint_atom())
    if r > 0.3:
        o = b.movable()
        atoms.append(b.grip_atom(o))
    return atoms


def fam_count(b):
    atoms, r = [b.count_atom()], b.rng.f(0, 1)
    if r < 0.25:
        atoms.append(b.joint_atom())
    elif r < 0.45:
        atoms.append(b.turn_atom())
    return atoms


def fam_compound(b):
    rng = b.rng
    o = b.movable("axis")
    atoms = [b.either_atom() if rng.chance(0.5) else b.place_atom(o, kinds=("zone", "inside", "near", "side"))]
    if b.free(o, "ori"):
        atoms.append(b.tilt_atom(o))
    atoms.append(b.joint_atom())
    if rng.chance(0.6):
        atoms.append(b.grip_atom(o))
    if len(atoms) < 4 and rng.chance(0.5):
        atoms.append(b.place_atom(kinds=("on", "inside", "zone")))
    return atoms


def extras(b, n):
    """More conditions for a hard task, each on a part of the scene no other condition owns."""
    rng, out = b.rng, []
    for _ in range(n):
        kinds = ["turn", "place", "place"]
        if len(b.joints) < 3:
            kinds += ["joint", "joint"]
        if not b.gripped and b.objects:
            kinds += ["grip"]
        kind = rng.pick(kinds)
        if kind == "joint":
            out.append(b.joint_atom())
        elif kind == "grip":
            out.append(b.grip_atom(rng.pick(sorted(b.objects))))
        elif kind == "turn":
            out.append(b.turn_atom())
        else:
            roomy = len(b.fixtures) < 4
            out.append(b.place_atom(kinds=("zone", "inside", "on", "near", "side", "lift") if roomy else ("zone", "near", "side", "lift")))
    return out


FAMILIES = {"place": fam_place, "contain": fam_contain, "orient": fam_orient, "joint": fam_joint, "count": fam_count,
            "compound": fam_compound}


def novel(kind):
    """A transfer family: one condition of a kind no training task uses, sometimes with one familiar condition."""
    def build(b):
        atoms = [getattr(b, kind + "_atom")()]
        if b.rng.chance(0.5):
            atoms += extras(b, 1)
        return atoms
    return build


NOVEL = {"stack": novel("stacked"), "between": novel("between"), "order": novel("ordered"), "band": novel("band"),
         "hands": novel("hands"), "axis": novel("axis")}  # kept apart from FAMILIES: never trained on, never in the main eval

# The same conditions said another way, with lengths in millimetres or metres where the usual wording uses centimetres.
B_SIDES = {"further to the robot's left than": "seen from the robot, the centre of %s is %s or more to the left of the centre of `%s`",
           "further to the robot's right than": "seen from the robot, the centre of %s is %s or more to the right of the centre of `%s`",
           "farther from the robot than": "going away from the robot, the centre of %s is %s or more past the centre of `%s`",
           "closer to the robot than": "coming toward the robot, the centre of %s is %s or more past the centre of `%s`"}
B_COUNT = {"all": "all", "none": "none", "least": "%d or more", "exactly": "exactly %d", "most": "%d or fewer"}


def reworded(a, subj, u):
    """Condition `a` in the second wording. `u` is the unit lengths are given in: "mm" or "m"."""
    ln = lambda metres: "%s %s" % (num(metres * 1000) if u == "mm" else num(metres), u)
    if isinstance(a, Either):
        return "at least one of these two is true: first, %s; second, %s" % (reworded(a.a, "`%s`" % a.a.o, u), reworded(a.b, "`%s`" % a.b.o, u))
    if isinstance(a, Count):
        many = B_COUNT[a.op] % a.m if "%d" in B_COUNT[a.op] else B_COUNT[a.op]
        names = ", ".join("`%s`" % x.o for x in a.inners)
        return "the following is true of %s of the %d %ss (%s): %s" % (many, len(a.inners), a.noun, names, reworded(a.inners[0], "the " + a.noun, u))
    if isinstance(a, InZone):
        x0, x1, y0, y1 = a.zone
        return "%s sits in the %s, which means its centre has x between %s and %s and y between %s and %s" % (subj, a.zname, ln(x0), ln(x1), ln(y0), ln(y1))
    if isinstance(a, Inside):
        return ("%s has been put in `%s`: its centre is over `%s`'s inside floor, no lower than that floor and no higher than "
                "the top of the walls") % (subj, a.c, a.c)
    if isinstance(a, On):
        return ("%s sits on top of `%s`: its centre is above `%s`'s top face and the gap between its underside and that face "
                "is %s or less, either way (it has not been tipped)") % (subj, a.s, a.s, ln(0.01))
    if isinstance(a, Near):
        return "the horizontal distance between the centre of %s and the centre of `%s` is %s or %s" % (subj, a.p, ln(a.d), "more" if a.far else "less")
    if isinstance(a, SideOf):
        return B_SIDES[a.word] % (subj, ln(a.d), a.p)
    if isinstance(a, Lifted):
        return "%s is off the table: its bottom is %s or more above the table surface (it has not been tipped)" % (subj, ln(a.h))
    if isinstance(a, Tilt):
        return {"upright": "%s stands upright, its own z axis no more than %d degrees away from vertical",
                "side": "%s has been laid on its side, its own z axis no more than %d degrees above or below horizontal",
                "inverted": "%s has been turned upside down, its own z axis no more than %d degrees away from straight down"}[a.mode] % (subj, a.th)
    if isinstance(a, Faces):
        return "the front of %s points %s, give or take %d degrees in the table plane" % (subj, a.word, a.th)
    if isinstance(a, Aligned):
        return ("the front of %s lies along the same line as the front of `%s`, give or take %d degrees in the table plane; "
                "pointing the same way and pointing the opposite way both count") % (subj, a.p, a.th)
    if isinstance(a, Joint):
        if a.mode == "at":
            return "%s is set to its %d degree mark, give or take %d degrees" % (subj, a.v, a.tol)
        amount = ln(a.v / 100.0) if a.kind == "sliding" else "%d degrees" % a.v
        return ("%s is shut, which here means open by %s or less" if a.mode == "closed" else "%s has been opened by %s or more") % (subj, amount)
    if isinstance(a, Grip):
        if a.mode == "released":
            return "no gripper has hold of %s" % subj
        if a.mode == "held":
            return "the %s gripper has hold of %s" % (a.side, subj)
        return "both grippers have moved away from %s: neither gripper's position is closer than %s to its centre" % (subj, ln(a.d))
    raise TypeError(a)


def reworded_rule(atoms, u):
    lines = [reworded(a, "`%s`" % a.o, u) for a in atoms]
    if len(lines) == 1:
        return "Count the episode as a success only if this is true:\n- %s." % lines[0]
    return "Count the episode as a success only if every item below is true:\n" + "\n".join("(%s) %s." % ("abcdefghij"[i], t) for i, t in enumerate(lines))


def solution(atoms, swap=None):
    """Source of the reference function. `swap` = (index, expression) replaces one condition (for wrong variants)."""
    need, todo = set(), [h for a in atoms for h in a.helpers]
    while todo:
        h = todo.pop()
        if h not in need:
            need.add(h)
            todo += NEEDS[h]
    exprs = [swap[1] if swap and swap[0] == i else a.expr(ref) for i, a in enumerate(atoms)]
    body = "\n        and ".join("(%s)" % e for e in exprs)
    helpers = "".join(HELPERS[h] + "\n\n" for h in ORDER if h in need)
    return ('import math\n\n\n%sdef success(scene):\n    o, j, g = scene["objects"], scene["joints"], scene["grippers"]\n'
            "    return (\n        %s\n    )\n") % (helpers, body)


def base_state(b, rng):
    """A scene before any condition has been applied: fixtures near their spots, everything else scattered."""
    st = {"objects": {}, "joints": {}, "grippers": {}}
    for name, f in b.fixtures.items():
        st["objects"][name] = {}
        set_pos(st, name, f["spot"][0] + rng.f(-0.04, 0.04), f["spot"][1] + rng.f(-0.04, 0.04), f["z"])
        set_quat(st, name, q_yaw(rng.f(-70, 70) if f["turns"] else 0.0))
    for name, o in b.objects.items():
        st["objects"][name] = {}
        set_pos(st, name, rng.f(XR[0], XR[1]), rng.f(YR[0], YR[1]), o["half"])
        set_quat(st, name, q_yaw(rng.f(-180, 180)))
    for name, jt in b.joints.items():
        hi = jt["top"] / 100.0 if jt["kind"] == "sliding" else math.radians(jt["top"])
        st["joints"][name] = rad(rng.f(-180, 180)) if jt["kind"] == "turning" else round(rng.f(0, hi), 4)
    for side in ("left", "right"):
        st["grippers"][side] = {"pos": [round(rng.f(0.25, 0.65), 4), round(rng.f(-0.35, 0.35), 4), round(rng.f(0.12, 0.4), 4)], "holding": None}
    return st


def scene_for(b, atoms, rng, wants):
    order = sorted(range(len(atoms)), key=lambda i: atoms[i].phase)
    for _ in range(200):
        st = base_state(b, rng)
        for i in order:
            atoms[i].sample(rng, st, wants[i])
        if all(atoms[i].holds(st) == wants[i] for i in range(len(atoms))):
            return st
    raise RuntimeError("could not build a scene")


def make_task(family, seed, split="train", level="basic"):
    """`level`: "basic" is the family's own one to four conditions; "hard" adds two or three more from other families.
    `split`: "reworded" writes the rule in the second wording; a family from NOVEL leads with a condition training never uses."""
    rng = R(seed)
    b = Builder(rng)
    atoms = (FAMILIES.get(family) or NOVEL[family])(b)
    if level == "hard":
        atoms += extras(b, rng.i(2, 3))
    for _ in range(rng.i(1, 2)):  # objects the rule never mentions
        b.movable()
    if rng.chance(0.4) and len(b.joints) < 2:
        b.joint(rng.pick(["sliding", "hinged"]))
    n = len(atoms)
    plans = [[True] * n for _ in range(N_DONE)]
    for i in range(N_NOT_DONE):
        if i < n:  # every condition fails alone at least once
            off = {i}
        else:
            r = rng.f(0, 1)
            k = 1 if r < 0.6 or n == 1 else 2 if r < 0.9 or n == 2 else n
            off = set(rng.shuffle(range(n))[:k])
        plans.append([j not in off for j in range(n)])
    code = solution(atoms)
    glb = {}
    exec(code, glb)
    scenes = []
    for wants in rng.shuffle(plans):
        st = scene_for(b, atoms, rng, wants)
        label = bool(glb["success"](st))
        assert label == all(wants), (family, seed)
        scenes.append({"scene": st, "label": label})
    lines = ["- `%s`: %s" % (k, v["says"]) for k, v in list(b.fixtures.items()) + list(b.objects.items()) + list(b.joints.items())]
    if n == 1:
        rule = "The task is done when this holds:\n- %s." % atoms[0].text()
    else:
        rule = "The task is done when all of these hold:\n" + "\n".join("%d. %s." % (i + 1, a.text()) for i, a in enumerate(atoms))
    prompt = "%s\n\nIN THIS SCENE\n%s\n\nRULE\n%s\n\nWrite `success(scene)`." % (LAYOUT, "\n".join(lines), rule)
    if split == "reworded":
        rule = reworded_rule(atoms, ("mm", "m")[seed % 2])
        prompt = "%s\n\nIN THIS SCENE\n%s\n\nSUCCESS CRITERIA\n%s\n\nWrite `success(scene)`." % (LAYOUT, "\n".join(lines), rule)
    wrong = []
    for i, a in enumerate(atoms):
        for what, e in a.variants():
            bad = {}
            exec(solution(atoms, (i, e)), bad)
            caught = any(bool(bad["success"](r["scene"])) != r["label"] for r in scenes)
            wrong.append({"what": "condition %d %s" % (i + 1, what), "code": solution(atoms, (i, e)), "caught": caught})
    return {"id": "%s-%s-%s-%d" % (split, family, level, seed), "family": family, "level": level, "seed": seed, "split": split, "conditions": n,
            "kinds": [a.__class__.__name__ for a in atoms], "rule": rule, "prompt": prompt, "solution": code,
            "wrong": wrong, "sound": all(w["caught"] for w in wrong), "scenes": scenes}
