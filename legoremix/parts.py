"""What each part in a pile of LEGO is good for.

Every part gets one role:

* plain      bricks, plates, tiles and 45-degree slopes, recognised by name.
* stand-in   a special part shaped like a plain one (Technic bricks, rounded plates,
             round bricks, log bricks...), by name or measured from its LDraw shape.
             It can go wherever the plain part would; odd-looking ones carry a 'look'
             penalty so they end up inside the model, out of sight.
* profile    curved and sloped parts (curved slopes, cheese slopes...), measured from
             their LDraw shape: width across, depth down the slope, height, and which
             way the top falls.  Blueprints put them on noses, tails, roofs and fenders.
* feature    everything else (wheels, lamps, side-stud bricks, minifigures...), which
             blueprints pick on purpose by name and shape.

Grid units: x/z in studs, y in plates (a brick is 3 plates tall).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

B = 3  # plates per brick
DIRS = {"+x": (1, 0), "-x": (-1, 0), "+z": (0, 1), "-z": (0, -1)}


@dataclass(frozen=True)
class Geom:
    """A piece shape.  Bricks/plates/tiles: nx >= nz footprint.  Slopes: nx = width across
    the slope, nz = depth down it (a 45-degree 2xN slope is Geom('slope', N, 2, 3))."""
    shape: str  # brick | plate | tile | slope | ridge
    nx: int
    nz: int
    h: int      # plates

    @property
    def label(self):
        if self.shape == "ridge":
            return f"Double slope 2x{self.nx}"
        if self.shape == "slope":
            return f"Slope {self.nx}w x {self.nz}d x {self.h}p"
        tall = f"x{self.h / 3:g}" if self.shape == "brick" and self.h != 3 else ""
        return f"{self.shape.title()} {self.nz}x{self.nx}{tall}"


# --------------------------------------------------------------------------- by name

SIMPLE_RE = re.compile(
    r"^(Brick|Plate|Tile) (\d+) x (\d+)(?: x (\d+))?"
    r"(?: (?:with Groove|without Groove|without Bottom Tubes?.*|with Bottom Tube|with Inside Stud Holder))?$")
SLOPE_RE = re.compile(
    r"^(?:Brick Sloped|Slope) 45° 2 x (\d+)( Double)?"
    r"(?: (?:with Bottom Pin|without Bottom Pin|with Ovoid Bottom Pin|with Inside Stud Holder))?$")
BASIC_CATS = {3, 11, 14, 19}  # Bricks Sloped, Bricks, Plates, Tiles


def classify(name: str, cat_id) -> Geom | None:
    """Plain bricks, plates, tiles and 45-degree slopes."""
    if cat_id not in BASIC_CATS or not name:
        return None
    m = SIMPLE_RE.match(name)
    if m:
        kind, a, b, tall = m.groups()
        a, b = sorted((int(a), int(b)))
        if b > 16:
            return None
        if kind == "Brick":
            return Geom("brick", b, a, 3 * int(tall) if tall else 3)
        if tall:
            return None
        return Geom(kind.lower(), b, a, 1)
    m = SLOPE_RE.match(name)
    if m:
        return Geom("ridge" if m.group(2) else "slope", int(m.group(1)), 2, 3)
    return None


# (pattern, shape, a, b, h, look): stand-ins known by name; b None = the number in the name
_FILL = [
    (r"^Technic Brick 1 x (\d+) \[(?!.*Bottom Pin)", "brick", 1, None, 3, 1.0),
    (r"^Technic Plate 2 x (\d+) \[", "plate", 2, None, 1, 0.5),
    (r"^Brick Special 1 x (\d+) Palisade", "brick", 1, None, 3, 0.5),
    (r"^Brick Round 1 x 1 (?:Open Stud|with Hollow Stud|Solid Stud)", "brick", 1, 1, 3, 4.0),
    (r"^Plate Round 1 x 1(?: with (?:Solid|Open) Stud)?$", "plate", 1, 1, 1, 4.0),
    (r"^Plate Special 2 x 2 with 1 Pin Hole", "plate", 2, 2, 1, 0.5),
    (r"^Tile Special 1 x 2 Grille", "tile", 1, 2, 1, 1.5),
    (r"^Tile Round 1 x 1$", "tile", 1, 1, 1, 3.0),
    (r"^Tile Round 2 x 2(?: with Bottom Stud Holder)?$", "tile", 2, 2, 1, 4.0),
    (r"^Plate Round 2 x 2 with (?:Axle Hole|Rounded Bottom)", "plate", 2, 2, 1, 5.0),
    (r"^Brick Round 2 x 2(?: with Axle Hole| with Grille| \[Grill\])?(?: Type \d)?$", "brick", 2, 2, 3, 5.0),
    (r"^Plate Special 1 x (\d+) Rounded with \d Open Studs", "plate", 1, None, 1, 1.5),
]
_FILL = [(re.compile(p), *rest) for p, *rest in _FILL]


def fill_alternate(name: str):
    """(shape, nx, nz, h, look) if this special part is known (by name) to stand in for a plain one."""
    for rx, shape, a, b, h, look in _FILL:
        m = rx.match(name or "")
        if m:
            n = int(m.group(1)) if m.groups() else None
            x, z = (n if b is None else b), a
            if b is None and n is None:
                continue
            nx, nz = max(x, z), min(x, z)
            if nx > 16:
                return None
            return shape, nx, nz, h, look
    return None


# --------------------------------------------------------------------------- by shape

# never stand-ins, whatever their shape
_NOT_FILLER = re.compile(
    r"Minifig|Figure|Animal|Plant|Flag|Wheel|Tyre|Tire|Cable|Chain|Hose|Sticker|Baseplate|Torso|"
    r"\bLegs?\b|Hips|Hair|\bHat\b|Head|Helmet|Weapon|Equipment|Container|Chest|Barrel|Door|Fence|"
    r"Antenna|^Bar\b|Lever|Propeller|Rock|Turntable|Hinge Plate|Technic (?:Axle|Pin|Beam|Bush|Connector)|"
    r"Pneumatic|Tool|Separator|Launcher|Cannon|Boat|Windscreen|Panel|Tile", re.I)
_PROFILE_OK = re.compile(r"^(?:Brick (?:Curved|Sloped)|Slope)\b")
_PROFILE_NO = re.compile(r"Inverted|Arch|Double|Corner|Cutout|Pin|Hole|Round", re.I)


def _grid(v, unit, tol):
    n = round(v / unit)
    return n if n >= 1 and abs(v - n * unit) <= tol else None


def measure(g):
    """(nx, nz, h): the part's body in studs along LDraw X and Z and in plates, or None
    if it doesn't sit on the LEGO grid."""
    sx, sy, sz = g.size
    nx, nz, h = _grid(sx, 20, 2.5), _grid(sz, 20, 2.5), _grid(sy, 8, 1.2)
    return (nx, nz, h) if nx and nz and h else None


