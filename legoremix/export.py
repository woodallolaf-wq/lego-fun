"""Write a build out as an LDraw file and an interactive HTML page.

Every piece, plain or special, gets one LDraw placement (position + rotation)
computed here; the .ldr file and the 3D viewer both use it, and the viewer draws
each part with its real LDraw geometry (falling back to a box if the LDraw
library is unreachable)."""
from __future__ import annotations

import html
import json
import re
from collections import Counter
from pathlib import Path

from . import ldraw as L
from .parts import classify

ROT_I = (1, 0, 0, 0, 1, 0, 0, 0, 1)
ROT_90 = (0, 0, 1, 0, 1, 0, -1, 0, 0)
# rotations about LDraw's Y axis that turn a part facing -Z to face the given way
FACE_ROT = {
    "Z-": ROT_I,
    "Z+": (-1, 0, 0, 0, 1, 0, 0, 0, -1),
    "X+": (0, 0, -1, 0, 1, 0, 1, 0, 0),
    "X-": (0, 0, 1, 0, 1, 0, -1, 0, 0),
}
# grid directions -> LDraw directions.  Grid (x, y, z) maps to LDraw (-20x, -8y, 20z):
# a 180-degree turn about Z, so no mirror image, and the model's front (-z) faces LDraw's -Z.
GRID2LD = {"+x": "X-", "-x": "X+", "+z": "Z+", "-z": "Z-"}


def _fmt(v):
    v = round(v, 3)
    return str(int(v)) if v == int(v) else str(v)


