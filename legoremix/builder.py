"""Build one object from a pile of pieces.

The blueprint is tried at several sizes; the builder keeps the biggest one the pile can
fill almost completely while its outside stays in the colors the design asks for, so as
many of the set's pieces as possible end up in the model."""
from __future__ import annotations

import random
import time
from collections import defaultdict
from collections import Counter
from dataclasses import dataclass, field

from . import colors as C
from .colors import assign_colors
from .filler import Filler
from .objects import REGISTRY, Spec
from .shape import Placed

MIN_FILL = 0.95       # share of the shape that must be filled with pieces
MIN_COLOR = 0.88      # share of the visible outside that must be in the design's colors


@dataclass
class Design:
    key: str
    title: str
    blurb: str
    size: int
    pieces: list
    decor: list
    target_cells: int
    filled_cells: int
    coherence: float
    seed: str
    subtitle: str = ""
    notes: list = field(default_factory=list)
    secs: float = 0.0
    target: object = None       # the blueprint's shape
    stock: object = None        # what is left of the pile

    @property
    def ratio(self):
        return self.filled_cells / max(1, self.target_cells)

    def used(self):
        """(part, color) -> count of every piece in the model."""
        n = Counter((p.part, p.color) for p in self.pieces)
        n.update((d.part, d.color) for d in self.decor if d.listed)
        return n

    @property
    def count(self):
        return sum(self.used().values())

    @property
    def passes(self):
        return self.ratio >= MIN_FILL and self.coherence >= MIN_COLOR

    @property
    def score(self):
        return self.count * min(1, self.ratio / MIN_FILL) ** 4 * min(1, self.coherence / MIN_COLOR) ** 3


def _spec(size, stock, cinfo, lib, request, seed):
    st = stock.copy()
    crng = random.Random(f"{seed}/colors")
    return Spec(size, random.Random(f"{seed}/{size}"), st, lib, cinfo, request,
                choose_colors=lambda t: assign_colors(t, st, cinfo, crng)), st


def make_target(key, size, stock, cinfo, lib, request, seed):
    """The blueprint's shape at this size, with the special parts it chose taken out of a copy
    of the stock: (target, stock copy), or (None, None)."""
    spec, st = _spec(size, stock, cinfo, lib, request, seed)
    t = REGISTRY[key].fn(spec)
    if t is None or not t.cells:
        return None, None
    for p in t.fixed:
        p.filed = st.geom_of.get(p.part)
    return t, st


def recolor(pieces, t, prefs, cinfo, stock):
    """After the fill: trade colors between pieces of the same shape (and with the pile) wherever
    that puts more of the right colors on the outside.  The filler decides cell by cell, so it
    often buries a black plate inside early on and later has only a brown one left for the
    hood; a trade fixes that without moving anything.  Returns the number of trades."""
    vis, fixed = t.visible_cells(), t.fixed_cells()
    first = {r: (prefs.get(r) or [None])[0] for r in t.regions}
    rank = {r: {c: i for i, c in enumerate(prefs.get(r) or [])} for r in t.regions}
    near = {}

    def ok(col, want):
        if want is None:
            return False
        if (col, want) not in near:
            near[(col, want)] = col == want or C.dist(C.color_rgb(cinfo, col), C.color_rgb(cinfo, want)) < 0.1
        return near[(col, want)]

    shown = {}
    for p in pieces:
        if not p.fixed:
            shown[id(p)] = [t.cells[(p.x + i, p.y + k, p.z + j)]
                            for i in range(p.sx) for j in range(p.sz) for k in range(p.geom.h)
                            if (p.x + i, p.y + k, p.z + j) in vis and (p.x + i, p.y + k, p.z + j) not in fixed
                            and (p.x + i, p.y + k, p.z + j) in t.cells]

    def score(p, part, col):
        regs = shown[id(p)]
        if not regs:
            return 0.0
        s = -0.12 * stock.look.get(part, 0)                       # odd-looking parts belong inside
        for r in regs:
            s += 1.0 if ok(col, first[r]) else 0.004 / (1 + rank[r].get(col, 50))
        return s

    trades = 0
    plain = ("plate", "brick", "tile")
    # 1) the pile: a better-colored piece of the same shape may still be there (pruning gives some back)
    for p in pieces:
        if p.fixed or not shown.get(id(p)) or p.geom.shape not in plain:
            continue
        best = (score(p, p.part, p.color), None, None)
        for col, parts_ in stock.items.get(p.geom, {}).items():
            if col == p.color or not parts_:
                continue
            q = min(parts_, key=lambda q: (stock.look.get(q, 0), -parts_[q], q))
            s = score(p, q, col)
            if s > best[0] + 1e-9:
                best = (s, q, col)
        if best[1]:
            stock.give(p.geom, p.color, p.part)
            p.part = stock.take(p.geom, best[2], part=best[1])
            p.color = best[2]
            trades += 1
    # 2) trades between placed pieces of the same shape
    groups = defaultdict(list)
    for p in pieces:
        if not p.fixed:
            groups[(p.geom, p.studs)].append(p)
    for group in groups.values():
        if len(group) < 2 or len({p.color for p in group}) < 2:
            continue
        for _ in range(4):
            changed = False
            for a in group:
                if not shown[id(a)]:
                    continue
                for b in group:
                    if a is b or a.color == b.color:
                        continue
                    gain = (score(a, b.part, b.color) + score(b, a.part, a.color)
                            - score(a, a.part, a.color) - score(b, b.part, b.color))
                    if gain > 1e-9:
                        a.part, b.part = b.part, a.part
                        a.color, b.color = b.color, a.color
                        trades += 1
                        changed = True
            if not changed:
                break
    return trades


