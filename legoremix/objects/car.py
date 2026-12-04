"""Cars.

The body is a voxel shape built around four brick-built wheels: tyre discs standing in
wheel wells, each with a hub on a side-stud brick.  Its top edges are rounded off with
whatever curved slopes the pile has in the body's colors, and it's dressed with lamps,
a grille, exhaust tips, a wing, headrest fairings and minifigure crew, all picked from
the pile.  The inside is solid, so it soaks up the colors the outside doesn't need.

Nothing has to move unless the idea asks for it ("wheels that turn"): then the car is
the small roadster in roadster.py, whose wheels ride on Technic axles.
"""
from __future__ import annotations

import copy
import math

from .. import colors as C
from ..minifig import minifig_decor, pick_minifig
from ..shape import Decor, Target, ld
from . import register

STYLES = {
    "sports": dict(title="Sports Car", length=2.3, ride=2, open=True, wing=True, stripe=True, humps=True,
                   wheel=1.0, blurb="A low, wide sports car: a curved nose, a long hood, an open cockpit "
                                    "with its crew, headrest fairings, a rear wing and racing stripes."),
    "muscle": dict(title="Muscle Car", length=2.4, ride=2, open=False, wing=False, stripe=True, humps=False,
                   wheel=1.05, scoop=True, blurb="A long-hooded muscle car with a hard top, a hood scoop, "
                                                 "racing stripes and fat wheels."),
    "offroad": dict(title="Off-Roader", length=2.0, ride=4, open=True, wing=False, stripe=False, humps=False,
                    wheel=1.3, rollbar=True, blurb="A high-riding off-roader with big wheels, an open cab, "
                                                   "a roll bar and its crew."),
    "pickup": dict(title="Pickup Truck", length=2.5, ride=3, open=False, wing=False, stripe=False, humps=False,
                   wheel=1.15, bed=True, blurb="A pickup truck with a cab, a load bed and big wheels."),
}
STYLE_WORDS = {
    "sports": ("sports", "sport", "supercar", "super car", "hypercar", "race", "racing", "racer", "race car",
               "racecar", "gt", "speedster", "roadster", "convertible", "cabrio", "spider", "fast", "cool"),
    "muscle": ("muscle", "hot rod", "hotrod", "american", "v8", "dragster", "coupe", "sedan", "classic",
               "police", "taxi", "cop"),
    "offroad": ("offroad", "off-road", "off road", "jeep", "buggy", "4x4", "suv", "rally", "monster",
                "dune", "safari", "explorer"),
    "pickup": ("pickup", "pick-up", "pick up", "truck", "ute", "van", "lorry"),
}

WHITE, WARM, RED = (255, 255, 255), (88, 57, 39), (200, 20, 20)
LAMP = (255, 236, 170)


