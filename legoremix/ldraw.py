"""Real part geometry from the LDraw parts library (library.ldraw.org).

Every LEGO part has an LDraw file: triangles and quads, plus references to
sub-files and shared primitives (studs, cylinders, ...).  We download the files
a model needs (once; they're cached in data/ldraw), flatten each part into one
mesh for the 3D viewer, and measure it:

* its bounding box, with and without the studs on top,
* where its studs are and which way they point (up = stackable, sideways = a
  "studs not on top" part that other pieces can clip onto),
* where its Technic pin/axle holes are.

Coordinates are LDraw units (LDU): 1 stud = 20 LDU, 1 plate = 8 LDU, and LDraw's
+Y axis points *down*."""
from __future__ import annotations

import base64
import json
import re
import struct
import threading
import zipfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

BASE = "https://library.ldraw.org/library/"
ROOT = Path(__file__).resolve().parent.parent / "data" / "ldraw"
UA = {"User-Agent": "legoremix/1.0 (LEGO parts viewer)"}
GEO_VERSION = 3  # bump to invalidate cached analyses

_PRIM_RE = re.compile(r"^(\d+-\d+|[a-z])")  # 4-4cyli.dat, box5.dat, stud.dat ... are primitives


def norm(name: str) -> str:
    return name.strip().lower().replace("\\", "/")


@dataclass
class PartGeo:
    name: str
    title: str
    positions: list          # [x, y, z, ...] deduplicated vertices (LDU)
    tris: dict               # color code (16 = the piece's own color) -> [i, j, k, ...]
    edges: list              # [i, j, ...] outline segments
    bbox: tuple              # (x0, y0, z0, x1, y1, z1) everything
    body: tuple              # same, without the studs sticking out
    studs: list = field(default_factory=list)  # [(x, y, z, dx, dy, dz)] male studs, pointing outward
    holes: list = field(default_factory=list)  # [(x, y, z, ax, ay, az, kind)] pin / axle holes

    # ---- helpers
    def studs_dir(self, d):
        return [s for s in self.studs if abs(s[3] - d[0]) < .1 and abs(s[4] - d[1]) < .1 and abs(s[5] - d[2]) < .1]

    @property
    def size(self):
        b = self.body
        return (b[3] - b[0], b[4] - b[1], b[5] - b[2])

    def mesh_payload(self):
        """Compact mesh for the viewer: int16 quarter-LDU positions, uint16/32 indices, base64."""
        q = [max(-32768, min(32767, round(v * 4))) for v in self.positions]
        big = len(self.positions) // 3 > 65535
        fmt = "I" if big else "H"

        def pack(idx):
            return base64.b64encode(struct.pack(f"<{len(idx)}{fmt}", *idx)).decode()
        return {"p": base64.b64encode(struct.pack(f"<{len(q)}h", *q)).decode(),
                "t": {str(c): pack(ix) for c, ix in self.tris.items() if ix},
                "e": pack(self.edges), "w": 4 if big else 2}

    def to_json(self):
        d = self.__dict__.copy()
        d["v"] = GEO_VERSION
        return d

    @classmethod
    def from_json(cls, d):
        d = dict(d)
        d.pop("v", None)
        d["tris"] = {int(k): v for k, v in d["tris"].items()}
        d["bbox"], d["body"] = tuple(d["bbox"]), tuple(d["body"])
        d["studs"] = [tuple(s) for s in d["studs"]]
        d["holes"] = [tuple(h) for h in d["holes"]]
        return cls(**d)