def _sticks_out(g, slack=2.5):
    """True if anything but top studs pokes out of the body box (clips, handles, side studs)."""
    b, bb = g.body, g.bbox
    return (bb[0] < b[0] - slack or bb[2] < b[2] - slack or bb[3] > b[3] + slack
            or bb[5] > b[5] + slack or bb[4] > b[4] + slack)


def side_studs(g):
    return [s for s in g.studs if abs(s[4]) < 0.5]


def top_studs(g):
    return [s for s in g.studs if s[4] < -0.9]


def stand_in(g, name: str):
    """(shape, nx, nz, h, look) for a special part that can stand in for a plain brick or
    plate: on the grid, studs on top, nothing sticking out, flat top."""
    from .ldraw import downhill
    if not g or _NOT_FILLER.search(name or ""):
        return None
    m = measure(g)
    if not m:
        return None
    nx, nz, h = m
    if max(nx, nz) > 16 or h > 12 or _sticks_out(g) or side_studs(g) or not top_studs(g):
        return None
    if downhill(g) and "Inverted" not in name:
        return None
    look = 8.0 if name.startswith("Wedge") else 6.0
    if re.match(r"^Plate Special \d+ x \d+ (?:with Groove|with Only|with \d Studs?|with 1 Stud)", name):
        look = 2.0
    elif re.match(r"^Brick Curved 1 x \d+ x 1 with Curved Top", name):
        look = 2.5
    return ("plate" if h == 1 else "brick"), max(nx, nz), min(nx, nz), h, look