class Kit:
    """Looks up special parts in the stock and takes the ones the car uses."""

    def __init__(self, stock, lib, cinfo):
        self.stock, self.lib, self.cinfo = stock, lib, cinfo or {}

    def rgb(self, c):
        return C.color_rgb(self.cinfo, c)

    def trans(self, c):
        return C.is_trans(self.cinfo, c)

    def metal(self, c):
        return C.is_metal(self.cinfo, c) or C.dist(self.rgb(c), C.SILVER) < 0.08

    def lum(self, c):
        return C.lum(self.rgb(c))

    def near(self, a, b, tol=0.12):
        return a == b or (a is not None and b is not None and C.dist(self.rgb(a), self.rgb(b)) < tol)

    def geo(self, part):
        if not self.lib:
            return None
        from .. import ldraw
        f = ldraw.resolve(self.lib, part)
        return self.lib.geo(f) if f and self.lib.has(f) else None

    def take(self, part, color, n=1):
        for _ in range(n):
            self.stock.take_part(part, color)

    def face_studs(self, part):
        """Studs on the part's -Z face (the side-stud bricks' business side)."""
        g = self.geo(part)
        return [s for s in g.studs if abs(s[4]) < 0.5 and s[5] < -0.9] if g else []

    def size(self, part):
        """(width along its studded face, height in plates, stud centre height above its bottom in plates)."""
        g = self.geo(part)
        studs = self.face_studs(part)
        if not g or not studs:
            return None
        w = round((g.body[3] - g.body[0]) / 20)
        h = round((g.body[4] - g.body[1]) / 8)
        off = (g.body[4] - sum(s[1] for s in studs) / len(studs)) / 8
        return w, h, off

    def neutral(self, c):
        r, g, b = self.rgb(c)
        return max(r, g, b) - min(r, g, b) < 30

    def snot(self, fams, n, score):
        """The best side-stud brick (part, color) with n left, from the given families."""
        rows = [r for f in fams for r in self.stock.find(f) if r[2] >= n and self.face_studs(r[0])]
        return min(rows, key=lambda r: (score(r[1]), -r[2]))[:2] if rows else None

    # ---- curved and sloped parts
    def pools(self, d, h):
        """{color: [[part, width, qty], ...]} of slope parts d deep and h tall."""
        out = {}
        for g, cs in self.stock.items.items():
            if g.shape == "slope" and g.nz == d and g.h == h:
                for color, ps in cs.items():
                    for part, n in ps.items():
                        if n > 0:
                            out.setdefault(color, []).append([part, g.nx, n])
        for rows in out.values():
            rows.sort(key=lambda r: (-r[1], -r[2]))
        return out

    def plan_row(self, segments, d, h):
        """Cover each segment (x0, x1, region, colors) with d-deep, h-tall slopes, one color per
        segment.  Returns [(x, width, part, color, region)] or None; takes nothing."""
        pools = self.pools(d, h)
        plan = []
        for x0, x1, region, colors in segments:
            done = False
            for color in colors:
                trial = copy.deepcopy(pools.get(color, []))
                left, x, got = x1 - x0, x0, []
                for r in trial:
                    while left >= r[1] and r[2] > 0:
                        got.append((x, r[1], r[0], color, region))
                        x += r[1]
                        left -= r[1]
                        r[2] -= 1
                if left == 0:
                    pools[color] = trial
                    plan += got
                    done = True
                    break
            if not done:
                return None
        return plan

    def place_row(self, t, plan, y, z0, d, h, face):
        """Put a planned row of slopes on a front (-z) or back (+z) edge."""
        for x, w, part, color, region in plan:
            self.take(part, color)
            t.fix(part, color, "slope", x, y, z0, w, d, h, region, face=face,
                  studs=self.stock.studs.get(part, False))


def wheel_cells(yc, zc, r):
    """(y, z) cells of a disc standing in the y-z plane: centre yc (plates), zc (studs), radius r (studs)."""
    out = set()
    for y in range(0, int(math.ceil(yc + r * 2.5)) + 1):
        for z in range(int(zc - r) - 1, int(zc + r) + 2):
            if ((y + 0.5 - yc) / 2.5) ** 2 + (z + 0.5 - zc) ** 2 <= r * r:
                out.add((y, z))
    return out