def _grounded(pieces, base_y):
    """Indexes of the pieces that stand on the ground, directly or through other pieces
    (a piece holds the one sitting on its studs)."""
    occ = {}
    for n, p in enumerate(pieces):
        for i in range(p.sx):
            for j in range(p.sz):
                for k in range(p.geom.h):
                    occ[(p.x + i, p.y + k, p.z + j)] = n
    parent = list(range(len(pieces)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for n, p in enumerate(pieces):
        top = p.y + p.geom.h
        for (x, z) in p.stud_cells():
            q = occ.get((x, top, z))
            if q is not None and pieces[q].y == top:
                ra, rb = find(n), find(q)
                if ra != rb:
                    parent[ra] = rb
    roots = {find(n) for n, p in enumerate(pieces) if p.y == base_y}
    return {n for n in range(len(pieces)) if find(n) in roots}


def _tile(sx, sz, h, avail, smaller_than, shape):
    """Cover an sx-by-sz rectangle with pieces `h` plates tall from `avail` {geom: count}, biggest
    first, each smaller than `smaller_than` studs: [(geom, dx, dz, w, d)] or None."""
    shapes = sorted((g for g, n in avail.items() if n > 0 and g.h == h and g.shape == shape
                     and g.nx * g.nz < smaller_than), key=lambda g: (-g.nx * g.nz, -avail[g]))
    left = dict(avail)
    covered, out = set(), []
    for dz in range(sz):
        for dx in range(sx):
            if (dx, dz) in covered:
                continue
            for g in shapes:
                if left[g] <= 0:
                    continue
                fit = next(((w, d) for (w, d) in {(g.nx, g.nz), (g.nz, g.nx)}
                            if dx + w <= sx and dz + d <= sz
                            and not any((dx + i, dz + j) in covered for i in range(w) for j in range(d))), None)
                if fit:
                    w, d = fit
                    covered |= {(dx + i, dz + j) for i in range(w) for j in range(d)}
                    out.append((g, dx, dz, w, d))
                    left[g] -= 1
                    break
            else:
                return None
    return out


def spend(d, log=None):
    """Use more of the set: split pieces into smaller ones that would otherwise be left over.
    A hidden piece can take any colors from the pile; one that shows only its own color, so
    the model looks the same.  A split is kept only if everything still stands."""
    t, st, pieces = d.target, d.stock, d.pieces
    if t is None or st is None:
        return 0
    vis = t.visible_cells()
    base_y = min((c[1] for c in t.cells), default=0)
    stood = len(_grounded(pieces, base_y))
    gained = 0
    for _ in range(6):                       # big pieces split first; their halves may split again
        changed = False
        order = sorted((p for p in pieces if not p.fixed and p.geom.shape in ("plate", "brick", "tile")),
                       key=lambda p: -p.sx * p.sz * p.geom.h)
        for p in order:
            if p not in pieces or p.sx * p.sz < 2:
                continue
            cells = [(p.x + i, p.y + k, p.z + j) for i in range(p.sx) for j in range(p.sz) for k in range(p.geom.h)]
            hidden = not any(c in vis for c in cells)
            colors = None if hidden else {p.color}
            avail = defaultdict(int)
            for g, cs in st.items.items():
                for c, parts_ in cs.items():
                    if colors is None or c in colors:
                        avail[g] += sum(parts_.values())
            # same-height pieces first; a hidden brick can also become a stack of plates
            layers = [[p.geom.h]]
            if hidden and p.geom.shape == "brick" and p.geom.h <= 3:
                layers.append([1] * p.geom.h)
            for stack in layers:
                plan, ok, left = [], True, dict(avail)
                y = p.y
                for hh in stack:
                    shape = p.geom.shape if hh == p.geom.h else "plate"
                    cut = _tile(p.sx, p.sz, hh, left, p.sx * p.sz if hh == p.geom.h else 10 ** 6, shape)
                    if not cut:
                        ok = False
                        break
                    for g, dx, dz, w, dd in cut:
                        left[g] -= 1
                        plan.append((g, p.x + dx, y, p.z + dz, w, dd))
                    y += hh
                if not ok or len(plan) < 2:
                    continue
                new = []
                for g, x, y, z, w, dd in plan:
                    pool = {c: n for c, parts_ in st.items.get(g, {}).items()
                            if (colors is None or c in colors) and (n := sum(parts_.values())) > 0}
                    if not pool:
                        break
                    c = max(pool, key=lambda c: (pool[c], -c))       # spend the most plentiful color
                    part = st.take(g, c, visible=not hidden)
                    new.append(Placed(g, part, c, x, y, z, w, dd))
                if len(new) < len(plan):
                    for q in new:
                        st.give(q.geom, q.color, q.part)
                    continue
                at = pieces.index(p)
                trial = pieces[:at] + new + pieces[at + 1:]
                if len(_grounded(trial, base_y)) >= stood + len(new) - 1:
                    st.give(p.geom, p.color, p.part)
                    pieces[:] = trial
                    stood += len(new) - 1
                    gained += len(new) - 1
                    changed = True
                    break
                for q in new:
                    st.give(q.geom, q.color, q.part)
        if not changed:
            break
    if log and gained:
        log(f"  spent {gained} more of the set's pieces by splitting pieces into smaller ones from the pile")
    return gained


def build_at(key, size, stock, cinfo, lib, request, seed):
    """Build the blueprint at one size.  If the colors are what let it down (a region's first
    color turned out to come in shapes that don't fit it), that color is dropped for the
    region and the size is built again, up to twice; the best try is returned."""
    t0 = time.time()
    best, avoid = None, {}
    for _ in range(3):
        d, tally, prefs = _build_once(key, size, stock, cinfo, lib, request, seed, avoid)
        if d is None:
            return None
        if best is None or (d.passes, d.score) > (best.passes, best.score):
            best = d
        if d.passes or d.ratio < MIN_FILL - 0.03:
            break
        t = d.target
        bad = [r for r, (good, tot) in tally.items()
               if tot >= 8 and good / tot < 0.75 and r not in (t.prefs or {})
               and not t.regions.get(r, {}).get("force") and prefs.get(r)]
        if not bad:
            break
        for r in bad:
            avoid.setdefault(r, set()).add(prefs[r][0])
    best.secs = time.time() - t0
    return best


def _build_once(key, size, stock, cinfo, lib, request, seed, avoid):
    t, st = make_target(key, size, stock, cinfo, lib, request, seed)
    if t is None:
        return None, None, None
    rng = random.Random(f"{seed}/fill/{size}")
    prefs = assign_colors(t, st, cinfo, rng, avoid=avoid)
    for reg, cs in (t.prefs or {}).items():   # colors the blueprint already built around
        if cs and reg in prefs:
            prefs[reg] = [cs[0]] + [c for c in prefs[reg] if c != cs[0]]
    f = Filler(t, st, prefs, rng, fixed=t.fixed)
    f.run_fill()
    recolor(f.pieces, t, prefs, cinfo, st)
    filled = sum(p.sx * p.sz * p.geom.h for p in f.pieces)
    held = {(p.x + i, p.y + k, p.z + j) for p in f.pieces if p.fixed
            for i in range(p.sx) for j in range(p.sz) for k in range(p.geom.h)}
    decor = []
    for d in t.decor:
        if d.host is None or d.host in held:
            decor.append(d)
        elif d.listed:   # its host fell off: the part goes back on the pile
            st.give(st.geom_of.get(d.part), d.color, d.part)
    # how much of the outside is in the colors the design asked for, overall and per region
    fixed = t.fixed_cells()
    occ = {}
    for p in f.pieces:
        for i in range(p.sx):
            for j in range(p.sz):
                for k in range(p.geom.h):
                    occ[(p.x + i, p.y + k, p.z + j)] = p.color
    vis = [c for c in t.visible_cells() if c not in fixed]
    tally = defaultdict(lambda: [0, 0])
    for c in vis:
        reg = t.cells[c]
        col, want = occ.get(c), (prefs.get(reg) or [None])[0]
        tally[reg][1] += 1
        if col is not None and (col == want or (want is not None and
                                                C.dist(C.color_rgb(cinfo, col), C.color_rgb(cinfo, want)) < 0.1)):
            tally[reg][0] += 1
    good = sum(g for g, _ in tally.values())
    ot = REGISTRY[key]
    d = Design(key, t.title or ot.title, t.blurb or ot.blurb, size, f.pieces, decor, len(t.cells), filled,
               good / max(1, len(vis)), seed, t.subtitle, list(t.notes), 0.0, target=t, stock=st)
    return d, dict(tally), prefs


def build(request, stock, cinfo, lib=None, seed="1", log=print):
    """The best design for the request: the biggest size that passes MIN_FILL and MIN_COLOR."""
    key = request.kind
    ot = REGISTRY[key]
    sizes = list(ot.sizes)
    k = max(1, len(sizes) // 3)
    if request.size == "small":
        sizes = sizes[:k]
    elif request.size == "medium":
        sizes = sizes[k:2 * k] or sizes[:1]
    supply = stock.volume()
    fits = []
    for s in sizes:
        t, st = make_target(key, s, stock, cinfo, lib, request, seed)
        if t is None:
            continue
        need = len(t.cells) - len(t.fixed_cells())
        if need * MIN_FILL > st.volume():
            break
        fits.append(s)
    if not fits:
        return None
    log(f"  trying sizes {', '.join(map(str, fits[::-1]))} (largest first; the pile holds {supply} plate-cells)")
    tried = []
    t_start = time.time()
    # largest first; with many sizes, step down a few at a time, then come back up between
    # the last size that failed and the first that passed
    order = fits[::-1]
    stride = max(1, len(order) // 4)
    queue = order[::stride]
    if queue[-1] != order[-1]:
        queue.append(order[-1])
    seen = set()
    refined = False
    while queue:
        s = queue.pop(0)
        if s in seen:
            continue
        seen.add(s)
        d = None
        # the fill has some luck in it: a near miss gets another try with another seed
        for attempt in range(2):
            x = build_at(key, s, stock, cinfo, lib, request, seed if attempt == 0 else f"{seed}.{attempt}")
            if x is None:
                break
            log(f"    size {s:>2}: {x.count:>4} pieces, {x.ratio * 100:5.1f}% filled, "
                f"{x.coherence * 100:5.1f}% of the outside in its colors  ({x.secs:.1f}s)"
                + ("" if x.passes else "  - not good enough") + (f"  [try {attempt + 1}]" if attempt else ""))
            if d is None or x.passes or x.score > d.score:
                d = x
            near = x.ratio >= MIN_FILL - 0.05 and x.coherence >= MIN_COLOR - 0.05
            if d.passes or not near:
                break
        if d is None:
            continue
        tried.append(d)
        if not d.passes and d.ratio < MIN_FILL - 0.15 and len(queue) > 1:
            queue.pop(0)                         # far from filling: skip a step down
        if d.passes:
            i = order.index(s)
            above = [x for x in order[max(0, i - stride + 1):i] if x not in {t.size for t in tried}]
            miss = next((t for t in reversed(tried[:-1]) if t.size > s), None)
            close = miss is not None and miss.ratio >= MIN_FILL - 0.05 and miss.coherence >= MIN_COLOR - 0.08
            if above and close and not refined and time.time() - t_start < 15:
                # sizes skipped between this pass and a near miss (if there's time)
                refined = True
                queue = above
                continue
            break
    if not tried:
        return None
    passing = [x for x in tried if x.passes]
    d = max(passing, key=lambda x: x.size) if passing else max(tried, key=lambda x: x.score)
    spend(d, log)
    return d
