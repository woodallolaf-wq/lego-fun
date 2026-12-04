"""A small vintage roadster whose wheels really turn (stub axles in Technic pin-hole bricks).

Used when an idea asks for working wheels; the default car (car.py) is bigger and
better looking but its wheels are built from bricks and don't move."""
from __future__ import annotations

from .. import colors as C
from ..minifig import minifig_decor, pick_minifig
from ..parts import Geom, axle_length
from ..shape import Decor, Target, ld


def _pick(rows, n, key=None):
    """n parts from candidate rows [(part, color, qty)], from a single color if possible."""
    rows = sorted(rows, key=key) if key else list(rows)
    for p, c, q in rows:
        if q >= n:
            return [(p, c)] * n
    out = []
    for p, c, q in rows:
        out += [(p, c)] * min(q, n - len(out))
        if len(out) == n:
            return out
    return None


class CarKit:
    """The special parts one car needs, already taken out of the stock."""

    def __init__(self):
        self.bearings = []   # (part, color): Technic bricks 1x2 with a pin hole, one per wheel
        self.axles = []      # (part, color, length in studs)
        self.wheels = []     # per wheel: [(part, color, thickness LDU)] stacked outward
        self.head = []       # (host part, host color, lamp part, lamp color) x2
        self.tail = []
        self.grille = []     # (host part, host color, tile part, tile color)
        self.fender = None   # (part, color): curved slope 1 wide, 2 deep, 2 plates
        self.arches = 0
        self.hood = None     # (part, color, width, depth, edges)
        self.stacks = []     # (part, color): cones standing on the hood
        self.driver = None   # a minifigure from the set, at the wheel
        self.bumper = None   # (part, color): 1x2 plates, front and back
        self.body_rgb = None
        self.hood_rgb = None
        self.fender_rgb = None


def car_curves(stock):
    """Studless curved/low slopes 2 plates tall: [(part, color, qty, width, depth)]."""
    out = []
    for g, cs in stock.items.items():
        if g.shape != "slope" or g.h != 2:
            continue
        for c, ps in cs.items():
            for p, n in ps.items():
                if n > 0 and not stock.studs.get(p, True):
                    out.append((p, c, n, g.nx, g.nz))
    return out


