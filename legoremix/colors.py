"""Colors: parsing color words, comparing colors, and choosing each region's colors."""
from __future__ import annotations

import math
import re
from collections import defaultdict


def rgb(hexstr):
    return tuple(int(hexstr[i:i + 2], 16) for i in (0, 2, 4))


def dist(a, b):
    """Perceptual-ish distance between two RGB colors, 0..1."""
    rm = (a[0] + b[0]) / 2
    dr, dg, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return math.sqrt((2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db) / 765


def lum(c):
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def color_rgb(cinfo, c):
    return rgb(cinfo.get(c, {}).get("rgb", "808080"))


def is_trans(cinfo, c):
    return bool(cinfo.get(c, {}).get("trans"))


def is_metal(cinfo, c):
    return bool(re.search(r"pearl|metallic|chrome|silver|gold|titanium", cinfo.get(c, {}).get("name", ""), re.I))


GOLD, SILVER, BLACK, RED = (170, 127, 46), (160, 165, 169), (5, 19, 29), (201, 26, 9)

# everyday color words -> an RGB to aim for
WORDS = {
    "red": RED, "dark red": (114, 14, 15), "maroon": (114, 14, 15), "crimson": (180, 0, 0),
    "orange": (254, 138, 24), "yellow": (242, 205, 55), "gold": GOLD, "golden": GOLD,
    "green": (35, 120, 65), "dark green": (24, 70, 50), "lime": (187, 233, 11), "olive": (155, 154, 90),
    "blue": (0, 85, 191), "dark blue": (10, 52, 99), "navy": (10, 52, 99), "light blue": (90, 147, 219),
    "azure": (54, 174, 191), "teal": (6, 157, 159), "turquoise": (6, 157, 159), "cyan": (54, 174, 191),
    "purple": (129, 0, 123), "violet": (129, 0, 123), "magenta": (146, 57, 120), "pink": (252, 151, 172),
    "white": (255, 255, 255), "black": BLACK, "grey": SILVER, "gray": SILVER, "silver": SILVER,
    "light grey": SILVER, "light gray": SILVER, "dark grey": (108, 110, 104), "dark gray": (108, 110, 104),
    "brown": (88, 57, 39), "dark brown": (53, 33, 0), "tan": (228, 205, 158), "beige": (228, 205, 158),
    "sand": (149, 138, 115), "chrome": SILVER, "bronze": (160, 110, 60), "copper": (174, 122, 89),
}


def find_colors(text: str, cinfo=None):
    """Color words in the text, in order: [(word, rgb)].  Two-word colors win over one-word ones,
    and the catalog's own color names ("Sand Blue", "Dark Tan") are understood too."""
    t = " " + re.sub(r"[^a-z ]+", " ", text.lower()) + " "
    names = dict(WORDS)
    if cinfo:
        for c, v in cinfo.items():
            n = v.get("name", "").lower()
            if n and not n.startswith(("trans", "glitter", "chrome", "metallic", "pearl", "speckle", "satin")) \
                    and len(n.split()) <= 3:
                names.setdefault(n, rgb(v["rgb"]))
    found = []
    taken = [False] * len(t)
    for word in sorted(names, key=lambda w: -len(w)):
        for m in re.finditer(r"(?<= )" + re.escape(word) + r"(?= )", t):
            if any(taken[m.start():m.end()]):
                continue
            for i in range(m.start(), m.end()):
                taken[i] = True
            found.append((m.start(), word, names[word]))
    return [(w, c) for _, w, c in sorted(found)]


def column_runs(cells):
    """For each cell, how many target cells are stacked from it upward (itself included)."""
    run = {}
    cols = defaultdict(list)
    for (x, y, z) in cells:
        cols[(x, z)].append(y)
    for (x, z), ys in cols.items():
        ys.sort(reverse=True)
        prev, r = None, 0
        for y in ys:
            r = r + 1 if prev == y + 1 else 1
            run[(x, y, z)] = r
            prev = y
    return run


def flat_runs(cells):
    """For each cell, how many same-region cells run through it along x and along z (in its layer)."""
    rx, rz = {}, {}
    for (x, y, z), reg in cells.items():
        if (x, y, z) not in rx:
            a = b = x
            while cells.get((a - 1, y, z)) == reg:
                a -= 1
            while cells.get((b + 1, y, z)) == reg:
                b += 1
            for i in range(a, b + 1):
                rx[(i, y, z)] = b - a + 1
        if (x, y, z) not in rz:
            a = b = z
            while cells.get((x, y, a - 1)) == reg:
                a -= 1
            while cells.get((x, y, b + 1)) == reg:
                b += 1
            for i in range(a, b + 1):
                rz[(x, y, i)] = b - a + 1
    return rx, rz


def assign_colors(t, stock, cinfo, rng, avoid=None):
    """Order the stock's colors for each region: best match first.

    Only cells you can see count: the inside of a model takes whatever is left.
    A color is good for a region if it's close to the region's hint and the pile has
    enough of it in shapes the region can use (thin layers need plates).
    avoid: {region: colors} that an earlier try showed don't work for it."""
    avoid = avoid or {}
    run = column_runs(t.cells)
    fixed = t.fixed_cells()
    visible = t.visible_cells()
    need_thin, need_thick = defaultdict(int), defaultdict(int)
    for c, reg in t.cells.items():
        if c in fixed or c not in visible:
            continue
        if run[c] % 3:
            need_thin[reg] += 1
        else:
            need_thick[reg] += 1
    sup_thin, sup_thick = defaultdict(int), defaultdict(int)
    for (g, col), n in stock.count.items():
        if n > 0 and g.shape not in ("slope", "ridge"):
            v = g.nx * g.nz * g.h * n
            (sup_thin if g.h == 1 else sup_thick)[col] += v
    colors = set(sup_thin) | set(sup_thick)
    demand = {r: need_thin[r] + need_thick[r] for r in t.regions}
    # shapes matter as well as volume: a color that comes only in big plates can't do a
    # narrow edge.  For each visible cell: the (short, long) run of its region through it;
    # for each color: the footprints it has.  A cell counts as coverable if one fits.
    rx, rz = flat_runs(t.cells)
    spans = defaultdict(lambda: defaultdict(int))
    for c, reg in t.cells.items():
        if c in visible and c not in fixed:
            a, b = sorted((rx[c], rz[c]))
            spans[reg][(a, b)] += 1
    feet = defaultdict(lambda: defaultdict(int))     # color -> {(short, long) footprint: volume}
    for (g, col), n in stock.count.items():
        if n > 0 and g.shape in ("plate", "brick", "tile"):
            feet[col][(min(g.nx, g.nz), max(g.nx, g.nz))] += g.nx * g.nz * g.h * n
    shape_memo = {}

    def shape_cover(c, reg):
        """Share of the region's visible cells the color's pieces can cover, giving the most
        cramped cells first pick of the pieces that fit them."""
        if (c, reg) not in shape_memo:
            sp, left = spans.get(reg, {}), dict(feet.get(c, {}))
            tot, ok = sum(sp.values()), 0
            for (a, b), n in sorted(sp.items()):
                need = n
                for k in sorted((k for k in left if k[0] <= a and k[1] <= b and left[k] > 0),
                                key=lambda k: -k[0] * k[1]):
                    use = min(left[k], need)
                    left[k] -= use
                    need -= use
                    if not need:
                        break
                ok += n - need
            shape_memo[(c, reg)] = ok / tot if tot else 1.0
        return shape_memo[(c, reg)]
    prefs, primaries, chosen = {}, set(), {}
    # regions the user named a color for go first, then by size; contrast regions after their partner
    order = sorted(t.regions, key=lambda r: (not t.regions[r].get("force"), bool(t.regions[r].get("contrast")),
                                            -demand.get(r, 0) * t.regions[r].get("weight", 1)))
    for reg in order:
        hint = t.regions[reg]
        nt, nk = need_thin[reg], need_thick[reg]
        partner = chosen.get(hint.get("contrast"))

        def covered(c):
            thin = min(sup_thin[c], nt)
            return thin + min(sup_thick[c] + sup_thin[c] - thin, nk)

        def cost(c):
            info = cinfo.get(c, {"rgb": "808080", "trans": False})
            crgb = rgb(info["rgb"])
            d = dist(hint["rgb"], crgb) if hint.get("rgb") else 0.35
            if info["trans"]:
                d += -0.25 if hint.get("trans") else 0.8
            cover = min(covered(c) / max(1, nt + nk), shape_cover(c, reg))
            hinted = hint.get("rgb") and dist(hint["rgb"], crgb) < 0.1   # e.g. black tyres on a black car
            reuse = 0.45 if c in primaries and not hinted else 0.0
            k = 4.0 if hint.get("force") else 1.4
            # a color that can only do part of the region leaves it patchy: worse than a less
            # faithful color that can do all of it
            short = (1 - cover) * 1.1 + max(0.0, 0.7 - cover) * 2.0
            s = d * k + short + reuse + rng.random() * 0.2 + (5.0 if c in avoid.get(reg, ()) else 0)
            if partner is not None:
                p = color_rgb(cinfo, partner)
                s += max(0.0, 0.5 - abs(lum(p) - lum(crgb)) / 255) * 2.5 + (2.0 if c == partner else 0)
            return s

        ranked = sorted(colors, key=cost)
        prefs[reg] = ranked
        if ranked and demand.get(reg, 0):
            c = ranked[0]
            chosen[reg] = c
            primaries.add(c)
            thin = min(sup_thin[c], nt)
            sup_thin[c] -= thin
            rest = nk + (nt - thin)
            take = min(sup_thick[c], rest)
            sup_thick[c] -= take
            sup_thin[c] = max(0, sup_thin[c] - (rest - take))
        elif ranked:
            chosen[reg] = ranked[0]
    return prefs
