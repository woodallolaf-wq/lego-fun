"""The original blueprints: buildings, a tree, a starfighter, a robot and a mosaic."""
from __future__ import annotations

import math

from ..parts import B
from ..shape import Target, disc, ring, outline
from . import register

@register("house", "Cottage", "A little house with a door, windows and a pitched roof.",
          words=("house", "home", "cottage", "cabin", "hut", "building", "bungalow", "farmhouse", "shack", "villa"),
          sizes=range(5, 33))
def house(spec):
    s, rng = spec.size, spec.rng
    t = Target()
    W = s
    D = max(4, int(round(s * rng.uniform(0.55, 0.8) / 2)) * 2)
    Hc = max(2, min(6, round(W / 3.2)))
    t.region("base", rgb=(75, 151, 74))
    t.region("walls", weight=2)
    t.region("roof", rgb=(160, 40, 30))
    t.region("trim", rgb=(255, 255, 255))
    t.box(-1, W + 1, 0, 2, -2, D + 1, "base")
    y0 = 2
    for c in range(Hc):
        reg = "trim" if c == Hc - 1 and Hc >= 3 else "walls"
        y = y0 + c * B
        t.box(0, W, y, y + B, 0, 1, reg)
        t.box(0, W, y, y + B, D - 1, D, reg)
        t.box(0, 1, y, y + B, 0, D, reg)
        t.box(W - 1, W, y, y + B, 0, D, reg)
    door_x = W // 2 - 1
    t.clear(door_x, door_x + 2, y0, y0 + 2 * B, 0, 1)
    if Hc >= 3:
        wy = y0 + B
        if W >= 9:
            for wx in (2, W - 4):
                t.clear(wx, wx + 2, wy, wy + B, 0, 1)
                t.clear(wx, wx + 2, wy, wy + B, D - 1, D)
        if D >= 6:
            t.clear(0, 1, wy, wy + B, D // 2 - 1, D // 2 + 1)
            t.clear(W - 1, W, wy, wy + B, D // 2 - 1, D // 2 + 1)
    yr = y0 + Hc * B
    k = 0
    while True:
        zf, zb = -1 + k, D - k
        y = yr + k * B
        if zb - zf + 1 <= 2:
            t.box(0, W, y, y + B, zf, zf + 2, "roof")
            for x in range(W):
                t.ridges[(x, y, zf)] = "x"
            break
        t.box(0, W, y, y + B, zf, zf + 2, "roof")
        t.box(0, W, y, y + B, zb - 1, zb + 1, "roof")
        for x in range(W):
            t.slope(x, y, zf, "-z")
            t.slope(x, y, zb, "+z")
        if zb - 2 >= zf + 2:
            t.box(0, 1, y, y + B, zf + 2, zb - 1, "walls")
            t.box(W - 1, W, y, y + B, zf + 2, zb - 1, "walls")
        k += 1
    return t


@register("tower", "Castle Tower", "A round keep with arrow slits, a gate and battlements.",
          words=("tower", "castle", "keep", "fort", "fortress", "turret", "citadel"),
          sizes=range(5, 25))
def tower(spec):
    s, rng = spec.size, spec.rng
    t = Target()
    r = s / 2
    cx = cz = r
    H = max(3, round(s * rng.uniform(1.0, 1.5)))
    cone = rng.random() < 0.4
    t.region("base", rgb=(75, 151, 74))
    t.region("walls", rgb=(160, 165, 169), weight=2)
    t.region("top", rgb=(108, 110, 104))
    t.region("roof", rgb=(0, 85, 191))
    t.column(disc(cx, cz, r + 1.5), 0, 2, "base")
    y0 = 2
    t.column(outline(disc(cx, cz, r)), y0, y0 + H * B, "walls")
    gx = int(cx) - 1
    t.clear(gx, gx + 2, y0, y0 + 2 * B, -2, int(cz))
    for c in range(3, H - 1, 3):
        y = y0 + c * B
        t.clear(int(cx), int(cx) + 1, y, y + B, -2, int(cz))
        t.clear(int(cx), int(cx) + 1, y, y + B, int(cz), s + 2)
        t.clear(-2, int(cx), y, y + B, int(cz), int(cz) + 1)
        t.clear(int(cx), s + 2, y, y + B, int(cz), int(cz) + 1)
    yt = y0 + H * B
    if cone:
        t.subtitle = "with a pointed roof"
        rr, y = r + 0.8, yt
        while rr > 0.6:
            t.column(disc(cx, cz, rr), y, y + B, "roof")
            rr -= 1.0
            y += B
    else:
        t.column(disc(cx, cz, r + 1) - disc(cx, cz, r - 2), yt, yt + B, "top")
        edge = outline(disc(cx, cz, r + 1))
        nseg = max(6, int(2 * math.pi * (r + 1) / 2))
        merlons = {(x, z) for (x, z) in edge
                   if int((math.atan2(z + 0.5 - cz, x + 0.5 - cx) + math.pi) / (2 * math.pi) * nseg) % 2 == 0}
        t.column(merlons, yt + B, yt + 2 * B, "top")
    return t


@register("lighthouse", "Lighthouse", "A striped, tapering lighthouse on a rocky island.",
          words=("lighthouse", "light house", "beacon"),
          sizes=range(5, 21))
def lighthouse(spec):
    s, rng = spec.size, spec.rng
    t = Target()
    r0 = s / 2
    cx = cz = r0
    H = max(4, round(s * rng.uniform(1.4, 1.9)))
    band = rng.choice((1, 2))
    t.region("rock", rgb=(108, 110, 104))
    t.region("stripe_a", rgb=(201, 26, 9), weight=1.5)
    t.region("stripe_b", rgb=(255, 255, 255), weight=1.5)
    t.region("deck", rgb=(5, 19, 29))
    t.region("lamp", rgb=(242, 205, 55), trans=True)
    t.region("cap", rgb=(201, 26, 9))
    island = disc(cx, cz, r0 + 2.2)
    t.column(island, 0, B + 1, "rock")                      # rock course + plate cap
    t.column(disc(cx + 0.4, cz - 0.3, r0 + 1.3), B + 1, 2 * B + 1, "rock")
    y = 2 * B + 1
    rt = r0
    for c in range(H):
        rt = r0 - 0.35 * r0 * c / max(1, H - 1)
        reg = "stripe_a" if (c // band) % 2 == 0 else "stripe_b"
        t.column(ring(cx, cz, rt, 2.2), y, y + B, reg)
        y += B
    t.column(disc(cx, cz, rt + 1.2), y, y + 1, "deck")
    y += 1
    t.column(outline(disc(cx, cz, max(1.0, rt - 0.6))), y, y + 2 * B, "lamp")
    y += 2 * B
    rr = rt + 0.2
    while rr > 0.6:
        t.column(disc(cx, cz, rr), y, y + B, "cap")
        rr -= 1.1
        y += B
    return t


@register("pyramid", "Step Pyramid", "A stepped temple pyramid with a grand staircase and a shrine.",
          words=("pyramid", "temple", "ziggurat"),
          sizes=range(6, 41, 2))
def pyramid(spec):
    s, rng = spec.size, spec.rng
    t = Target()
    t.region("steps", rgb=(228, 205, 158), weight=2)
    t.region("stairs", rgb=(149, 138, 115))
    t.region("shrine", rgb=(201, 26, 9))
    stair_w = 2 if s < 14 else 4
    LV = B + 1  # each level: a brick course plus a plate cap that locks it together
    i = 0
    while True:
        side = s - 4 * i
        x0 = 2 * i
        y = i * LV
        if side <= 6:
            break
        for x in range(x0, x0 + side):
            for z in range(x0, x0 + side):
                inner = x0 + 3 <= x < x0 + side - 3 and x0 + 3 <= z < x0 + side - 3
                if not inner:
                    stairs = abs(x + 0.5 - s / 2) <= stair_w / 2 and z < x0 + 3
                    for yy in range(y, y + LV):
                        t.cells[(x, yy, z)] = "stairs" if stairs else "steps"
        i += 1
    side = max(2, s - 4 * i)
    x0 = (s - side) // 2
    t.box(x0, x0 + side, y, y + 1, x0, x0 + side, "steps")
    if side >= 4:
        for c in range(2):
            yy = y + 1 + c * B
            t.box(x0, x0 + side, yy, yy + B, x0, x0 + 1, "shrine")
            t.box(x0, x0 + side, yy, yy + B, x0 + side - 1, x0 + side, "shrine")
            t.box(x0, x0 + 1, yy, yy + B, x0, x0 + side, "shrine")
            t.box(x0 + side - 1, x0 + side, yy, yy + B, x0, x0 + side, "shrine")
        mid = x0 + side // 2 - 1
        t.clear(mid, mid + 2, y + 1, y + 1 + B, x0, x0 + 1)
        t.box(x0, x0 + side, y + 1 + 2 * B, y + 2 + 2 * B, x0, x0 + side, "steps")
    else:
        t.box(x0, x0 + side, y + 1, y + 1 + B, x0, x0 + side, "shrine")
    return t


@register("tree", "Tree", "A leafy tree on a patch of ground.",
          words=("tree", "oak", "forest", "bush"),
          sizes=range(5, 25))
def tree(spec):
    s, rng = spec.size, spec.rng
    t = Target()
    R = s / 2
    cx = cz = R
    t.region("ground", rgb=(228, 205, 158))
    t.region("trunk", rgb=(88, 57, 39))
    t.region("leaves", rgb=(35, 120, 65), weight=2)
    tw = 2 if s >= 8 else 1
    trunk_h = max(2, round(s * rng.uniform(0.35, 0.55))) * B
    g = max(2, int(round(R * 0.75)))
    t.box(int(cx) - g, int(cx) + g, 0, 2, int(cz) - g, int(cz) + g, "ground")
    tx = int(round(cx - tw / 2))
    trunk = {(tx + i, tx + j) for i in range(tw) for j in range(tw)}
    # The canopy is a solid, slightly squashed ball built in whole brick courses:
    # a hollow shell could only be tied to the trunk with long pieces spanning the
    # hollow, and a rounded top in plate steps would need lots of small plates.
    courses = max(2, round(R * 0.85 * 2 / (B * 0.4)))
    y_canopy = 2 + trunk_h
    t.column(trunk, 2, y_canopy + B * max(1, courses // 3), "trunk")
    for k in range(courses):
        yc = (k + 0.5) / courses * 2 - 1
        r = max(0.75, R * math.sqrt(max(0.0, 1 - yc * yc)) + 0.25)
        y = y_canopy + k * B
        for (x, z) in disc(cx, cz, r):
            for yy in range(y, y + B):
                t.cells.setdefault((x, yy, z), "leaves")
    return t


@register("spaceship", "Starfighter", "A swept-wing starfighter with a cockpit, tail fin and engines.",
          words=("spaceship", "space ship", "starfighter", "star fighter", "spacecraft", "starship", "space shuttle", "fighter jet", "jet", "x-wing", "rocket ship"),
          sizes=range(8, 45, 2))
def spaceship(spec):
    s, rng = spec.size, spec.rng
    t = Target()
    L = s
    Wf = max(2, int(round(L / rng.uniform(5, 7) / 2)) * 2)
    half = Wf // 2
    nose = max(2, L // 5)
    span = max(2, int(L * rng.uniform(0.35, 0.5)))
    t.region("hull", rgb=(160, 165, 169), weight=2)
    t.region("wings", rgb=(255, 255, 255), weight=1.5)
    t.region("cockpit", rgb=(5, 19, 29), trans=True)
    t.region("engine", rgb=(254, 138, 24))
    t.region("fin", rgb=(201, 26, 9))
    body_len = L - nose
    W2 = B + 2  # top of the wing sandwich
    # lower hull (with a tapering nose), engines at the back
    t.box(-half, half, 0, B, 0, body_len, "hull")
    for z in range(body_len, L):
        w = max(1, round(half * (L - z) / (nose + 1)))
        t.box(-w, w, 0, B, z, z + 1, "hull")
        t.box(-w, w, B, B + 1, z, z + 1, "hull")  # plate cap ties the nose to the body
    t.box(-half, half, 0, B, -1, 0, "engine")
    # wings: two plate layers that run right through the hull
    wz0, wz1 = 1, max(3, int(body_len * 0.75))
    for z in range(wz0 - 1, wz1):
        reach = half + max(0, round(span * (wz1 - z) / (wz1 - wz0 + 1)))
        t.box(-reach, reach, B, W2, z, z + 1, "wings")
    t.box(-half, half, B, W2, wz1, body_len, "wings")
    t.box(-half, half, B, W2, -1, 0, "wings")
    # upper hull, sloped nose, cockpit, upper engines
    t.box(-half, half, W2, W2 + B, 0, body_len, "hull")
    for x in range(-half, half):
        t.slope(x, W2, body_len - 1, "+z")
    ck = max(2, nose)
    t.box(-max(1, half - 1), max(1, half - 1), W2, W2 + B, body_len - 1 - ck, body_len - 1, "cockpit")
    t.box(-half, half, W2, W2 + B, -1, 0, "engine")
    fin_len = max(2, L // 4)
    fx0, fx1 = (-1, 1) if Wf > 2 else (0, 1)
    for c in range(2):
        t.box(fx0, fx1, W2 + B + c * B, W2 + 2 * B + c * B, 0, max(1, fin_len - 2 * c), "fin")
    tip = half + span
    if span >= 4:
        for side in (-1, 1):
            x = tip - 1 if side > 0 else -tip
            t.box(x, x + 1, W2, W2 + B, wz0 - 1, wz0 + 1, "fin")
    t.mirror_z()  # nose toward the viewer
    return t


@register("robot", "Robot", "A blocky robot with arms, a chest panel and glowing eyes.",
          words=("robot", "mech", "android", "droid", "bot", "cyborg", "golem"),
          sizes=range(4, 17))
def robot(spec):
    s, rng = spec.size, spec.rng
    t = Target()
    tw = max(4, s)
    td = max(2, s // 2)
    lw = max(1, tw // 3)
    t.region("feet", rgb=(5, 19, 29))
    t.region("legs", rgb=(108, 110, 104))
    t.region("body", rgb=(0, 85, 191), weight=2)
    t.region("arms", rgb=(108, 110, 104))
    t.region("panel", rgb=(242, 205, 55))
    t.region("eyes", rgb=(201, 26, 9), trans=True)
    Lh = max(2, round(s * rng.uniform(0.45, 0.7)))
    Th = max(2, round(s * rng.uniform(0.45, 0.6)))
    for x0 in (0, tw - lw):
        t.box(x0, x0 + lw, 0, 2, -1, td, "feet")
        t.box(x0, x0 + lw, 2, 2 + Lh * B, 0, td, "legs")
    yb = 2 + Lh * B
    t.box(0, tw, yb, yb + 1, 0, td, "body")
    yb += 1
    for c in range(Th):
        y = yb + c * B
        if tw >= 6 and td >= 3 and c < Th - 1:
            t.box(0, tw, y, y + B, 0, 1, "body")
            t.box(0, tw, y, y + B, td - 1, td, "body")
            t.box(0, 1, y, y + B, 0, td, "body")
            t.box(tw - 1, tw, y, y + B, 0, td, "body")
        else:
            t.box(0, tw, y, y + B, 0, td, "body")
    if tw >= 4 and Th >= 2:
        pw = max(2, tw // 3)
        px = (tw - pw) // 2
        t.box(px, px + pw, yb + B, yb + B + max(1, Th - 2) * B, 0, 1, "panel")
    ys = yb + Th * B
    aw = 1 if s < 8 else 2
    ad = min(td, 2)
    az = (td - ad) // 2
    Ah = max(2, Th + Lh // 2)
    for x0 in (-aw, tw):
        t.box(x0, x0 + aw, ys - Ah * B, ys, az, az + ad, "arms")
    t.box(-aw, tw + aw, ys, ys + 1, 0, td, "body")
    hw = max(2, tw // 2)
    hx = (tw - hw) // 2
    hh = 2 if s >= 8 else 1
    t.box(hx, hx + hw, ys + 1, ys + 1 + hh * B, 0, td, "body")
    ex = max(1, hw // 4)
    eye_y = ys + 1 + (hh - 1) * B
    t.box(hx + ex - (1 if hw == 2 else 0), hx + ex + 1 - (1 if hw == 2 else 0), eye_y, eye_y + B, 0, 1, "eyes")
    t.box(hx + hw - ex - 1, hx + hw - ex, eye_y, eye_y + B, 0, 1, "eyes")
    ax = tw // 2
    t.box(ax, ax + 1, ys + 1 + hh * B, ys + 1 + hh * B + B, td // 2, td // 2 + 1, "legs")
    return t


PICTURES = {
    "heart": [".XX...XX.", "XXXX.XXXX", "XXXXXXXXX", "XXXXXXXXX", ".XXXXXXX.", "..XXXXX..",
              "...XXX...", "....X...."],
    "smiley": ["....YYYY....", "..YYYYYYYY..", ".YYYYYYYYYY.", ".YYOYYYYOYY.", "YYYOYYYYOYYY",
               "YYYYYYYYYYYY", "YYOYYYYYYOYY", "YYYOYYYYOYYY", ".YYYOOOOYYY.", ".YYYYYYYYYY.",
               "..YYYYYYYY..", "....YYYY...."],
    "star": ["....Y....", "....Y....", "...YYY...", "YYYYYYYYY", ".YYYYYYY.", "..YYYYY..",
             "..YY.YY..", ".YY...YY.", "Y.......Y"],
    "flower": ["...XXX...", "..XXXXX..", ".XXYYYXX.", ".XXYYYXX.", ".XXYYYXX.", "..XXXXX..",
               "...XGX...", "....G..GG", "GG..G.GG.", ".GGGGGG..", "....G...."],
}
PIXEL_HINTS = {"X": (201, 26, 9), "Y": (242, 205, 55), "O": (5, 19, 29), "G": (35, 120, 65),
               "W": (255, 255, 255), "B": (0, 85, 191)}


@register("mosaic", "Mosaic", "A flat pixel-art mosaic on a two-layer plate backing.",
          words=("mosaic", "picture", "pixel art", "pixel", "sign", "heart", "smiley", "flower", "star"),
          sizes=range(1, 7))
def mosaic(spec):
    s, rng = spec.size, spec.rng
    t = Target()
    asked = [w for w in sorted(PICTURES) if spec.request and w in spec.request.words]
    name = asked[0] if asked else rng.choice(sorted(PICTURES))
    t.subtitle = name
    pic = ["." * (len(PICTURES[name][0]) + 2)] + [f".{row}." for row in PICTURES[name]] + \
          ["." * (len(PICTURES[name][0]) + 2)]
    t.region("backing", weight=0.5)
    t.region("background", rgb=(255, 255, 255), finish="tile")
    for ch, rgb in PIXEL_HINTS.items():
        t.region(f"pix_{ch}", rgb=rgb, finish="tile")
    rows = len(pic)
    for r, row in enumerate(pic):
        for c, ch in enumerate(row):
            reg = "background" if ch == "." else f"pix_{ch}"
            x0, z0 = c * s, (rows - 1 - r) * s
            t.box(x0, x0 + s, 0, 1, z0, z0 + s, "backing")
            t.box(x0, x0 + s, 1, 2, z0, z0 + s, reg)
    return t
