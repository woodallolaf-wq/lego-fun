#!/usr/bin/env python3
"""legoremix: give it a LEGO set and an idea, and it builds that idea from the set's pieces.

  python remix.py setup                              download the LEGO catalog (once, ~16 MB)
  python remix.py build 31387 "a cool sports car"    build an idea, open it in 3D (the main event)
  python remix.py ideas                              what it knows how to build
  python remix.py search "pirate ship"               find set numbers
  python remix.py show 31387                         what's in a set
  python remix.py match 31387                        official sets you can build from its pieces
  python remix.py alternates 31387                   fan-made alternate builds (needs a free API key)
  python remix.py app                                the same in a local web page

Ideas can name colors ("a black car with white stripes and gold wheels"), a size
("a small house"), things to add or leave off ("no wing", "with a driver"), and
functions that have to work ("wheels that turn"); otherwise nothing has to move.
Several sets can be combined (`build 31120 10698 "a robot"`), or use your own parts
list with --parts-csv mybricks.csv (columns: part, color, quantity).
"""
from __future__ import annotations

import argparse
import sys
import time
import webbrowser
from collections import Counter
from pathlib import Path

from legoremix import api, builder, catalog, export, intent, ldraw, matcher
from legoremix.objects import REGISTRY
from legoremix.pipeline import ideas_text, run_build
from legoremix.stock import Stock

ROOT = Path(__file__).resolve().parent


def load_pile(con, args) -> catalog.Inventory:
    inv = catalog.Inventory()
    for s in args.sets:
        catalog.load_set(con, inv, catalog.normalize_set_num(s))
    if getattr(args, "parts_csv", None):
        catalog.load_parts_csv(con, inv, args.parts_csv)
    if not inv.qty:
        sys.exit("Give at least one set number (e.g. 31120) or --parts-csv FILE.")
    return inv


def describe(inv):
    for s in inv.sources:
        extra = f"  ({s['year']}, {s['theme']})" if s.get("year") else ""
        print(f"  {s['set_num']:<12} {s['name']}{extra}")
    print(f"  {inv.total} pieces, {len(inv.qty)} unique part/color combinations")


def stock_summary(stock: Stock):
    names = {"brick": "Bricks", "plate": "Plates", "tile": "Tiles", "slope": "Slopes", "ridge": "Slopes"}
    by = Counter()
    for (g, _), n in stock.count.items():
        by[names[g.shape]] += n
    special = sum(stock.special.values())
    if special:
        by["Special parts"] += special
    return {"usable": stock.pieces() + special, "by_shape": dict(by.most_common())}


def print_matches(rows, ignore_color):
    if not rows:
        print("  No sets found.")
        return
    print(f"  {'set':<12} {'have':>6}  {'missing':>7}  {'pieces':>6}  name")
    for r in rows:
        print(f"  {r['set_num']:<12} {r['coverage'] * 100:5.1f}%  {r['missing']:>7}  {r['total']:>6}  "
              f"{r['name']} ({r['year']})")
    print(f"\n  ('have' = share of that set's pieces you own{', any color' if ignore_color else ', matching color'})")


# --------------------------------------------------------------------------- commands

def cmd_setup(args):
    catalog.setup(force=args.force)


def cmd_search(args):
    con = catalog.connect()
    rows = catalog.search_sets(con, " ".join(args.text), args.top)
    for r in rows:
        print(f"  {r['set_num']:<14} {r['num_parts']:>5} pcs  {r['year']}  {r['name']}  [{r['theme']}]")
    if not rows:
        print("  No matches.")


def cmd_show(args):
    con = catalog.connect()
    inv = load_pile(con, args)
    describe(inv)
    pinfo = catalog.part_info(con, [p for p, _ in inv.qty])
    cinfo = catalog.color_info(con)
    by_cat = Counter()
    for (p, _), n in inv.qty.items():
        by_cat[pinfo[p]["cat"] or "Unknown"] += n
    print("\n  By category:")
    for cat, n in by_cat.most_common():
        print(f"    {n:>5}  {cat}")
    stock = Stock.from_inventory(inv, pinfo, ldraw.Library(online=False))
    print(f"\n  The builder can use {stock.pieces()} of these pieces:")
    rows = sorted(stock.count.items(), key=lambda kv: (kv[0][0].shape, -kv[0][0].nx * kv[0][0].nz, -kv[1]))
    for (g, c), n in rows:
        if n:
            print(f"    {n:>4} x {g.label:<24} {cinfo.get(c, {}).get('name', c)}")


def cmd_match(args):
    con = catalog.connect()
    inv = load_pile(con, args)
    describe(inv)
    print("\nOfficial sets you could build from these pieces:\n")
    exclude = [s["set_num"] for s in inv.sources]
    rows = matcher.match_sets(con, inv, args.ignore_color, args.top, args.min_parts, exclude)
    print_matches(rows, args.ignore_color)
    if args.missing and rows:
        best = rows[0]
        need = matcher.missing_parts(con, inv, best["set_num"], args.ignore_color)
        print(f"\nTo build {best['set_num']} {best['name']} you'd still need:")
        for n in need[:40] or []:
            print(f"  {n['qty']:>3} x {n['name']} ({n['color']}) [{n['part']}]")
        if not need:
            print("  nothing, you have it all!")