class Library:
    def __init__(self, root: Path = ROOT, online: bool = True, log=print):
        self.root = root
        self.lib = root / "lib"
        self.geo_dir = root / "geo"
        self.online = online
        self.log = log
        self._missing_file = root / "missing.txt"
        self.missing = set()
        if self._missing_file.exists():
            self.missing = set(self._missing_file.read_text(encoding="utf-8").split())
        self._text: dict[str, str | None] = {}
        self._geo: dict[str, PartGeo | None] = {}
        self._lock = threading.Lock()
        self._zip = None
        self._waiting = False
        self.failed = set()  # network errors this run (never cached as missing)
        self.requests = 0

    # ---- files
    def _urls(self, name):
        if name.startswith(("48/", "8/")) or _PRIM_RE.match(name) and not name.startswith("s/"):
            order = ("p", "parts")
        else:
            order = ("parts",)
        return [f"{BASE}{lib}/{d}/{name}" for lib in ("official", "unofficial") for d in order]

    def _zip_text(self, name):
        """Read from a local copy of LDraw's complete.zip, if the user put one in data/ldraw."""
        with self._lock:
            if self._zip is None:
                zp = self.root / "complete.zip"
                self._zip = False
                if zp.exists():
                    z = zipfile.ZipFile(zp)
                    self._zip = (z, {n.lower(): n for n in z.namelist()})
        if not self._zip:
            return None
        z, names = self._zip
        for d in ("ldraw/parts/", "ldraw/p/"):
            n = names.get(d + name)
            if n:
                with self._lock:
                    return z.read(n).decode("utf-8", errors="replace")
        return None

    def _get(self, url):
        """GET with LDraw's rate limit (60 requests a minute): wait and retry on 429."""
        for attempt in range(8):
            with self._lock:
                self.requests += 1
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code in (429, 503):
                    wait = int(e.headers.get("Retry-After") or 0) or 2 ** attempt
                    with self._lock:
                        if not self._waiting:
                            self._waiting = True
                            self.log(f"    (LDraw allows 60 downloads a minute: waiting {wait}s...)")
                    time.sleep(wait + 0.5)
                    with self._lock:
                        self._waiting = False
                    continue
                raise
        raise RuntimeError("LDraw library kept refusing requests (rate limit)")

    def text(self, name: str) -> str | None:
        name = norm(name)
        if name in self._text:
            return self._text[name]
        path = self.lib / name
        txt = None
        if path.exists():
            txt = path.read_text(encoding="utf-8", errors="replace")
        elif name not in self.missing:
            txt = self._zip_text(name)
        if txt is None and not path.exists() and name not in self.missing and self.online:
            for url in self._urls(name):
                raw = self._get(url)
                if raw is None:
                    continue
                txt = raw.decode("utf-8", errors="replace")
                if not txt.lstrip().startswith("0"):  # an HTML error page, not an LDraw file
                    txt = None
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(txt, encoding="utf-8")
                break
            if txt is None:
                with self._lock:
                    self.missing.add(name)
        with self._lock:
            self._text[name] = txt
        return txt

    @staticmethod
    def refs(txt):
        out = set()
        for line in txt.splitlines():
            t = line.split()
            if len(t) >= 15 and t[0] == "1":
                out.add(norm(" ".join(t[14:])))
        return out

    def ensure(self, names):
        """Download the given files and everything they reference."""
        todo = {norm(n) for n in names}
        seen = set()
        start = self.requests
        with ThreadPoolExecutor(3) as ex:
            while todo:
                batch = sorted(todo - seen)
                seen |= set(batch)
                nxt = set()
                for n, txt in zip(batch, ex.map(self._safe_text, batch)):
                    if txt:
                        nxt |= self.refs(txt)
                todo = nxt - seen
        self.save_missing()
        return self.requests - start

    def save_missing(self):
        self._missing_file.parent.mkdir(parents=True, exist_ok=True)
        self._missing_file.write_text("\n".join(sorted(self.missing)), encoding="utf-8")

    def _safe_text(self, n):
        try:
            return self.text(n)
        except Exception as e:  # network trouble: missing for this run only, never cached
            with self._lock:
                if not self.failed:
                    self.log(f"    (LDraw download failed: {e})")
                self.failed.add(n)
                self._text[n] = None
            return None

    def has(self, name):
        return self.text(name) is not None

    # ---- geometry
    def geo(self, name: str) -> PartGeo | None:
        name = norm(name)
        if name in self._geo:
            return self._geo[name]
        cache = self.geo_dir / (name.replace("/", "__") + ".json")
        g = None
        if cache.exists():
            try:
                d = json.loads(cache.read_text(encoding="utf-8"))
                if d.get("v") == GEO_VERSION:
                    g = PartGeo.from_json(d)
            except (ValueError, TypeError, KeyError):
                g = None
        if g is None and self.text(name) is not None:
            fl = _Flattener(self)
            g = fl.run(name)
            if g and not (fl.touched & self.failed):
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(g.to_json(), separators=(",", ":")), encoding="utf-8")
        self._geo[name] = g
        return g