def pick_hub(kit, metal_hint=None, deep=False):
    """A side-stud brick for each of the 4 wheels and what goes on its studs:
    dict(host, color, w, h, off, cap, cap_color, mode, center, center_color) or None.
    mode 'rim': a round 2x2 over all the studs, sunk into a 2-wide tyre (deep=True), with a
    round 1x1 centre cap on it; 'lugs': a round 1x1 on every stud; 'cap': a round 2x2."""
    best = None
    for fam in ("snot4", "snot2", "snot_tall1", "snot1"):
        for part, color, n in kit.stock.find(fam):
            sz = kit.size(part) if n >= 4 else None
            if not sz:
                continue
            silver = kit.metal(color) or C.dist(kit.rgb(color), C.SILVER) < 0.12
            hint = 0 if metal_hint is None else C.dist(kit.rgb(color), metal_hint)
            score = hint * 3 - silver * 2 - (fam == "snot4") * 1.0 - kit.lum(color) / 255
            if best is None or score < best[0]:
                best = (score, part, color, sz)
    if not best:
        return None
    _, part, color, (w, h, off) = best
    hub = dict(host=part, color=color, w=w, h=h, off=off, cap=None, cap_color=None, mode=None,
               center=None, center_color=None)
    studs = len(kit.face_studs(part))
    shiny = lambda c: kit.metal(c) or (metal_hint is not None and C.dist(kit.rgb(c), metal_hint) < 0.15)
    lugs = [r for r in kit.stock.find("round11") if r[2] >= 4 * studs]
    lugs.sort(key=lambda r: (not shiny(r[1]), kit.near(r[1], color), -r[2]))
    caps = [r for r in kit.stock.find("round22") if r[2] >= 4]
    caps.sort(key=lambda r: (not (shiny(r[1]) or kit.near(r[1], color) or kit.lum(r[1]) > 140),
                             not kit.stock.names.get(r[0], "").startswith("Brick"), -r[2]))
    if deep and caps and w == 2 and studs == 4:
        hub.update(cap=caps[0][0], cap_color=caps[0][1], mode="rim")
        centers = [r for r in kit.stock.find("round11") if r[2] >= 4 and r[1] != caps[0][1]]
        centers.sort(key=lambda r: (not shiny(r[1]), -r[2]))
        if centers:
            hub.update(center=centers[0][0], center_color=centers[0][1])
        return hub
    if lugs and shiny(lugs[0][1]) and studs >= 2:
        hub.update(cap=lugs[0][0], cap_color=lugs[0][1], mode="lugs")
    elif caps and w >= 2:
        hub.update(cap=caps[0][0], cap_color=caps[0][1], mode="cap")
    elif lugs:
        hub.update(cap=lugs[0][0], cap_color=lugs[0][1], mode="lugs")
    return hub


def pick_lamp(kit, want, n=2, host_color=None):
    """n x (host, host color, lamp, lamp color) for a lamp near `want`, or a side-stud brick
    that's that color itself (lamp None).  host_color: the body color the host should blend into.
    A lamp on a host that matches the body is best; then a brick that is itself the lamp's color
    (a red tail-light bar); a lamp on an odd-colored host is the last resort."""
    def host_score(c):
        return (0 if host_color is not None and kit.near(c, host_color) else 1, not kit.neutral(c), kit.lum(c) > 70)
    lamps = sorted(((C.dist(kit.rgb(c), want) - (0.12 if kit.trans(c) else 0), p, c, q)
                    for p, c, q in kit.stock.find("light") if q >= n), key=lambda r: (r[0], -r[3]))
    host = None
    if lamps and lamps[0][0] < 0.3:
        host = kit.snot(("snot1", "snot_tall1"), n, host_score)
        if host and host_color is not None and kit.near(host[1], host_color):
            return [(host[0], host[1], lamps[0][1], lamps[0][2])] * n
    # a side-stud brick in the lamp's color: its studs are the lamp (slim bars first)
    for fams in (("snot2",), ("snot4", "snot1", "snot_tall1")):
        own = kit.snot(fams, n, lambda c: C.dist(kit.rgb(c), want))
        if own and C.dist(kit.rgb(own[1]), want) < 0.2:
            return [(own[0], own[1], None, None)] * n
    if host:
        return [(host[0], host[1], lamps[0][1], lamps[0][2])] * n
    return []


@register("car", "Car", "A car built around brick-built wheels.",
          words=("car", "cars", "auto", "automobile", "vehicle", "roadster", "speedster", "supercar", "hypercar",
                 "racecar", "race car", "racer", "sports car", "sportscar", "coupe", "convertible", "cabrio",
                 "muscle car", "hot rod", "hotrod", "sedan", "hatchback", "jeep", "buggy", "suv", "pickup",
                 "pick-up", "truck", "taxi", "limo", "limousine", "dragster", "f1", "formula 1", "gt", "van"),
          sizes=range(6, 21, 2), styles=STYLE_WORDS)
