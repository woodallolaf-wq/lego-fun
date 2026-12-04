"""The main pipeline: a pile of pieces + an idea -> a built model on disk.  Used by the
command line (remix.py build) and the local web page (remix.py app)."""
from __future__ import annotations

import time
from pathlib import Path

from . import builder, catalog, export, intent, ldraw
from .objects import REGISTRY
from .stock import Stock


def ideas_text():
    lines = ["Things it knows how to build (name one in your idea):"]
    for ot in REGISTRY.values():
        styles = f"  styles: {', '.join(ot.styles)}" if ot.styles else ""
        lines.append(f"  {ot.title:<14} e.g. {', '.join(ot.words[:5])}{styles}")
    return "\n".join(lines)


def run_build(inv, idea, out, con=None, offline=False, seed="1", log=print):
    """Build an idea from a pile: returns (index.html path, design, request) or raises ValueError."""
    con = con or catalog.connect()
    pinfo = catalog.part_info(con, [p for p, _ in inv.qty])
    cinfo = catalog.color_info(con)
    req = intent.parse(idea, cinfo)
    if not req.kind:
        raise ValueError(f"I don't know how to build \"{idea}\" yet.\n{ideas_text()}")
    log(f"Idea: \"{idea}\"  ->  {req.describe()}")
    if req.unsupported:
        log(f"  (working {', '.join(req.unsupported)} can't be built yet; they'll be left out)")
    lib = ldraw.Library(online=not offline)
    files = sorted({ldraw.resolve(lib, p) or p.lower() + ".dat" for p, _ in inv.qty})
    n = lib.ensure(files)
    if n:
        log(f"  fetched {n} part shapes from the LDraw library (cached in data/ldraw)")
    stock = Stock.from_inventory(inv, pinfo, lib)
    log(f"  {stock.pieces()} pieces can shape the model (bricks, plates, tiles, slopes and curves); "
        f"{sum(stock.special.values())} are special parts it picks from by name and shape")
    t0 = time.time()
    d = builder.build(req, stock, cinfo, lib, seed=str(seed), log=log)
    if d is None or not d.pieces:
        raise ValueError(f"This set doesn't have enough suitable pieces for a {REGISTRY[req.kind].title.lower()}.")
    log(f"Built a {d.title.lower()} from {d.count} of the set's {inv.total} pieces "
        f"({d.ratio * 100:.0f}% solid, {d.coherence * 100:.0f}% of the outside on-color) in {time.time() - t0:.1f}s")
    index = export.write_build(Path(out), inv, pinfo, cinfo, d, req, lib=lib, log=log)
    return index, d, req