# --------------------------------------------------------------------------- part numbers

def candidates(part: str, parents=()):
    """LDraw file names to try for a Rebrickable part number (they mostly agree)."""
    p = part.lower()
    out = [p]
    base = re.sub(r"(pr|pat|px|pb|ps)\d.*$", "", p)          # printed / patterned versions
    out.append(base)
    out += [q.lower() for q in parents]
    m = re.match(r"^(\d+)([a-z])$", base)                    # mould variants 3062b -> 3062
    if m:
        out.append(m.group(1))
    elif re.match(r"^\d+$", base):
        out += [base + "a", base + "b"]
    seen, res = set(), []
    for c in out:
        if c and c not in seen:
            seen.add(c)
            res.append(c + ".dat")
    return res


def resolve(lib: Library, part: str, parents=()):
    """The LDraw file for a Rebrickable part, or None."""
    for c in candidates(part, parents):
        if lib.has(c):
            return c
    return None


# --------------------------------------------------------------------------- flattening

def _mul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _app(M, t, p):
    return (M[0][0] * p[0] + M[0][1] * p[1] + M[0][2] * p[2] + t[0],
            M[1][0] * p[0] + M[1][1] * p[1] + M[1][2] * p[2] + t[1],
            M[2][0] * p[0] + M[2][1] * p[1] + M[2][2] * p[2] + t[2])


_STUD_NAME = re.compile(r"^(?:8/|48/)?stud[0-9a-z]*\.dat$")
_HOLE_NAMES = {"peghole.dat": "pin", "connhole.dat": "pin", "axlehole.dat": "axle", "axlehol2.dat": "axle",
               "axlehol3.dat": "axle"}


