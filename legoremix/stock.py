"""The pieces a design can use, sorted by role (see parts.py)."""
from __future__ import annotations

from collections import defaultdict

from . import parts
from .parts import Geom


class Stock:
    """Pieces available to the designer.

    items:   geom -> color -> {part: qty}   plain parts, stand-ins and profiles (slopes)
    special: (part, color) -> qty          features: wheels, lamps, side-stud bricks, ...
    """

    def __init__(self):
        self.items: dict[Geom, dict[int, dict[str, int]]] = {}
        self.count: dict[tuple[Geom, int], int] = {}
        self.look: dict[str, float] = {}       # part -> how odd it looks on a surface (0 = plain)
        self.studs: dict[str, bool] = {}       # slope parts: studs on top (the uphill row)?
        self.special: dict[tuple[str, int], int] = {}
        self.names: dict[str, str] = {}
        self.geom_of: dict[str, Geom | None] = {}
        self.figs: list[dict] = []

    # ---- building
    @classmethod
    def from_inventory(cls, inv, pinfo, lib=None):
        """Sort an inventory's parts.  With an LDraw library, special parts are also
        measured: curved/sloped parts become profiles, brick-shaped ones stand-ins."""
        st = cls()
        st.figs = list(getattr(inv, "figs", []))
        for (part, color), n in inv.qty.items():
            if n <= 0:
                continue
            info = pinfo.get(part) or {}
            name = info.get("name") or ""
            st.names[part] = name
            if part not in st.geom_of:
                st.geom_of[part] = st._classify(part, name, info.get("part_cat_id"), lib)
            g = st.geom_of[part]
            if g:
                st.items.setdefault(g, {}).setdefault(color, {})
                st.items[g][color][part] = st.items[g][color].get(part, 0) + n
                st.count[(g, color)] = st.count.get((g, color), 0) + n
            else:
                st.special[(part, color)] = st.special.get((part, color), 0) + n
        return st

    def _classify(self, part, name, cat, lib):
        g = parts.classify(name, cat)
        if g:
            if g.shape in ("slope", "ridge"):
                self.studs[part] = True
            return g
        alt = parts.fill_alternate(name)
        if alt:
            shape, nx, nz, h, look = alt
            self.look[part] = look
            return Geom(shape, nx, nz, h)
        if lib is None:
            return None
        from . import ldraw
        f = ldraw.resolve(lib, part)
        geo = lib.geo(f) if f and lib.has(f) else None
        if geo is None:
            return None
        pr = parts.profile(geo, name)
        if pr:
            w, d, h, studs, _ = pr
            self.studs[part] = studs
            return Geom("slope", w, d, h)
        si = parts.stand_in(geo, name)
        if si:
            shape, nx, nz, h, look = si
            self.look[part] = look
            return Geom(shape, nx, nz, h)
        return None

    def copy(self):
        st = Stock()
        st.items = {g: {c: dict(p) for c, p in cs.items()} for g, cs in self.items.items()}
        st.count = dict(self.count)
        st.look, st.studs, st.names, st.geom_of, st.figs = self.look, self.studs, self.names, self.geom_of, self.figs
        st.special = dict(self.special)
        return st

    # ---- taking and giving back
    def take(self, g, color, visible=True, part=None) -> str:
        parts_ = self.items[g][color]
        if part is None:
            # plain parts where they show, the odd ones (round, holes) inside the model
            sign = 1 if visible else -1
            look = self.look
            part = min(parts_, key=lambda q: (sign * look.get(q, 0), -parts_[q], q))
        parts_[part] -= 1
        if parts_[part] == 0:
            del parts_[part]
        self.count[(g, color)] -= 1
        return part

    def give(self, g, color, part):
        if g is None:
            self.special[(part, color)] = self.special.get((part, color), 0) + 1
            return
        self.items.setdefault(g, {}).setdefault(color, {})
        self.items[g][color][part] = self.items[g][color].get(part, 0) + 1
        self.count[(g, color)] = self.count.get((g, color), 0) + 1

    def qty(self, part, color):
        """How many of a specific part/color are left, wherever it is filed."""
        have = self.special.get((part, color), 0)
        g = self.geom_of.get(part)
        if g:
            have += self.items.get(g, {}).get(color, {}).get(part, 0)
        return have

    def has_part(self, part, color, n=1):
        return self.qty(part, color) >= n

    def take_part(self, part, color):
        """Take one specific part.  Returns the geom it was filed under (None = special)."""
        if self.special.get((part, color), 0) > 0:
            self.special[(part, color)] -= 1
            return None
        g = self.geom_of.get(part)
        if g and self.items.get(g, {}).get(color, {}).get(part, 0) > 0:
            self.take(g, color, part=part)
            return g
        raise KeyError((part, color))

    # ---- looking things up
    def find(self, fam=None, test=None):
        """[(part, color, qty)] of parts in a family (parts.FAMILIES) or passing test(name),
        most plentiful first."""
        rx = parts.FAMILIES[fam] if fam else None
        out = defaultdict(int)
        for (part, color), n in self.special.items():
            out[(part, color)] += n
        for g, cs in self.items.items():
            for color, ps in cs.items():
                for part, n in ps.items():
                    out[(part, color)] += n
        rows = []
        for (part, color), n in out.items():
            name = self.names.get(part, "")
            if n > 0 and (rx is None or rx.match(name)) and (test is None or test(name)):
                rows.append((part, color, n))
        return sorted(rows, key=lambda r: (-r[2], r[0], r[1]))

    def colors_of(self, g):
        return [c for c in self.items.get(g, {}) if self.count.get((g, c), 0) > 0]

    def min_look(self, g, color):
        return min((self.look.get(q, 0) for q in self.items[g][color]), default=0)

    def pieces(self):
        """Pieces the filler can use (plain, stand-ins, profiles)."""
        return sum(self.count.values())

    def total(self):
        return self.pieces() + sum(self.special.values())

    def volume(self, color=None):
        return sum(g.nx * g.nz * g.h * n for (g, c), n in self.count.items()
                   if n > 0 and g.shape not in ("slope", "ridge") and (color is None or c == color))

    def volume_by_color(self):
        out = defaultdict(int)
        for (g, c), n in self.count.items():
            if n > 0 and g.shape not in ("slope", "ridge"):
                out[c] += g.nx * g.nz * g.h * n
        return out
