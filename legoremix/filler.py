"""Fill a Target with real pieces from the stock, bottom-up, keeping the model in one piece.

Connectivity is tracked as we go (union-find over stud connections), and placements
that join separate clusters are rewarded, so the model interlocks like a brick wall
instead of becoming loose stacks.  Colors matter where you can see them; the hidden
inside of a model soaks up whatever colors the outside doesn't need."""
from __future__ import annotations

from collections import defaultdict

from .colors import column_runs
from .parts import DIRS
from .shape import Placed

RANK_BONUS = [70, 34, 16, 7]


class Filler:
    def __init__(self, t, stock, prefs, rng, fixed=()):
        self.t, self.stock, self.prefs, self.rng = t, stock, prefs, rng
        self.cells = t.cells
        self.base_y = min((c[1] for c in self.cells), default=0)
        taken = {(p.x + i, p.y + k, p.z + j) for p in fixed
                 for i in range(p.sx) for j in range(p.sz) for k in range(p.geom.h)}
        self.run = column_runs([c for c in self.cells if c not in taken])
        for p in fixed:  # if a fixed piece is ever dropped, its own space can be refilled
            for i in range(p.sx):
                for j in range(p.sz):
                    for k in range(p.geom.h):
                        self.run[(p.x + i, p.y + k, p.z + j)] = p.geom.h - k
        self.rank = {reg: {c: i for i, c in enumerate(cs)} for reg, cs in prefs.items()}
        self.first = {reg: cs[0] for reg, cs in prefs.items() if cs}
        self.visible = t.visible_cells()
        self.pieces: list[Placed] = list(fixed)
        self._reset_index()

    # ---- bookkeeping
    def _reset_index(self):
        self.occ: dict[tuple[int, int, int], int] = {}
        self.studs: list[set] = []
        self.parent: list[int] = []
        self.grounded: list[bool] = []
        old, self.pieces = self.pieces, []
        for p in old:
            self._register(p)
        # visible cells still waiting for a piece, by the color their region wants most:
        # hidden cells shouldn't eat a color the outside still needs
        self.vis_left = defaultdict(int)
        for c in self.visible:
            if c not in self.occ:
                col = self.first.get(self.cells[c])
                if col is not None:
                    self.vis_left[col] += 1
        self.vol = self.stock.volume_by_color()

    def find(self, a):
        parent = self.parent
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def _union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb
            self.grounded[rb] = self.grounded[rb] or self.grounded[ra]

    def _links(self, x0, y, z0, sx, sz, h, studs_on_top):
        """Pieces that a piece at this spot would clutch (below) or be clutched by (above)."""
        out = set()
        occ, pieces = self.occ, self.pieces
        for i in range(sx):
            for j in range(sz):
                q = occ.get((x0 + i, y - 1, z0 + j))
                if q is not None and (x0 + i, z0 + j) in self.studs[q]:
                    out.add(q)
        for (x, z) in studs_on_top:
            r = occ.get((x, y + h, z))
            if r is not None and pieces[r].y == y + h:
                out.add(r)
        return out

    def _register(self, p: Placed):
        idx = len(self.pieces)
        self.pieces.append(p)
        self.parent.append(idx)
        self.grounded.append(p.y == self.base_y)
        studs = set(p.stud_cells())
        self.studs.append(studs)
        links = self._links(p.x, p.y, p.z, p.sx, p.sz, p.geom.h, studs)
        for i in range(p.sx):
            for j in range(p.sz):
                for k in range(p.geom.h):
                    self.occ[(p.x + i, p.y + k, p.z + j)] = idx
        for q in links:
            self._union(idx, q)

    def place(self, g, color, x, y, z, sx, sz, d="", visible=True):
        part = self.stock.take(g, color, visible)
        p = Placed(g, part, color, x, y, z, sx, sz, d)
        if g.shape == "slope":
            p.studs = self.stock.studs.get(part, True)
        for i in range(sx):
            for j in range(sz):
                for k in range(g.h):
                    c = (x + i, y + k, z + j)
                    if c in self.visible:
                        col = self.first.get(self.cells.get(c))
                        if col is not None:
                            self.vis_left[col] -= 1
        if g.shape not in ("slope", "ridge"):
            self.vol[color] -= g.nx * g.nz * g.h
        self._register(p)

    def give_back(self, p):
        self.stock.give(p.filed if p.fixed else p.geom, p.color, p.part)

    def bonus(self, reg, color):
        i = self.rank.get(reg, {}).get(color, 99)
        return RANK_BONUS[i] if i < len(RANK_BONUS) else max(0, 6 - i * 0.2)

    def reserved(self, color):
        """0..1: how much of the remaining supply of a color the outside still needs."""
        return min(1.0, max(0, self.vis_left.get(color, 0)) / max(1, self.vol.get(color, 0)))

    def best_color(self, g, reg):
        best, bb = None, -1
        for c in self.stock.colors_of(g):
            b = self.bonus(reg, c)
            if b > bb:
                best, bb = c, b
        return best, bb

    def free(self, c, h):
        return c in self.cells and c not in self.occ and self.run[c] >= h

    def link_score(self, links):
        if not links:
            return -30
        roots = {self.find(q) for q in links}
        s = 12 * (len(roots) - 1)
        if any(self.grounded[r] for r in roots):
            s += 4
        return s

    # ---- slopes and ridges where the blueprint asks for them
    def place_slopes(self, y):
        slope_geoms = sorted((g for g in self.stock.items if g.shape == "slope"), key=lambda g: -g.nx)
        ridge_geoms = sorted((g for g in self.stock.items if g.shape == "ridge"), key=lambda g: -g.nx)
        hints = [(c, v) for c, v in self.t.slopes.items() if c[1] == y]
        hints.sort(key=lambda cv: (cv[1][0], cv[0][2], cv[0][0]) if DIRS[cv[1][0]][1] else (cv[1][0], cv[0][0], cv[0][2]))
        for (x, _, z), (d, depth, h) in hints:
            if (x, y, z) in self.occ or not slope_geoms:
                continue
            dx, dz = DIRS[d]
            ax, az = (1, 0) if dz else (0, 1)   # along the row

            def zone_free(fx, fz):
                for k in range(depth):
                    if not self.free((fx - dx * k, y, fz - dz * k), h):
                        return False
                return True
            n = 0
            while True:
                fx, fz = x + ax * n, z + az * n
                if self.t.slopes.get((fx, y, fz)) != (d, depth, h) or not zone_free(fx, fz):
                    break
                n += 1
            if n == 0:
                continue
            reg = self.cells[(x, y, z)]
            choice = None
            for g in slope_geoms:
                if g.nx > n or g.nz != depth or g.h != h:
                    continue
                c, b = self.best_color(g, reg)
                if c is None:
                    continue
                score = g.nx * 5 + b
                if choice is None or score > choice[0]:
                    choice = (score, g, c)
            if choice is None:
                continue
            _, g, c = choice
            if dz:
                self.place(g, c, x, y, z if dz < 0 else z - depth + 1, g.nx, depth, d)
            else:
                self.place(g, c, x if dx < 0 else x - depth + 1, y, z, depth, g.nx, d)
        hints = sorted((c, a) for c, a in self.t.ridges.items() if c[1] == y)
        for (x, _, z), a in hints:
            if (x, y, z) in self.occ or not ridge_geoms:
                continue
            ax, az = (1, 0) if a == "x" else (0, 1)
            ox, oz = (0, 1) if a == "x" else (1, 0)
            n = 0
            while True:
                c1 = (x + ax * n, y, z + az * n)
                c2 = (x + ax * n + ox, y, z + az * n + oz)
                if self.t.ridges.get(c1) != a or not self.free(c1, 3) or not self.free(c2, 3):
                    break
                n += 1
            if n == 0:
                continue
            reg = self.cells[(x, y, z)]
            choice = None
            for g in ridge_geoms:
                if g.nx > n:
                    continue
                c, b = self.best_color(g, reg)
                if c is not None and (choice is None or g.nx * 5 + b > choice[0]):
                    choice = (g.nx * 5 + b, g, c)
            if choice:
                _, g, c = choice
                if a == "x":
                    self.place(g, c, x, y, z, g.nx, 2, "x")
                else:
                    self.place(g, c, x, y, z, 2, g.nx, "z")

    # ---- everything else
    def best_piece(self, x, y, z, sgx, sgz, strict, geoms, bridge_only=False, solid=True, need_link=False):
        cells, occ, run, visible = self.cells, self.occ, self.run, self.visible
        reg = cells[(x, y, z)]
        finish = self.t.regions.get(reg, {}).get("finish")
        run0 = run[(x, y, z)]
        # colors already next to this cell (same region): matching them turns
        # leftover colors into tidy bands instead of confetti
        near = set()
        for c in ((x - 1, y, z), (x + 1, y, z), (x, y, z - 1), (x, y, z + 1), (x, y - 1, z)):
            q = occ.get(c)
            if q is not None and cells.get(c) == reg:
                near.add(self.pieces[q].color)
        best = None
        only = None
        if solid and self.t.regions.get(reg, {}).get("solid") and self.prefs.get(reg)                 and (x, y, z) in visible:
            first = self.prefs[reg][0]
            if any(self.stock.count.get((g, first), 0) > 0 and g.h <= run0 for g, _ in geoms):
                only = first
        for g, colors in geoms:
            h = g.h
            if h > run0 or (g.shape == "tile" and run0 != 1):
                continue
            avail = [c for c in colors if self.stock.count.get((g, c), 0) > 0 and (only is None or c == only)]
            if not avail:
                continue
            # the piece grows from this cell in the sweep's direction (which staggers the seams
            # from layer to layer), or from one of its other corners if that's all that fits
            spots = {}
            for sx, sz in {(g.nx, g.nz), (g.nz, g.nx)}:
                for ax, az in ((sgx, sgz), (-sgx, sgz), (sgx, -sgz), (-sgx, -sgz)):
                    key = (sx, sz, x if ax > 0 else x - sx + 1, z if az > 0 else z - sz + 1)
                    spots.setdefault(key, 0 if (ax, az) == (sgx, sgz) else 2)
            for (sx, sz, mx, mz), off_sweep in spots.items():
                ok, mixed, vis = True, False, 0
                for i in range(sx):
                    for j in range(sz):
                        c = (mx + i, y, mz + j)
                        if c not in cells or c in occ or run[c] < h \
                                or (g.shape == "tile" and run[c] != 1):
                            ok = False
                            break
                        if c in visible or (mx + i, y + h - 1, mz + j) in visible:
                            vis += 1
                        if strict and not mixed:
                            for k in range(h):
                                if cells[(mx + i, y + k, mz + j)] != reg:
                                    mixed = True
                                    break
                    if not ok:
                        break
                if not ok or (mixed and h != 1):
                    continue
                top = [] if g.shape == "tile" else [(mx + i, mz + j) for i in range(sx) for j in range(sz)]
                links = self._links(mx, y, mz, sx, sz, h, top)
                if mixed or bridge_only:
                    # a plate may cross a color boundary, but only to tie two clusters together
                    if len({self.find(q) for q in links}) < 2:
                        continue
                if need_link and not any(self.grounded[self.find(q)] for q in links):
                    continue
                area = sx * sz
                vf = vis / area
                vis_cells, hid_cells = vis * h, (area - vis) * h
                # the color: every cell that shows wants the region's favourite; cells inside take
                # colors the outside can spare
                color, cs = None, -1e9
                for c in avail:
                    s = vis_cells * (self.bonus(reg, c) - RANK_BONUS[0]) * 1.2 \
                        + (16 if vis and c in near else 0) \
                        - hid_cells * self.reserved(c) * 12 - self.stock.min_look(g, c) * 6 * vf
                    if s > cs:
                        color, cs = c, s
                score = area * (h + 2) + cs + self.rng.random() * 3 - (6 if mixed else 0) - off_sweep
                score += self.link_score(links) if y > self.base_y else 0
                if len(links) == 1:
                    q = self.pieces[next(iter(links))]
                    if (q.x, q.z, q.sx, q.sz) == (mx, mz, sx, sz):
                        score -= 4
                if g.shape == "tile":
                    score += 8 if finish == "tile" else -3
                if best is None or score > best[0]:
                    best = (score, g, color, mx, mz, sx, sz, vis > 0)
        if best is None and only is not None:  # the first-choice color has nothing that fits here
            return self.best_piece(x, y, z, sgx, sgz, strict, geoms, bridge_only, False, need_link)
        return best

    def fill_pass(self):
        layers = defaultdict(list)
        for (x, y, z) in self.cells:
            if (x, y, z) not in self.occ:
                layers[y].append((x, z))
        for y in sorted(layers):
            li = y - self.base_y
            self.place_slopes(y)
            geoms = [(g, list(cs)) for g, cs in self.stock.items.items()
                     if g.shape not in ("slope", "ridge")]
            geoms.sort(key=lambda gc: -(gc[0].nx * gc[0].nz * gc[0].h))
            sgx = 1 if li % 2 == 0 else -1
            sgz = 1 if (li // 2) % 2 == 0 else -1
            # the outside first, so it gets the colors it wants while they last
            vis = self.visible
            if li % 2 == 0:
                order = sorted(layers[y], key=lambda p: ((p[0], y, p[1]) not in vis, p[0] * sgx, p[1] * sgz))
            else:
                order = sorted(layers[y], key=lambda p: ((p[0], y, p[1]) not in vis, p[1] * sgz, p[0] * sgx))
            # first anchor overhangs (cells with nothing below: wings, ledges, running boards)
            # to something solid, then lay pieces that tie separate clusters together, then
            # fill the rest
            overhang = {(x, z) for (x, z) in order if (x, y - 1, z) not in self.cells}
            # exposed tops (hoods, decks, roofs, wings) first get the biggest plates that fit
            # them in the right color, before small pieces chop them up
            roof = [(x, z) for (x, z) in order if (x, y + 1, z) not in self.cells
                    and (x, y, z) in self.visible and (x, z) not in overhang]
            big = [(g, cs) for g, cs in geoms if g.h == 1 and g.shape == "plate" and g.nx * g.nz >= 8]
            if roof and big and y > self.base_y:
                for (x, z) in roof:
                    if (x, y, z) in self.occ:
                        continue
                    b = self.best_piece(x, y, z, sgx, sgz, True, big)
                    if b and b[0] >= b[5] * b[6] * 2.5:          # all on-color, and tied in
                        _, g, color, mx, mz, sx, sz, vis = b
                        self.place(g, color, mx, y, mz, sx, sz, visible=vis)
            for strict, bridge, over in ((True, False, True), (False, False, True), (True, True, False),
                                         (True, False, False), (False, False, False)):
                if (bridge or over) and y == self.base_y:
                    continue
                for (x, z) in order:
                    if (x, y, z) in self.occ or (over and (x, z) not in overhang):
                        continue
                    b = self.best_piece(x, y, z, sgx, sgz, strict, geoms, bridge, need_link=over)
                    if b:
                        _, g, color, mx, mz, sx, sz, vis = b
                        self.place(g, color, mx, y, mz, sx, sz, visible=vis)

    def prune(self, keep_fixed=True):
        """Drop everything that isn't standing on the ground (directly or through other pieces).

        The blueprint's fixed pieces stay put between fill rounds (the next round may
        still tie them in); only the final prune lets go of them."""
        if not self.pieces:
            return 0
        comps = defaultdict(list)
        for i in range(len(self.pieces)):
            comps[self.find(i)].append(i)
        grounded = [c for r, c in comps.items() if self.grounded[r]]
        if grounded:
            main = max(len(c) for c in grounded)
            keep = {i for c in grounded if len(c) >= min(main, 3) or any(self.pieces[j].fixed for j in c)
                    for i in c}
        else:
            keep = set(max(comps.values(), key=len))
        if keep_fixed:
            keep |= {i for i, p in enumerate(self.pieces) if p.fixed}
        removed = 0
        kept = []
        for i, p in enumerate(self.pieces):
            if i in keep:
                kept.append(p)
            else:
                self.give_back(p)
                removed += 1
        self.pieces = kept
        self._reset_index()
        return removed

    def rip_up(self):
        """Loosen the edges of each hole so the next pass can lock the patch in."""
        holes = [c for c in self.cells if c not in self.occ]
        lift = set()
        for (x, y, z) in holes:
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                for dy in (0, -1, 1):
                    q = self.occ.get((x + dx, y + dy, z + dz))
                    if q is None or q in lift or self.pieces[q].fixed:
                        continue
                    p = self.pieces[q]
                    top = p.y + p.geom.h
                    covered = any(self.occ.get((sx, top, sz)) is not None for (sx, sz) in p.footprint())
                    if not covered:
                        lift.add(q)
        if not lift:
            return 0
        kept = []
        for i, p in enumerate(self.pieces):
            if i in lift:
                self.give_back(p)
            else:
                kept.append(p)
        self.pieces = kept
        self._reset_index()
        return len(lift)

    def filled(self):
        return sum(p.sx * p.sz * p.geom.h for p in self.pieces)

    def run_fill(self, rounds=4):
        self.fill_pass()
        self.prune()
        best = (self.filled(), list(self.pieces), self.stock.copy())
        for r in range(rounds):
            if len(self.occ) >= len(self.cells):
                break
            if r:
                self.rip_up()
                self.prune()
            self.fill_pass()
            self.prune()
            if self.filled() > best[0]:
                best = (self.filled(), list(self.pieces), self.stock.copy())
        if best[0] > self.filled():
            self.pieces, self.stock = best[1], best[2]
            self._reset_index()
        self.prune(keep_fixed=False)