def cmd_alternates(args):
    con = catalog.connect()
    key = api.api_key(args.api_key)
    if not key:
        sys.exit("Needs a free Rebrickable API key: https://rebrickable.com/api/\n"
                 "Then: set REBRICKABLE_API_KEY=yourkey   (or pass --api-key yourkey)")
    for s in args.sets:
        sn = catalog.normalize_set_num(s)
        st = catalog.get_set(con, sn)
        print(f"\nAlternate builds for {sn} {st['name'] if st else ''}:")
        try:
            rows = api.alternates(sn, key)
        except RuntimeError as e:
            sys.exit(str(e))
        for m in rows:
            print(f"  {m['set_num']:<12} {m['num_parts'] or '?':>5} pcs  {m['name']}  by {m['designer_name']}")
            print(f"  {'':<12} {m['moc_url']}")
        if not rows:
            print("  none listed")


def cmd_ideas(args):
    print(ideas_text())


def cmd_build(args):
    words = list(args.words)
    args.sets = []
    while words and _looks_like_set(words[0]):
        args.sets.append(words.pop(0))
    idea = " ".join(words).strip()
    con = catalog.connect()
    inv = load_pile(con, args)
    if not idea:
        sys.exit("Say what to build, e.g.  python remix.py build 31387 \"a cool sports car\"\n\n" + ideas_text())
    print("Pieces from:")
    describe(inv)
    label = "+".join(s["set_num"] for s in inv.sources)
    out = Path(args.out) if args.out else ROOT / "out" / export.slug(f"{label} {idea}")[:80]
    try:
        index, d, req = run_build(inv, idea, out, con, args.offline, args.seed)
    except ValueError as e:
        sys.exit(str(e))
    print(f"\nOpen: {index}")
    print(f"LDraw file (BrickLink Studio / LeoCAD / LDView): {index.parent / 'model.ldr'}")
    if not args.no_open:
        webbrowser.open(index.as_uri())


def cmd_app(args):
    from legoremix import app
    app.serve(args.port, open_browser=not args.no_open, offline=args.offline)


def main(argv=None):
    p = argparse.ArgumentParser(prog="legoremix", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="download the LEGO catalog from Rebrickable")
    s.add_argument("--force", action="store_true", help="re-download even if cached")
    s.set_defaults(fn=cmd_setup)

    s = sub.add_parser("search", help="find sets by name or number")
    s.add_argument("text", nargs="+")
    s.add_argument("--top", type=int, default=25)
    s.set_defaults(fn=cmd_search)

    def pile(sp):
        sp.add_argument("sets", nargs="*", help="set numbers, e.g. 31120 or 31120-1")
        sp.add_argument("--parts-csv", help="your own parts list (columns: part, color, quantity)")

    def match_opts(sp, color=True):
        if color:
            sp.add_argument("--ignore-color", action="store_true", help="match parts in any color")
        sp.add_argument("--top", type=int, default=25, help="how many sets to list")
        sp.add_argument("--min-parts", type=int, default=25, help="skip sets smaller than this")

    s = sub.add_parser("show", help="list a set's pieces and what the designer can use")
    pile(s)
    s.set_defaults(fn=cmd_show)

    s = sub.add_parser("match", help="official sets you can build from these pieces")
    pile(s)
    match_opts(s)
    s.add_argument("--missing", action="store_true", help="list what you'd need for the best match")
    s.set_defaults(fn=cmd_match)

    s = sub.add_parser("build", help="build an idea from a set's pieces and open it in 3D")
    s.add_argument("words", nargs="*", metavar="SET... IDEA",
                   help='set numbers, then what to build, e.g. 31387 "a cool sports car"')
    s.add_argument("--parts-csv", help="your own parts list (columns: part, color, quantity)")
    s.add_argument("--seed", default="1", help="change for a different take on the same idea")
    s.add_argument("--out", help="output folder (default: out/<set>-<idea>)")
    s.add_argument("--no-open", action="store_true", help="don't open the browser")
    s.add_argument("--offline", action="store_true",
                   help="don't download part shapes (uncached parts show as boxes)")
    s.set_defaults(fn=cmd_build)

    s = sub.add_parser("ideas", help="what the builder knows how to make")
    s.set_defaults(fn=cmd_ideas)

    s = sub.add_parser("app", help="a local web page: pick a set, type an idea, see it built")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-open", action="store_true", help="don't open the browser")
    s.add_argument("--offline", action="store_true", help="don't download part shapes")
    s.set_defaults(fn=cmd_app)

    s = sub.add_parser("alternates", help="fan-made alternate builds from Rebrickable (API key)")
    s.add_argument("sets", nargs="+")
    s.add_argument("--api-key")
    s.set_defaults(fn=cmd_alternates)

    args = p.parse_args(argv)
    args.fn(args)


def _looks_like_set(s):
    import re
    return bool(re.fullmatch(r"\d{3,7}(-\d+)?|[a-z]{0,6}\d{3,7}(-\d+)?", s.lower()))


if __name__ == "__main__":
    main()