def profile(g, name: str):
    """(w, d, h, studs, native_dir) for a curved or sloped part: width across the slope,
    depth down it (studs), height (plates), whether it has studs on top, and which way
    its top falls in LDraw coordinates ('Z-', 'X+', ...)."""
    from .ldraw import downhill
    if not g or not _PROFILE_OK.match(name or "") or _PROFILE_NO.search(name):
        return None
    dh = downhill(g)
    m = measure(g)
    if not dh or not m or side_studs(g) or _sticks_out(g):
        return None
    nx, nz, h = m
    along_x = dh[0][0] == "X"
    w, d = (nz, nx) if along_x else (nx, nz)
    if w > 8 or d > 8 or h > 8:
        return None
    return w, d, h, bool(top_studs(g)), dh[0]


# --------------------------------------------------------------------------- features

FAMILIES = {
    # bricks with studs on one side: they hold lights, grilles, hub caps and exhaust tips
    "snot1": re.compile(r"^Brick Special 1 x 1 with (?:Stud on 1 Side|Headlight)"),
    "snot2": re.compile(r"^Brick Special 1 x 2 with 2 Studs on 1 Side"),
    "snot4": re.compile(r"^Brick Special 1 x 2 x 1 2/3 with 4 Studs on 1 Side"),
    "snot8": re.compile(r"^Brick Special 1 x 2 x 1 2/3 with 8 Studs on 3 Sides"),
    "snot_tall1": re.compile(r"^Brick Special 1 x 1 x 1 2/3 with Studs on 1 Side"),
    # Technic bricks with pin holes (an axle turns freely in a pin hole)
    "pinbrick": re.compile(r"^Technic Brick 1 x (2|4|6|8) \["),
    "axle": re.compile(r"^Technic Axle (\d+)(?: Notched)?$"),
    # things that make a wheel when an axle goes through them
    "axlewheel": re.compile(r"^(?:Brick Round 2 x 2 .*Axle Hole|Plate Round 2 x 2 with Axle Hole)"),
    # real wheels and tyres
    "wheel": re.compile(r"^Wheel\b"),
    "tyre": re.compile(r"^(?:Tyre|Tire)\b"),
    # small round things: lamps, exhaust tips, lug nuts
    "light": re.compile(r"^(?:Plate Round 1 x 1(?: with (?:Solid|Open) Stud)?$|Tile Round 1 x 1$|Rock 1 x 1 Jewel"
                        r"|Brick Round 1 x 1 Open Stud)"),
    "round11": re.compile(r"^(?:Plate Round 1 x 1(?: with (?:Solid|Open) Stud)?|Tile Round 1 x 1)$"),
    "round22": re.compile(r"^(?:Brick Round 2 x 2(?: with Axle Hole| with Grille| \[Grill\])?|"
                          r"Plate Round 2 x 2(?: with Axle Hole.*| with Rounded Bottom.*)?|Tile (?:Special )?Round 2 x 2.*)$"),
    "grille": re.compile(r"^Tile Special 1 x 2 Grille"),
    "tile12": re.compile(r"^Tile 1 x 2(?: with Groove)?$"),
    "cone": re.compile(r"^Cone 1 x 1\b"),
    "steering": re.compile(r"^(?:Vehicle,? Steering Wheel|Steering Wheel|Technic Axle Connector Hub with 4 Bars|"
                           r"Boat,? Ship'?s? Wheel)"),
    "windscreen": re.compile(r"^Windscreen\b"),
    "wedge": re.compile(r"^Wedge Plate\b"),
}


def family(name: str):
    return [k for k, rx in FAMILIES.items() if rx.match(name or "")]


def axle_length(name):
    m = FAMILIES["axle"].match(name or "")
    return int(m.group(1)) if m else None