class _Flattener:
    def __init__(self, lib: Library):
        self.lib = lib
        self.vid = {}
        self.pos = []
        self.tris = {}
        self.edges = []
        self.studs = []
        self.holes = []
        self.all = [1e9, 1e9, 1e9, -1e9, -1e9, -1e9]
        self.body = [1e9, 1e9, 1e9, -1e9, -1e9, -1e9]
        self._male = {}
        self.touched = set()

    def _v(self, p, in_stud):
        key = (round(p[0], 2), round(p[1], 2), round(p[2], 2))
        i = self.vid.get(key)
        if i is None:
            i = self.vid[key] = len(self.pos) // 3
            self.pos.extend(key)
            for k in range(3):
                self.all[k] = min(self.all[k], key[k])
                self.all[k + 3] = max(self.all[k + 3], key[k])
                if not in_stud:
                    self.body[k] = min(self.body[k], key[k])
                    self.body[k + 3] = max(self.body[k + 3], key[k])
        elif not in_stud:
            for k in range(3):
                self.body[k] = min(self.body[k], key[k])
                self.body[k + 3] = max(self.body[k + 3], key[k])
        return i

    def is_male_stud(self, name):
        if name not in self._male:
            ok = False
            if _STUD_NAME.match(name):
                txt = self.lib.text(name) or ""
                title = txt.splitlines()[0][2:].strip() if txt else ""
                ok = bool(re.match(r"^~?Stud\b", title)) and not re.search(r"Tube|Groove|Anti", title)
            self._male[name] = ok
        return self._male[name]

    def run(self, name):
        txt = self.lib.text(name)
        title = txt.splitlines()[0][2:].strip() if txt and txt.startswith("0") else name
        I = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        self.walk(name, I, (0, 0, 0), 16, False, 0)
        if not self.pos:
            return None
        if self.body[0] > self.body[3]:
            self.body = list(self.all)
        r = lambda b: tuple(round(v, 2) for v in b)
        return PartGeo(name=name, title=title, positions=self.pos, tris=self.tris, edges=self.edges,
                       bbox=r(self.all), body=r(self.body), studs=self.studs, holes=self.holes)

    def walk(self, name, M, t, color, in_stud, depth):
        if depth > 24:
            return
        self.touched.add(name)
        txt = self.lib.text(name)
        if txt is None:
            return
        for line in txt.splitlines():
            tok = line.split()
            if not tok or tok[0] in ("0", "5"):
                continue
            try:
                kind = tok[0]
                c = int(tok[1]) if tok[1].lstrip("-").isdigit() else 16
                if c == 16:
                    c = color
                if kind == "1":
                    v = [float(x) for x in tok[2:14]]
                    sub = norm(" ".join(tok[14:]))
                    Ml = [[v[3], v[4], v[5]], [v[6], v[7], v[8]], [v[9], v[10], v[11]]]
                    M2 = _mul(M, Ml)
                    t2 = _app(M, t, v[0:3])
                    male = self.is_male_stud(sub)
                    if male and not in_stud:
                        up = _app(M2, (0, 0, 0), (0, -1, 0))
                        n = max(1e-9, sum(u * u for u in up) ** .5)
                        self.studs.append(tuple(round(x, 2) for x in t2) + tuple(round(u / n, 3) for u in up))
                    hk = _HOLE_NAMES.get(sub)
                    if hk and depth < 3:
                        ax = _app(M2, (0, 0, 0), (0, 1, 0))
                        n = max(1e-9, sum(u * u for u in ax) ** .5)
                        self.holes.append(tuple(round(x, 2) for x in t2) + tuple(round(u / n, 3) for u in ax)
                                          + (hk,))
                    self.walk(sub, M2, t2, c, in_stud or male, depth + 1)
                elif kind == "2":
                    v = [float(x) for x in tok[2:8]]
                    a = self._v(_app(M, t, v[0:3]), in_stud)
                    b = self._v(_app(M, t, v[3:6]), in_stud)
                    if a != b:
                        self.edges += [a, b]
                elif kind in ("3", "4"):
                    n = 3 if kind == "3" else 4
                    v = [float(x) for x in tok[2:2 + 3 * n]]
                    ids = [self._v(_app(M, t, v[3 * k:3 * k + 3]), in_stud) for k in range(n)]
                    key = 16 if c == 16 else c
                    lst = self.tris.setdefault(key, [])
                    lst += [ids[0], ids[1], ids[2]]
                    if n == 4:
                        lst += [ids[0], ids[2], ids[3]]
            except (ValueError, IndexError):
                continue


# --------------------------------------------------------------------------- shape facts

def downhill(g: PartGeo):
    """For a slope-like part: ('X+'|'X-'|'Z+'|'Z-', drop) = which way its top falls, or None.

    Compares the highest point near each end of the part along X and along Z."""
    xs, ys, zs = g.positions[0::3], g.positions[1::3], g.positions[2::3]
    b = g.body
    best = None
    for axis, lo, hi, name in ((xs, b[0], b[3], "X"), (zs, b[2], b[5], "Z")):
        span = hi - lo
        if span < 10:
            continue
        band = span * 0.2
        top_lo = min((y for a, y in zip(axis, ys) if a <= lo + band and y >= b[1] - 0.01), default=None)
        top_hi = min((y for a, y in zip(axis, ys) if a >= hi - band and y >= b[1] - 0.01), default=None)
        if top_lo is None or top_hi is None:
            continue
        drop = abs(top_lo - top_hi)  # LDraw +Y is down: the larger y end is the low end
        d = (name + "-") if top_lo > top_hi else (name + "+")
        if drop > 3 and (best is None or drop > best[1]):
            best = (d, drop)
    return best


def side_facing(g: PartGeo):
    """Direction ('X+'|'X-'|'Z+'|'Z-') most of a part's sideways studs point, or None."""
    count = {}
    for s in g.studs:
        dx, dy, dz = s[3], s[4], s[5]
        if abs(dy) > 0.5:
            continue
        d = ("X+" if dx > 0 else "X-") if abs(dx) > abs(dz) else ("Z+" if dz > 0 else "Z-")
        count[d] = count.get(d, 0) + 1
    return max(count, key=count.get) if count else None


def top_studs(g: PartGeo):
    return [s for s in g.studs if s[4] < -0.9]