def car_kit(stock, lib, cinfo, W):
    k = CarKit()
    rgb = lambda c: C.color_rgb(cinfo, c)
    trans = lambda c: cinfo.get(c, {}).get("trans", False)
    lum = lambda c: C.lum(rgb(c))
    name = lambda p: stock.names.get(p, "")

    # wheels: a stub axle turning in a Technic brick's pin hole, something round on its end
    bear = [r for r in stock.find("pinbrick") if " 1 x 2 " in name(r[0])]
    bearings = _pick(bear, 4, key=lambda r: (lum(r[1]), -r[2]))
    axles = [(p, c, n, axle_length(name(p))) for p, c, n in stock.find("axle")]
    axles = [r for r in axles if r[3] and r[3] >= 2]
    if not bearings or not axles:
        return None
    shortest = min(r[3] for r in axles)
    ax = _pick([r[:3] for r in axles if r[3] == shortest], 4) or _pick([r[:3] for r in axles], 4)
    rounds = stock.find("axlewheel")
    wheels = None
    w = _pick([r for r in rounds if name(r[0]).startswith("Brick")], 4)
    if w:
        wheels = [[(p, c, 24)] for p, c in w]
    else:
        for per in (3, 2):
            w = _pick([r for r in rounds if name(r[0]).startswith("Plate")], 4 * per, key=lambda r: (-r[2],))
            if w:
                wheels = [[(p, c, 8) for p, c in w[i * per:(i + 1) * per]] for i in range(4)]
                break
    if not ax or not wheels:
        return None
    k.bearings, k.wheels = bearings, wheels
    k.axles = [(p, c, axle_length(name(p))) for p, c in ax]
    for p, c in bearings + [(p, c) for p, c, _ in k.axles] + [(p, c) for wl in wheels for p, c, _ in wl]:
        stock.take_part(p, c)

    # lamps: a brick with a stud on its side, a round 1x1 clipped on the stud
    def lamps(score):
        return _pick(sorted(stock.find("light"), key=lambda r: (score(r[1]), -r[2])), 2)

    def hosts():
        return _pick(stock.find("snot1"), 2, key=lambda r: (lum(r[1]), -r[2]))

    def head_score(c):
        if trans(c):
            return 0 if lum(c) > 120 else 3
        gold = C.dist(rgb(c), (170, 127, 46)) < 0.2
        return 1 if gold or lum(c) > 200 else 2 if lum(c) > 140 else 4

    for slot, score, ok in ((k.head, head_score, lambda c: head_score(c) < 4),
                            (k.tail, lambda c: C.dist(rgb(c), (200, 20, 20)) - (0.05 if trans(c) else 0),
                             lambda c: C.dist(rgb(c), (200, 20, 20)) < 0.3)):
        lp, hp = lamps(score), hosts()
        if lp and hp and ok(lp[0][1]):
            for (h, hc), (l, lc) in zip(hp, lp):
                stock.take_part(h, hc)
                stock.take_part(l, lc)
                slot.append((h, hc, l, lc))

    # grille: 1x2 bricks with studs on the side, a grille tile on each (matching sets)
    for n in ((1, 2) if W > 6 else (1,))[::-1]:
        hs = _pick(stock.find("snot2"), n, key=lambda r: (lum(r[1]), -r[2]))
        ts = _pick(stock.find("grille"), n) or _pick(stock.find("tile12"), n)
        if hs and ts:
            for h, t in zip(hs, ts):
                stock.take_part(*h)
                stock.take_part(*t)
                k.grille.append((h[0], h[1], t[0], t[1]))
            break

    body = max(stock.volume_by_color().items(), key=lambda kv: kv[1], default=(None, 0))[0]
    k.body_rgb = rgb(body) if body is not None else None
    curves = car_curves(stock)
    # fender arches: two 2x1 curves back to back over each wheel
    fend = sorted((r for r in curves if r[3] == 1 and r[4] == 2), key=lambda r: (-(r[2] >= 8), -r[2]))
    if fend and fend[0][2] >= 4:
        p, c = fend[0][:2]
        k.fender, k.arches = (p, c), 4 if fend[0][2] >= 8 else 2
        k.fender_rgb = rgb(c)
        for _ in range(2 * k.arches):
            stock.take_part(p, c)
    # hood and tail: a row of curves across the full width, in one color
    best = None
    for p, c, n, w, d in curves:
        if W % w or (k.fender and (p, c) == k.fender and n < 2 * k.arches):
            continue
        have = stock.qty(p, c)
        edges = min(2, have // (W // w))
        if not edges:
            continue
        score = edges * 10 - d * 2 - (C.dist(rgb(c), k.body_rgb) * 6 if k.body_rgb else 0)
        if best is None or score > best[0]:
            best = (score, (p, c, w, d, edges))
    if best:
        k.hood = best[1]
        p, c, w, d, edges = k.hood
        k.hood_rgb = rgb(c)
        for _ in range(edges * (W // w)):
            stock.take_part(p, c)
    # bumpers: a row of 1x2 plates front and back, half under the body, in one (shiny) color
    g12 = Geom("plate", 2, 1, 1)
    need = 2 * (W - 2)
    options = [(c, sum(ps.values())) for c, ps in stock.items.get(g12, {}).items() if sum(ps.values()) >= need]
    if options:
        c = min(options, key=lambda o: (C.dist(rgb(o[0]), (170, 127, 46)) > 0.2,
                                        C.dist(rgb(o[0]), (160, 165, 169)) > 0.15, -o[1]))[0]
        part = max(stock.items[g12][c], key=lambda q: (stock.look.get(q, 0) == 0, stock.items[g12][c][q]))
        if sum(1 for q, n in stock.items[g12][c].items() for _ in range(n) if q == part) >= need:
            for _ in range(need):
                stock.take(g12, c, part=part)
            k.bumper = (part, c)
    # a minifigure from the set to drive it
    if W >= 6:
        fig = pick_minifig(stock)
        if fig:
            for p, c, q in fig["parts"]:
                for _ in range(q):
                    stock.take_part(p, c)
            k.driver = fig
    k.cinfo = cinfo
    k.stock = stock
    # engine intakes: shiny cones standing up through the hood
    cones = sorted(stock.find("cone"), key=lambda r: (C.dist(rgb(r[1]), (170, 127, 46)), -r[2]))
    if cones and C.dist(rgb(cones[0][1]), (170, 127, 46)) < 0.3:
        n = min(4 if W >= 6 else 2, sum(q for p, c, q in cones if (p, c) == cones[0][:2]))
        if n >= 2:
            k.stacks = [cones[0][:2]] * (n // 2 * 2)
            for p, c in k.stacks:
                stock.take_part(p, c)
    return k


def roadster(spec):
    s, rng = max(4, min(8, spec.size // 2 * 2 if spec.size <= 8 else 8)), spec.rng
    kit = car_kit(spec.stock, spec.lib, spec.cinfo, s)
    if kit is None:
        return None
    t = _roadster(s, rng, kit)
    t.title = "Roadster"
    t.blurb = "A vintage roadster with wheels that turn on Technic axles, fenders, lamps, a grille and seats."
    t.notes.append("The wheels turn: each rides on a short Technic axle in a pin-hole brick.")
    return t


def _roadster(s, rng, kit):
    """Front at z=0 (toward the viewer).  Layers: 0-1 chassis, 2-4 lower body (lamps, grille),
    5 floor and running boards, 6-8 upper body, 9 tiles; wheels hang outside x=0..W-1."""
    t = Target()
    W = s
    L = 2 * W + 2
    zf = 2 if W >= 6 else 1                  # front axle: the bearing bricks cover zf, zf+1
    zr = L - zf - 2                          # rear axle
    hood = max(3, round(L * 0.42))
    rear0 = hood + max(3, round(L * 0.28))  # rear deck starts here
    t.region("chassis", rgb=(5, 19, 29))
    t.region("bumper", rgb=(170, 127, 46), solid=True)
    t.region("body", rgb=kit.body_rgb, weight=2)
    t.region("fender", rgb=kit.fender_rgb or (88, 57, 39), solid=True)
    t.region("trim", rgb=kit.body_rgb, finish="tile")
    t.region("seats", rgb=(228, 205, 158))
    t.region("engine", rgb=(170, 127, 46))

    # chassis: two plate layers; bumpers stick out front and back on the upper one
    t.box(0, W, 0, 2, 0, L, "chassis")
    if kit.bumper:                              # half under the body, so they're clamped in
        for x in range(1, W - 1):
            t.fix(*kit.bumper, "plate", x, 1, -1, 1, 2, 1, "bumper", special=False)
            t.fix(*kit.bumper, "plate", x, 1, L - 1, 1, 2, 1, "bumper", special=False)
    # wheel bearings: Technic bricks in the side walls, the pin hole running across the car
    axles = [(0, zf), (W - 1, zf), (0, zr), (W - 1, zr)]
    for (x, z), (p, c) in zip(axles, kit.bearings):
        t.fix(p, c, "brick", x, 0, z, 1, 2, 3, "chassis", special=False)
    # lower body: headlights and grille in the front face, tail lights in the back
    t.box(0, W, 2, 5, 0, L, "body")
    for (hp, hc, lp, lc), x in zip(kit.head, (0, W - 1)):
        t.fix(hp, hc, "brick", x, 2, 0, 1, 1, 3, "body", face="-z")
        t.decor.append(Decor(lp, lc, "studs", ld(x + .5, 3.75, 0), out=(0, 0, -1), host=(x, 2, 0)))
    for (hp, hc, lp, lc), x in zip(kit.tail, (0, W - 1)):
        t.fix(hp, hc, "brick", x, 2, L - 1, 1, 1, 3, "body", face="+z")
        t.decor.append(Decor(lp, lc, "studs", ld(x + .5, 3.75, L), out=(0, 0, 1), host=(x, 2, L - 1)))
    nb = len(kit.grille)
    for i, (hp, hc, tp, tc) in enumerate(kit.grille):
        x = W // 2 - nb + 2 * i
        t.fix(hp, hc, "brick", x, 2, 0, 2, 1, 3, "body", face="-z")
        t.decor.append(Decor(tp, tc, "studs", ld(x + 1, 3.75, 0), out=(0, 0, -1), host=(x, 2, 0)))
    # floor and running boards: one plate layer reaching out over the wheels
    t.box(-1, W + 1, 5, 6, zf - 1, zr + 3, "fender")
    t.box(0, W, 5, 6, 0, L, "fender")
    # fender arches: two curved slopes back to back over each wheel
    if kit.fender:
        p, c = kit.fender
        spots = [(x, z) for z in (zf, zr) for x in (-1, W)][:kit.arches]
        for x, z in spots:
            t.fix(p, c, "slope", x, 6, z - 1, 1, 2, 2, "fender", face="-z", studs=False)
            t.fix(p, c, "slope", x, 6, z + 1, 1, 2, 2, "fender", face="+z", studs=False)
    # upper body: hood, an open cockpit with seats, rear deck
    t.box(0, W, 6, 9, 0, hood, "body")
    t.box(0, W, 6, 9, rear0, L, "body")
    for x in (0, W - 1):
        t.box(x, x + 1, 6, 9, hood, rear0, "body")
    t.box(1, W - 1, 6, 7, hood + 1, rear0, "seats")
    t.box(1, W - 1, 6, 9, rear0 - 1, rear0, "seats")   # seat backs
    # top: smooth tiles, a row of curved slopes on the front and back edges
    t.box(0, W, 9, 10, 0, hood, "trim")
    t.box(0, W, 9, 10, rear0, L, "trim")
    for x in (0, W - 1):
        t.box(x, x + 1, 9, 10, hood, rear0, "trim")
    d = 0
    if kit.hood:
        p, c, w, d, edges = kit.hood
        for z0, f in ((0, "-z"), (L - d, "+z"))[:edges]:
            t.clear(0, W, 8, 10, z0, z0 + d)
            for x in range(0, W, w):
                t.fix(p, c, "slope", x, 8, z0, w, d, 2, "trim", face=f, studs=False)
    # engine intakes: cones standing up through the hood
    if kit.stacks and hood - d >= 3:
        xs = [W // 2 - 1, W // 2]
        zc = d + 1
        for i, (p, c) in enumerate(kit.stacks):
            x, z = xs[i % 2], zc + i // 2
            t.clear(x, x + 1, 9, 10, z, z + 1)
            t.fix(p, c, "brick", x, 9, z, 1, 1, 3, "engine", studs=False)
    # the driver sits on the cushion, back against the seat back, on the left
    if kit.driver:
        # seated, the figure's lowest point is 53 LDU below its neck
        origin = (-2 * 20.0, -7 * 8.0 - 53, (rear0 - 1) * 20.0 - 10)
        t.decor += minifig_decor(kit.driver, kit.stock, kit.cinfo, origin, seated=True)
    # wheels and stub axles hang off the bearings (pin hole: 14 LDU above the brick's bottom)
    for (x, z), wl, (ap, ac, alen) in zip(axles, kit.wheels, kit.axles):
        side = -1 if x == 0 else 1           # grid direction out of the car
        face_x = 0 if side < 0 else W        # grid x of the bearing's outer face
        out = (-side * 1.0, 0.0, 0.0)        # the same direction in LDraw coords (X is mirrored)
        lift = 0.0
        for p, c, th in wl:
            t.decor.append(Decor(p, c, "attach", ld(face_x, 14 / 8, z + 1), out=out, along=(0, 1, 0),
                                 lift=lift, host=(x, 0, z), last=True))
            lift += th
        mid = lift - alen * 10               # axle centre, outside the bearing face (LDU)
        t.decor.append(Decor(ap, ac, "center", ld(face_x + side * mid / 20, 14 / 8, z + 1), out=out,
                             host=(x, 0, z), last=True))
    return t