def mmul(A, B):
    return tuple(sum(A[3 * i + k] * B[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))


def mT(A):
    return (A[0], A[3], A[6], A[1], A[4], A[7], A[2], A[5], A[8])


def mapply(R, v):
    return (R[0] * v[0] + R[1] * v[1] + R[2] * v[2],
            R[3] * v[0] + R[4] * v[1] + R[5] * v[2],
            R[6] * v[0] + R[7] * v[1] + R[8] * v[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(v):
    n = sum(x * x for x in v) ** .5 or 1
    return tuple(x / n for x in v)


def frame(c1, c2):
    """Rotation whose local X goes to c1 and local Y to c2 (both unit, perpendicular)."""
    c3 = _cross(c1, c2)
    return (c1[0], c2[0], c3[0], c1[1], c2[1], c3[1], c1[2], c2[2], c3[2])


def _center(b):
    return ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, (b[2] + b[5]) / 2)


class Placer:
    """LDraw placements for a design's pieces."""

    def __init__(self, lib: L.Library | None, parents=None):
        self.lib = lib
        self.parents = parents or {}
        self._file = {}

    def file(self, part):
        if part not in self._file:
            f = L.resolve(self.lib, part, self.parents.get(part, ())) if self.lib else None
            self._file[part] = f or (part.lower() + ".dat")
        return self._file[part]

    def geo(self, part):
        if not self.lib:
            return None
        f = self.file(part)
        return self.lib.geo(f) if self.lib.has(f) else None

    @staticmethod
    def default_body(p):
        g = p.geom
        if g.shape == "slope":
            return (-g.nx * 10, 0, -30, g.nx * 10, 24, 10)
        hx, hz = g.nx * 10, g.nz * 10
        return (-hx, 0, -hz, hx, g.h * 8, hz)

    def grid(self, p):
        """(position, rotation) for a piece on the grid."""
        g = p.geom
        center = (-(p.x + p.sx / 2) * 20, -(p.y + g.h / 2) * 8, (p.z + p.sz / 2) * 20)
        geo = self.geo(p.part)
        if g.shape == "slope" or (p.special and p.face):
            native = None
            if geo:
                native = (L.downhill(geo) or (None,))[0] if g.shape == "slope" else L.side_facing(geo)
            R = mmul(FACE_ROT[GRID2LD[p.face or p.dir]], mT(FACE_ROT[native or "Z-"]))
        elif g.shape == "ridge":
            R = ROT_I if p.dir == "x" else ROT_90
        else:
            if geo:
                ex, _, ez = geo.size
                long_x = ex >= ez - 0.5
            else:
                long_x = True  # a Geom's nx runs along LDraw X
            R = ROT_I if (p.sx >= p.sz) == long_x or p.sx == p.sz else ROT_90
        bc = mapply(R, _center(geo.body if geo else self.default_body(p)))
        return (center[0] - bc[0], center[1] - bc[1], center[2] - bc[2]), R

    def decor_file(self, d):
        return d.file or self.file(d.part)

    def host_studs(self, host, out):
        """World positions of the host piece's studs that point along `out`."""
        hp, hpos, hrot = host
        hg = self.geo(hp.part)
        pts = []
        if hg:
            for s in hg.studs:
                w = mapply(hrot, s[3:6])
                if sum(a * b for a, b in zip(w, out)) > 0.9:
                    pts.append(tuple(a + b for a, b in zip(mapply(hrot, s[:3]), hpos)))
        return pts

    def decor_all(self, d, host):
        """[(position, rotation)]: one for most decorations, one per stud for 'allstuds'."""
        if d.kind != "allstuds":
            return [self.decor(d, host)]
        pts = self.host_studs(host, _unit(d.out)) if host else []
        out = []
        for pt in pts or [d.at]:
            one = type(d)(**{**d.__dict__, "kind": "attach", "at": pt})
            out.append(self.decor(one, None))
        return out

    def decor(self, d, host):
        """(position, rotation) for a decoration; host = (piece, its position, rotation) or None."""
        if d.kind == "place":
            return d.at, tuple(d.rot)
        f = self.decor_file(d)
        geo = self.lib.geo(f) if self.lib and self.lib.has(f) else None
        at, out = d.at, _unit(d.out)
        along = d.along
        if d.kind == "box":
            R = tuple(d.rot)
            bc = mapply(R, _center(geo.body)) if geo else (0, 0, 0)
            return (at[0] - bc[0], at[1] - bc[1], at[2] - bc[2]), R
        if d.kind == "studs" and host:
            pts = self.host_studs(host, out)
            if pts:
                at = tuple(sum(c) / len(pts) for c in zip(*pts))
                if len(pts) > 1:
                    spread = [max(q[i] for q in pts) - min(q[i] for q in pts) for i in range(3)]
                    k = max(range(3), key=lambda i: spread[i])
                    along = tuple(1.0 if i == k else 0.0 for i in range(3))
        if abs(sum(a * b for a, b in zip(along, out))) > 0.9:   # along can't point the way the studs do
            along = (0, 1, 0) if abs(out[1]) < 0.9 else (1, 0, 0)
        if d.kind == "center":
            # the part's long axis goes along `out`
            size = geo.size if geo else (1, 0, 0)
            k = max(range(3), key=lambda i: size[i])
            axes = [(1, 0, 0), (0, 1, 0), (0, 0, 1)]
            if k == 0:
                R = frame(out, (0, 1, 0) if abs(out[1]) < .9 else (1, 0, 0))
            elif k == 1:
                c2 = out
                c1 = (0, 0, 1) if abs(out[2]) < .9 else (1, 0, 0)
                c1 = _unit(_cross(c2, _cross(c1, c2)))
                R = frame(c1, c2)
            else:
                c3 = out
                c2 = (0, 1, 0) if abs(out[1]) < .9 else (1, 0, 0)
                c1 = _cross(c2, c3)
                R = frame(c1, c2)
            del axes
            bc = mapply(R, _center(geo.body)) if geo else (0, 0, 0)
            return (at[0] - bc[0], at[1] - bc[1], at[2] - bc[2]), R
        # attach: underside on `at`, studs pointing `out`
        c2 = tuple(-x for x in out)                       # local +Y (down, into the host)
        a = _unit(tuple(x - sum(p * q for p, q in zip(along, c2)) * y for x, y in zip(along, c2)))
        R = frame(a, c2)
        ybot = geo.body[4] if geo else 8
        k = d.lift + ybot
        return (at[0] + out[0] * k, at[1] + out[1] * k, at[2] + out[2] * k), R


def placements(d, placer: Placer):
    """[(part, color, step, pos, rot, ldraw file, listed)] in build order."""
    layers = sorted({p.y for p in d.pieces})
    step = {y: i for i, y in enumerate(layers)}
    out, where = [], {}
    for p in sorted(d.pieces, key=lambda p: (p.y, p.z, p.x)):
        pos, rot = placer.grid(p)
        out.append((p.part, p.color, step[p.y], pos, rot, placer.file(p.part), True))
        if p.fixed:
            for i in range(p.sx):
                for j in range(p.sz):
                    for k in range(p.geom.h):
                        where[(p.x + i, p.y + k, p.z + j)] = (p, pos, rot)
    last = len(layers) - 1
    for dc in d.decor:
        host = where.get(dc.host) if dc.host else None
        s = last if dc.last or not host else step[host[0].y]
        for pos, rot in placer.decor_all(dc, host):
            out.append((dc.part, dc.color, s, pos, rot, placer.decor_file(dc), dc.listed))
    out.sort(key=lambda r: r[2])
    return out


def write_ldraw(rows, placer: Placer, path: Path, title: str):
    lines = [f"0 {title}", f"0 Name: {path.name}", "0 Author: legoremix (procedurally generated)",
             "0 !LICENSE Generated design, free to use", ""]
    cur = 0
    for part, color, step, pos, rot, f, _ in rows:
        while cur < step:
            lines.append("0 STEP")
            cur += 1
        nums = [*pos, *rot]
        lines.append(f"1 {color} " + " ".join(_fmt(n) for n in nums) + f" {f}")
    lines.append("0 STEP")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _is_plain(pinfo, part):
    info = pinfo.get(part, {})
    return classify(info.get("name"), info.get("part_cat_id")) is not None


def _part_rows(counts, pinfo, inv):
    return [{"part": part, "name": pinfo.get(part, {}).get("name", part), "color": color, "qty": n,
             "img": inv.img.get((part, color))}
            for (part, color), n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def write_build(out_dir: Path, inv, pinfo, cinfo, d, request, lib=None, parents=None, extra=None, log=print):
    """index.html (3D model, build steps, parts used, parts left over) and model.ldr."""
    out_dir.mkdir(parents=True, exist_ok=True)
    label = " + ".join(s["set_num"] for s in inv.sources)
    placer = Placer(lib, parents)
    if lib:
        files = sorted({placer.file(p.part) for p in d.pieces} | {placer.decor_file(x) for x in d.decor})
        n = lib.ensure(files)
        if n:
            log(f"  fetched {n} files from the LDraw parts library")
    rows = placements(d, placer)
    ldr = out_dir / "model.ldr"
    write_ldraw(rows, placer, ldr, f"{d.title} built from {label}: {request.text}")
    mesh_index, pieces = {}, []
    for part, color, step, pos, rot, f, _ in rows:
        if f not in mesh_index:
            mesh_index[f] = len(mesh_index)
        pieces.append([mesh_index[f], color, step, *[round(v, 2) for v in pos], *[round(v, 4) for v in rot]])
    used = Counter((r[0], r[1]) for r in rows if r[6])
    left = Counter({k: n - used.get(k, 0) for k, n in inv.qty.items() if n - used.get(k, 0) > 0})
    boxes = {placer.file(p.part): Placer.default_body(p) for p in d.pieces}
    meshes, fixed_colors = [], set()
    for f, _ in sorted(mesh_index.items(), key=lambda kv: kv[1]):
        g = lib.geo(f) if lib and lib.has(f) else None
        if g:
            m = g.mesh_payload()
            fixed_colors |= {int(c) for c in m["t"] if c != "16"}
            meshes.append(m)
        else:
            meshes.append({"box": list(boxes.get(f, (-10, 0, -10, 10, 8, 10)))})
    colors = {c for _, c in inv.qty} | {r[1] for r in rows} | fixed_colors
    data = {
        "label": label,
        "sources": inv.sources,
        "prompt": request.text,
        "understood": request.describe(),
        "unsupported": request.unsupported,
        "title": d.title,
        "blurb": d.blurb,
        "notes": d.notes,
        "size": d.size,
        "pieces": pieces,
        "steps": max((r[2] for r in rows), default=0) + 1,
        "count": sum(used.values()),
        "total": sum(inv.qty.values()),
        "special": sum(n for (part, _), n in used.items() if not _is_plain(pinfo, part)),
        "fill": round(d.ratio, 3),
        "coherence": round(d.coherence, 3),
        "used": _part_rows(used, pinfo, inv),
        "left": _part_rows(left, pinfo, inv),
        "ldr": ldr.name,
        "meshes": meshes,
        "colors": {str(c): cinfo[c] for c in colors if c in cinfo},
        **(extra or {}),
    }
    template = (Path(__file__).parent / "viewer.html").read_text(encoding="utf-8")
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    page = template.replace("__TITLE__", html.escape(f"{d.title} from {label}")).replace("/*__DATA__*/", blob)
    index = out_dir / "index.html"
    index.write_text(page, encoding="utf-8")
    return index