def car(spec):
    req = spec.request
    style = req.style if req and req.style in STYLES else "sports"
    if req and "wheels" in req.functional:
        from .roadster import roadster
        return roadster(spec)
    S = STYLES[style]
    feats = req.features if req else set()
    without = req.without if req else set()
    bound = req.bound if req else {}
    asked = req.colors if req else []
    want = lambda f, default: (f in feats or default) and f not in without
    W = spec.size
    kit = Kit(spec.stock, spec.lib, spec.cinfo)
    t = Target()
    t.title, t.blurb = S["title"], S["blurb"]

    # ---- wheels: the hub's stud centre has to land on the tyre's centre
    tw = 2 if W >= 10 else 1
    hub = pick_hub(kit, bound.get("wheels"), deep=tw >= 2)
    off = hub["off"] if hub else 1.5
    radii = [(k + off) / 2.5 for k in range(1, 16)]
    Rw = min(radii, key=lambda r: abs(r - W * 0.19 * S["wheel"]))
    yc = Rw * 2.5
    L = int(round(W * S["length"] / 2)) * 2
    zf = max(int(math.ceil(Rw + 0.5)), int(round(L * 0.18)))
    zr = L - max(int(math.ceil(Rw + 0.5)), int(round(L * 0.2)))
    if hub and hub["w"] % 2:
        zf, zr = zf + 0.5, zr + 0.5
    ride = min(max(1, round(S["ride"] * W / 12)), int(yc) - 1)
    well_r = Rw + 0.45
    well_top = max(y for y, z in wheel_cells(yc, zf, well_r))
    T = max(well_top + 2, ride + 8)          # body top: a plate of fender over each well

    # ---- regions; colors are chosen once the shape is known
    t.region("body", rgb=bound.get("body") or (asked[0][1] if asked else None), force=bool(asked), weight=3)
    t.region("stripe", rgb=bound.get("stripes") or (asked[1][1] if len(asked) > 1 else WHITE),
             force="stripes" in bound or len(asked) > 1, contrast="body")
    t.region("tyre", rgb=C.BLACK, solid=True, weight=2)
    t.region("interior", rgb=bound.get("interior") or WARM, force="interior" in bound)
    t.region("glass", rgb=C.BLACK)

    # ---- the body: a solid block from the ride height up, then wheel wells and tyres
    t.box(0, W, ride, T, 0, L, "body")
    t.box(1, W - 1, ride, ride + 1, -1, 0, "body")          # front splitter
    wheels = []
    for zc in (zf, zr):
        for side in (-1, 1):
            cols = list(range(0, tw)) if side < 0 else list(range(W - tw, W))
            for x in cols:
                for (y, z) in wheel_cells(yc, zc, well_r):
                    t.cells.pop((x, y, z), None)
                for (y, z) in wheel_cells(yc, zc, Rw):
                    t.cells[(x, y, z)] = "tyre"
            wheels.append((side, zc, cols))

    # ---- fenders: the body swells over each wheel, more at the back (muscular haunches)
    fender_cells = set()
    if S.get("fenders", True) and tw >= 2 and "fenders" not in without:
        for side, zc, cols in wheels:
            bh = 2 if zc == zf else 3
            xs = range(0, tw + 1) if side < 0 else range(W - tw - 1, W)
            for x in xs:
                for z in range(int(math.floor(zc - Rw - 0.5)), int(math.ceil(zc + Rw + 0.5))):
                    if (x, T - 1, z) in t.cells:
                        for y in range(T, T + bh):
                            t.cells[(x, y, z)] = "body"
                            fender_cells.add((x, y, z))

    # ---- cockpit or cabin
    sides = 2 if W >= 10 else 1
    cx0, cx1 = sides, W - sides
    hump_d = 6 if L >= 24 else 4
    clen = 5 if W <= 12 else 6
    zc1 = L - max(7, hump_d + 2) if S["open"] else int(round(L * 0.62))
    zc0 = zc1 - clen
    seat_w = 3 if cx1 - cx0 >= 6 else max(1, (cx1 - cx0) // 2)
    seats = [cx0, cx1 - seat_w] if cx1 - cx0 >= 2 * seat_w else [cx0]
    seat_top = T - 3
    if S["open"]:
        t.clear(cx0, cx1, seat_top, T + 12, zc0, zc1)
        t.box(cx0, cx1, seat_top - 1, seat_top, zc0, zc1, "interior")        # floor and seat cushions
        for sx in seats:
            t.box(sx, sx + seat_w, seat_top, T, zc1 - 1, zc1, "interior")    # seat backs
        if len(seats) == 2 and seats[1] - seats[0] - seat_w >= 1:
            t.box(seats[0] + seat_w, seats[1], seat_top, seat_top + 1, zc0 + 1, zc1 - 1, "interior")
    else:
        roof = T + 6
        zc0 = int(round(L * 0.38))
        zc1 = zc0 + max(6, int(round(L * 0.28)))
        if S.get("bed"):
            zc0, zc1 = int(round(L * 0.3)), int(round(L * 0.3)) + max(5, int(round(L * 0.2)))
        t.box(1, W - 1, T, roof, zc0, zc1, "glass")
        t.box(2, W - 2, T, roof, zc0 + 1, zc1 - 1, "interior")              # hidden: holds the roof up
        for x in (1, W - 2):
            for z in (zc0, zc1 - 1):
                t.box(x, x + 1, T, roof, z, z + 1, "body")                   # pillars
        t.box(1, W - 1, roof, roof + 1, zc0, zc1, "body")
    if S.get("bed"):
        t.clear(cx0, cx1, ride + 4, T, zc1 + 1, L - 1)

    # ---- colors, now that the shape is known
    prefs = spec.choose_colors(t) if spec.choose_colors else {}
    t.prefs = prefs
    first = lambda r: (prefs.get(r) or [None])[0]
    body_c, stripe_c, inner_c = first("body"), first("stripe"), first("interior")
    near = lambda r, c: [x for x in prefs.get(r, []) if kit.near(x, c)] or ([c] if c is not None else [])
    body_ok, stripe_ok = near("body", body_c), near("stripe", stripe_c)
    stripes = want("stripes", S["stripe"]) and stripe_c is not None and not kit.near(stripe_c, body_c)

    # ---- nose and tail: rows of curved slopes rounding off the top edges
    def edge_row(allow_stripe):
        """Best row of slopes for one edge: (plan, d, h, stripe width) or None."""
        options = []
        for (d, h) in ((2, 2), (2, 3), (1, 2), (3, 3), (4, 3)):
            if d > L // 4 or h >= T - ride - 2:
                continue
            if allow_stripe and stripes:
                for sw in sorted({w for w in (2, 3, 4, 6) if w <= W - 4 and (W - w) % 2 == 0},
                                 key=lambda w: abs(w - W / 3)):
                    a, b = (W - sw) // 2, (W + sw) // 2
                    plan = kit.plan_row([(0, a, "body", body_ok), (a, b, "stripe", stripe_ok),
                                         (b, W, "body", body_ok)], d, h)
                    if plan:
                        options.append((0, plan, d, h, sw))
                        break
            plan = kit.plan_row([(0, W, "body", body_ok)], d, h)
            if plan:
                options.append((1, plan, d, h, 0))
        return min(options, key=lambda o: o[0])[1:] if options else None

    nose = edge_row(True)
    sw = 0
    if nose:
        plan, d, h, sw = nose
        t.clear(0, W, T - h, T, 0, d)
        kit.place_row(t, plan, T - h, 0, d, h, "-z")
    if stripes and not sw:
        sw = min((w for w in (2, 4, 6) if (W - w) % 2 == 0), key=lambda w: abs(w - W / 3))
    sx0, sx1 = (W - sw) // 2, (W + sw) // 2
    tail = None if S.get("bed") else edge_row(bool(sw))
    if tail and tail[3] not in (0, sw):
        tail = None
    if tail:
        plan, d, h, _ = tail
        t.clear(0, W, T - h, T, L - d, L)
        kit.place_row(t, plan, T - h, L - d, d, h, "+z")
    stripe_top = T
    if sw:
        # a raised band of the stripe color on top of the body (a full-width body top below it
        # can use big plates); it starts behind the nose's curves
        z_from = nose[1] if nose else 0
        for z in range(z_from, L - (tail[1] if tail else 0)):
            for x in range(sx0, sx1):
                if t.cells.get((x, T - 1, z)) == "body" and (x, T, z) not in t.cells:
                    t.cells[(x, T, z)] = "stripe"
        if not S["open"]:
            for z in range(zc0, zc1):
                for x in range(sx0, sx1):
                    if t.cells.get((x, T + 6, z)) == "body":
                        t.cells[(x, T + 7, z)] = "stripe"

    # ---- wheels: a hub on a side-stud brick in each tyre; a rim sinks into the tyre's outer column
    if hub:
        y_h = int(round(yc - hub["off"]))
        rim_h = 0
        if hub["mode"] == "rim":
            g = kit.geo(hub["cap"])
            rim_h = (g.body[4] - g.body[1]) if g else 24
        for side, zc, cols in wheels:
            if kit.stock.qty(hub["host"], hub["color"]) < 1:
                break
            outer = cols[0] if side < 0 else cols[-1]
            x = outer
            if hub["mode"] == "rim":
                x = cols[1] if side < 0 else cols[-2]
            z0 = int(round(zc - hub["w"] / 2))
            kit.take(hub["host"], hub["color"])
            t.fix(hub["host"], hub["color"], "brick", x, y_h, z0, 1, hub["w"], hub["h"], "tyre",
                  face="-x" if side < 0 else "+x")
            if not hub["cap"]:
                continue
            nstuds = len(kit.face_studs(hub["host"])) if hub["mode"] == "lugs" else 1
            if kit.stock.qty(hub["cap"], hub["cap_color"]) < nstuds:
                continue
            kit.take(hub["cap"], hub["cap_color"], nstuds)
            out = (-side * 1.0, 0, 0)
            face = x + (0 if side < 0 else 1)           # grid x of the host's studded face
            t.decor.append(Decor(hub["cap"], hub["cap_color"], "allstuds" if hub["mode"] == "lugs" else "studs",
                                 ld(face, yc, zc), out=out, host=(x, y_h, z0), last=True))
            if hub["mode"] == "rim":
                t.clear(outer, outer + 1, y_h, y_h + hub["h"], z0, z0 + hub["w"])   # the rim sits here
                if hub["center"] and kit.stock.qty(hub["center"], hub["center_color"]) >= 1:
                    kit.take(hub["center"], hub["center_color"])
                    top = ld(face, yc, zc)
                    top = (top[0] + out[0] * rim_h, top[1], top[2])
                    t.decor.append(Decor(hub["center"], hub["center_color"], "attach", top, out=out,
                                         along=(0, 0, 1), host=(x, y_h, z0), last=True))
    t.notes.append("The wheels are built from bricks and don't turn. Ask for \"wheels that turn\" "
                   "to get a smaller car with wheels on axles.")

    # ---- front: headlights at the corners, a grille in the middle
    band = max(ride + 2, T - (nose[2] if nose else 0) - 3)       # bottom of a 3-plate band under the nose
    grille_n = 2 if W >= 10 else 1
    host = kit.snot(("snot2",), grille_n, lambda c: (not kit.near(c, body_c, 0.25), kit.lum(c)))
    tiles = None
    if host:
        tiles = [r for r in kit.stock.find("grille") + kit.stock.find("tile12") if r[2] >= grille_n]
        tiles.sort(key=lambda r: (not kit.stock.names[r[0]].startswith("Tile Special 1 x 2 Grille"),
                                  abs(kit.lum(r[1]) - kit.lum(host[1])) > 90, -r[2]))
    if host and tiles and W >= 6:
        x = W // 2 - grille_n
        for _ in range(grille_n):
            kit.take(*host)
            kit.take(*tiles[0][:2])
            t.fix(host[0], host[1], "brick", x, band, 0, 2, 1, 3, "body", face="-z")
            t.decor.append(Decor(tiles[0][0], tiles[0][1], "studs", ld(x + 1, band + 1.5, 0), out=(0, 0, -1),
                                 host=(x, band, 0)))
            x += 2
    lx = (1, W - 2) if W >= 8 else (0, W - 1)
    heads = pick_lamp(kit, bound.get("lights") or LAMP, 2, body_c)
    for (hp, hc, lp, lc), x in zip(heads, lx):
        sz = kit.size(hp)
        lg = kit.geo(lp) if lp else None
        deep = lg is not None and (lg.body[4] - lg.body[1]) >= 16       # a long lamp sits in a recess
        z = 1 if deep else 0
        if deep:
            t.clear(x, x + sz[0], band, band + sz[1], 0, 1)
        kit.take(hp, hc)
        t.fix(hp, hc, "brick", x, band, z, sz[0], 1, sz[1], "body", face="-z")
        if lp:
            kit.take(lp, lc)
            t.decor.append(Decor(lp, lc, "studs", ld(x + .5, band + 1.5, z), out=(0, 0, -1), host=(x, band, z)))

    # ---- back: tail lights at the corners, exhaust tips low in the middle
    tband = max(ride + 2, T - (tail[2] if tail else 0) - 3)
    tails = pick_lamp(kit, RED, 2, body_c)
    for (hp, hc, lp, lc), x in zip(tails, (1, W - 2) if W >= 8 else (0, W - 1)):
        sz = kit.size(hp)
        xx = x if x < W // 2 else x - sz[0] + 1
        kit.take(hp, hc)
        t.fix(hp, hc, "brick", xx, tband, L - 1, sz[0], 1, sz[1], "body", face="+z")
        if lp:
            kit.take(lp, lc)
            t.decor.append(Decor(lp, lc, "studs", ld(xx + .5, tband + 1.5, L), out=(0, 0, 1),
                                 host=(xx, tband, L - 1)))
    if want("exhaust", True):
        tips = sorted((r for r in kit.stock.find("round11")), key=lambda r: (not kit.metal(r[1]), -r[2]))
        host = kit.snot(("snot2", "snot4"), 2 if W >= 10 else 1,
                        lambda c: (not kit.near(c, body_c, 0.2), not kit.neutral(c), kit.lum(c)))
        if tips and host:
            sz = kit.size(host[0])
            n = len(kit.face_studs(host[0]))
            count = 2 if W >= 10 and kit.stock.qty(*host) >= 2 and tips[0][2] >= 2 * n else 1
            if tips[0][2] >= n * count and sz[1] <= tband - ride:
                xs = [W // 2 - sz[0] - 1, W // 2 + 1] if count == 2 else [W // 2 - sz[0] // 2]
                for x in xs:
                    kit.take(*host)
                    kit.take(tips[0][0], tips[0][1], n)
                    t.fix(host[0], host[1], "brick", x, ride, L - 1, sz[0], 1, sz[1], "body", face="+z")
                    t.decor.append(Decor(tips[0][0], tips[0][1], "allstuds", ld(x + sz[0] / 2, ride + 1, L),
                                         out=(0, 0, 1), host=(x, ride, L - 1), last=True))

    # ---- headrest fairings behind the seats: long curves sloping down toward the tail
    if S["open"] and want("humps", S.get("humps")):
        for d in (hump_d, 4, 3):
            pools = kit.pools(d, 3)
            colors = sorted(pools, key=lambda c: (not kit.near(c, inner_c), not kit.near(c, body_c),
                                                 -sum(r[1] * r[2] for r in pools[c])))
            spots = [sx + (seat_w - 2) // 2 for sx in seats]
            plan = kit.plan_row([(s, s + 2, "interior", colors) for s in spots], d, 3) if seat_w >= 2 else None
            if plan and zc1 + d <= L - 1:
                for x, w, part, color, region in plan:
                    kit.take(part, color)
                    t.fix(part, color, "slope", x, T, zc1, w, d, 3, region, face="+z",
                          studs=kit.stock.studs.get(part, False))
                break

    # ---- rear wing on two posts (clear of the fairings)
    if want("wing", S["wing"]):
        pz = L - 3
        wy = T + 5
        posts = (1, W - 2) if W >= 8 else (0, W - 1)
        if not any((x, T, pz) in t.cells and (x, T, pz) not in fender_cells for x in posts):
            for x in posts:
                base = T + sum(1 for y in range(T, T + 4) if (x, y, pz) in fender_cells)
                t.box(x, x + 1, base, wy, pz, pz + 1, "body")
            # the wing in the stripe color: a bold contrast, and it spares the body color.
            # Its lower layer is one long plate across both posts, so it never depends on the
            # filler bridging the gap; the filler tops it with a second layer.
            wreg = "stripe" if sw else "body"
            wing_c = stripe_c if sw else body_c
            span = posts[1] - posts[0] + 1
            boards = [(g, c) for (g, c), n in kit.stock.count.items()
                      if n > 0 and g.shape == "plate" and g.h == 1 and span <= g.nx <= W and 2 <= g.nz <= 3
                      and wing_c is not None and kit.near(c, wing_c)]
            if boards:
                g, c = max(boards, key=lambda r: (r[0].nx, r[0].nz, r[1] == wing_c))
                part = min(kit.stock.items[g][c], key=lambda q: (kit.stock.look.get(q, 0), q))
                kit.take(part, c)
                x0, z0 = (W - g.nx) // 2, pz - 1
                t.fix(part, c, "plate", x0, wy, z0, g.nx, g.nz, 1, wreg, special=False)
                t.box(0, W, wy + 1, wy + 2, z0, z0 + g.nz, wreg)
            else:
                t.box(0, W, wy, wy + 2, pz - 1, pz + 2, wreg)

    # ---- style extras
    if S.get("scoop"):
        sz0 = max(3, zc0 // 2 - 2)
        t.box(W // 2 - 2, W // 2 + 2, T, T + 2, sz0, sz0 + 4, "body")
        if sw:   # the stripe runs up and over the scoop
            for x in range(max(sx0, W // 2 - 2), min(sx1, W // 2 + 2)):
                for z in range(sz0, sz0 + 4):
                    t.cells[(x, T + 2, z)] = "stripe"
        t.box(W // 2 - 1, W // 2 + 1, T + 1, T + 2, sz0, sz0 + 1, "glass")
    if S.get("rollbar") and S["open"]:
        for x in (cx0, cx1 - 1):
            t.box(x, x + 1, T, T + 9, zc1, zc1 + 1, "glass")
        t.box(cx0, cx1, T + 9, T + 10, zc1, zc1 + 1, "glass")

    # ---- crew: a driver (and a passenger) from the set's minifigures, and a steering wheel
    if S["open"] and "driver" not in without:
        zt = (zc1 - 1) * 20 - 10
        for i, sx in enumerate(seats[:1] if "passenger" in without else seats):
            fig = pick_minifig(kit.stock)
            if not fig:
                break
            for p, c, q in fig["parts"]:
                kit.take(p, c, q)
            xm = sx + seat_w / 2
            origin = (-xm * 20.0, -seat_top * 8.0 - 53, zt)
            t.decor += minifig_decor(fig, kit.stock, spec.cinfo, origin, seated=True)
            if i == 0:
                wheel = [r for r in kit.stock.find("steering") if r[2] >= 1]
                if wheel:
                    p, c = wheel[0][:2]
                    kit.take(p, c)
                    a = math.radians(-60)
                    rot = (1, 0, 0, 0, math.cos(a), -math.sin(a), 0, math.sin(a), math.cos(a))
                    t.decor.append(Decor(p, c, "box", (-xm * 20.0, origin[1] + 20, zt - 38), rot=rot, last=True))
    return t
