"""The voxel shape a blueprint asks for, and the pieces that end up in it.

Grid: x/z in studs, y in plates (a brick is 3 plates).  A model's front faces -z
(toward the viewer).  Each cell carries a region name ("body", "roof"...) so the
region can get its own color.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .parts import DIRS, Geom


class Target:
    def __init__(self):
        self.cells: dict[tuple[int, int, int], str] = {}
        # slope zones: front (downhill) row cell at the zone's bottom layer -> (dir, depth, height)
        self.slopes: dict[tuple[int, int, int], tuple] = {}
        self.ridges: dict[tuple[int, int, int], str] = {}  # first-row cell -> ridge axis
        self.regions: dict[str, dict] = {}
        self.fixed: list[Placed] = []   # special pieces the blueprint places itself
        self.decor: list[Decor] = []    # parts outside the grid (wheels, lamps, minifigs...)
        self.title = None               # override the blueprint's title / blurb
        self.blurb = None
        self.subtitle = ""
        self.notes: list[str] = []      # shown with the design ("wheels don't turn"...)
        self.prefs = None               # region colors, if the blueprint already chose them

    # ---- regions and cells
    def region(self, name, rgb=None, trans=False, finish=None, weight=1.0, solid=False, force=False,
               contrast=None):
        """rgb: color hint.  solid: only the first-choice color while it lasts.
        force: the hint came from the user, follow it closely.  contrast: region name
        whose color this one should stand out from (stripes, trim)."""
        self.regions[name] = {"rgb": rgb, "trans": trans, "finish": finish, "weight": weight,
                              "solid": solid, "force": force, "contrast": contrast}

    def box(self, x0, x1, y0, y1, z0, z1, region):
        for x in range(x0, x1):
            for y in range(y0, y1):
                for z in range(z0, z1):
                    self.cells[(x, y, z)] = region

    def column(self, xz, y0, y1, region):
        for (x, z) in xz:
            for y in range(y0, y1):
                self.cells[(x, y, z)] = region

    def clear(self, x0, x1, y0, y1, z0, z1):
        for x in range(x0, x1):
            for y in range(y0, y1):
                for z in range(z0, z1):
                    self.cells.pop((x, y, z), None)
                    self.slopes.pop((x, y, z), None)
                    self.ridges.pop((x, y, z), None)

    def slope(self, x, y, z, d, depth=2, h=3):
        """Ask for a slope falling toward d whose lowest row is at (x, z), bottom layer y."""
        self.slopes[(x, y, z)] = (d, depth, h)

    def fix(self, part, color, shape, x, y, z, sx, sz, h, region, face="", studs=True, special=True):
        """Reserve cells for a specific part the blueprint chose (a lamp brick, a curved slope...).
        face: grid direction its business side faces (slope down, side studs)."""
        g = Geom(shape, max(sx, sz), min(sx, sz), h) if shape != "slope" else \
            Geom("slope", sx if face in ("-z", "+z") else sz, sz if face in ("-z", "+z") else sx, h)
        p = Placed(g, part, color, x, y, z, sx, sz, face if shape == "slope" else "",
                   fixed=True, studs=studs, face=face, special=special)
        self.fixed.append(p)
        self.box(x, x + sx, y, y + h, z, z + sz, region)
        return p

    def mirror_z(self):
        """Flip front to back (z -> -z), so a blueprint can face the viewer (-z)."""
        flip = {"+z": "-z", "-z": "+z", "+x": "+x", "-x": "-x"}
        self.cells = {(x, y, -z): r for (x, y, z), r in self.cells.items()}
        self.slopes = {(x, y, -z): (flip[d], dep, h) for (x, y, z), (d, dep, h) in self.slopes.items()}
        self.ridges = {(x, y, -z - (1 if a == "x" else 0)): a for (x, y, z), a in self.ridges.items()}

    def bounds(self):
        xs = [c[0] for c in self.cells]
        ys = [c[1] for c in self.cells]
        zs = [c[2] for c in self.cells]
        return (min(xs), min(ys), min(zs), max(xs) + 1, max(ys) + 1, max(zs) + 1) if xs else (0,) * 6

    def visible_cells(self):
        """Cells with an open side or top (nobody looks at the bottom)."""
        cells = self.cells
        return {(x, y, z) for (x, y, z) in cells
                if (x + 1, y, z) not in cells or (x - 1, y, z) not in cells
                or (x, y, z + 1) not in cells or (x, y, z - 1) not in cells
                or (x, y + 1, z) not in cells}

    def fixed_cells(self):
        return {(p.x + i, p.y + k, p.z + j) for p in self.fixed
                for i in range(p.sx) for j in range(p.sz) for k in range(p.geom.h)}


def disc(cx, cz, r):
    R = int(math.ceil(r)) + 1
    return {(x, z) for x in range(int(cx) - R, int(cx) + R + 1) for z in range(int(cz) - R, int(cz) + R + 1)
            if (x + 0.5 - cx) ** 2 + (z + 0.5 - cz) ** 2 <= r * r}


def ring(cx, cz, r, thick=1.5):
    return disc(cx, cz, r) - disc(cx, cz, r - thick)


def outline(cells):
    """Cells of a 2D shape that touch the outside (8-neighbourhood), i.e. a watertight wall."""
    return {(x, z) for (x, z) in cells
            if any((x + dx, z + dz) not in cells for dx in (-1, 0, 1) for dz in (-1, 0, 1))}


@dataclass
class Placed:
    geom: Geom
    part: str
    color: int
    x: int
    y: int
    z: int
    sx: int
    sz: int
    dir: str = ""          # slope: downhill direction; ridge: ridge axis
    fixed: bool = False    # placed by the blueprint, not the filler
    studs: bool = True     # has studs on top
    face: str = ""         # special parts: grid direction their business side faces
    special: bool = False  # oriented from its LDraw geometry on export
    filed: object = None   # the stock geom a fixed piece was taken from (None = special stock)

    def footprint(self):
        return [(self.x + i, self.z + j) for i in range(self.sx) for j in range(self.sz)]

    def stud_cells(self):
        g = self.geom
        if not self.studs or g.shape in ("tile", "ridge"):
            return []
        if g.shape == "slope":
            dx, dz = DIRS[self.dir]
            fp = self.footprint()
            # studs only on the uphill (back) row
            if dx:
                bx = self.x if dx > 0 else self.x + self.sx - 1
                return [(x, z) for (x, z) in fp if x == bx]
            bz = self.z if dz > 0 else self.z + self.sz - 1
            return [(x, z) for (x, z) in fp if z == bz]
        return self.footprint()


@dataclass
class Decor:
    """A part outside the grid.

    kind "attach": the part's underside sits on point `at` (LDraw coords), its studs
        pointing along `out`, its local X along `along`; `lift` pushes it further out.
    kind "studs":  like attach, but `at` is taken from the host piece's studs facing `out`.
    kind "center": the middle of the part's body goes to `at`, its long axis along `out`.
    kind "box":    the middle of the part's body goes to `at`, rotated by `rot`.
    kind "place":  the part's origin goes to `at`, rotated by `rot` (minifig bits)."""
    part: str
    color: int
    kind: str
    at: tuple
    out: tuple = (0, -1, 0)
    along: tuple = (1, 0, 0)
    lift: float = 0.0
    rot: tuple = (1, 0, 0, 0, 1, 0, 0, 0, 1)
    host: tuple | None = None   # a grid cell; dropped if no fixed piece occupies it in the end
    last: bool = False          # show in the final build step
    file: str | None = None     # LDraw file, when it isn't simply the part number
    listed: bool = True         # count it in the parts list (False for sub-pieces of one part)


def ld(x, y, z):
    """Grid point (studs, plates, studs) -> LDraw point (LDU; +Y down, X mirrored, see export)."""
    return (-x * 20.0, -y * 8.0, z * 20.0)
