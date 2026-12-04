"""Local LEGO catalog built from Rebrickable's free CSV downloads.

`setup()` downloads the dumps once (~40 MB) into a SQLite database.  After that
everything works offline.  Data: https://rebrickable.com/downloads/
"""
from __future__ import annotations

import csv
import io
import gzip
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

BASE_URL = "https://cdn.rebrickable.com/media/downloads/"
USER_AGENT = "legoremix/1.0"

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "catalog.db"

csv.field_size_limit(10_000_000)


def _bool(v):
    return 1 if v in ("True", "t", "1", "true") else 0


def _int(v):
    return int(v) if v not in ("", None) else None


def _str(v):
    return v if v != "" else None


# table -> (column definitions, [(csv column, converter)], extra index statements)
TABLES = {
    "colors": ("id INTEGER PRIMARY KEY, name TEXT, rgb TEXT, is_trans INTEGER",
               [("id", _int), ("name", _str), ("rgb", _str), ("is_trans", _bool)], []),
    "themes": ("id INTEGER PRIMARY KEY, name TEXT, parent_id INTEGER",
               [("id", _int), ("name", _str), ("parent_id", _int)], []),
    "part_categories": ("id INTEGER PRIMARY KEY, name TEXT",
                        [("id", _int), ("name", _str)], []),
    "parts": ("part_num TEXT PRIMARY KEY, name TEXT, part_cat_id INTEGER",
              [("part_num", _str), ("name", _str), ("part_cat_id", _int)], []),
    "part_relationships": ("rel_type TEXT, child_part_num TEXT, parent_part_num TEXT",
                           [("rel_type", _str), ("child_part_num", _str), ("parent_part_num", _str)], []),
    "sets": ("set_num TEXT PRIMARY KEY, name TEXT, year INTEGER, theme_id INTEGER, num_parts INTEGER, img_url TEXT",
             [("set_num", _str), ("name", _str), ("year", _int), ("theme_id", _int),
              ("num_parts", _int), ("img_url", _str)], []),
    "minifigs": ("fig_num TEXT PRIMARY KEY, name TEXT, num_parts INTEGER, img_url TEXT",
                 [("fig_num", _str), ("name", _str), ("num_parts", _int), ("img_url", _str)], []),
    "inventories": ("id INTEGER PRIMARY KEY, version INTEGER, set_num TEXT",
                    [("id", _int), ("version", _int), ("set_num", _str)],
                    ["CREATE INDEX ix_inv_set ON inventories(set_num)"]),
    "inventory_parts": ("inventory_id INTEGER, part_num TEXT, color_id INTEGER, quantity INTEGER, "
                        "is_spare INTEGER, img_url TEXT",
                        [("inventory_id", _int), ("part_num", _str), ("color_id", _int),
                         ("quantity", _int), ("is_spare", _bool), ("img_url", _str)],
                        ["CREATE INDEX ix_ip_inv ON inventory_parts(inventory_id)"]),
    "inventory_minifigs": ("inventory_id INTEGER, fig_num TEXT, quantity INTEGER",
                           [("inventory_id", _int), ("fig_num", _str), ("quantity", _int)],
                           ["CREATE INDEX ix_im_inv ON inventory_minifigs(inventory_id)"]),
    "inventory_sets": ("inventory_id INTEGER, set_num TEXT, quantity INTEGER",
                       [("inventory_id", _int), ("set_num", _str), ("quantity", _int)],
                       ["CREATE INDEX ix_is_inv ON inventory_sets(inventory_id)"]),
}

def _parts_sql(one_set: bool) -> str:
    """A set's own parts, the parts of its minifigs, and the parts of any sets
    packed inside it (one level deep, which covers multipacks and bundles).

    CROSS JOIN pins SQLite's join order so every step is an index lookup."""
    cols = "ip.part_num, ip.color_id, {qty} AS qty, ip.img_url" if one_set else \
        "li.set_num AS set_num, ip.part_num, ip.color_id, {qty} AS qty"
    where = " WHERE li.set_num = :s" if one_set else ""
    parts = "CROSS JOIN inventory_parts ip ON ip.inventory_id = {inv}.inv_id AND ip.is_spare = 0"
    figs = ("CROSS JOIN inventory_minifigs im ON im.inventory_id = {inv}.inv_id "
            "CROSS JOIN latest_inv fi ON fi.set_num = im.fig_num")
    subs = ("CROSS JOIN inventory_sets iset ON iset.inventory_id = li.inv_id "
            "CROSS JOIN latest_inv ci ON ci.set_num = iset.set_num")
    branches = [
        ("ip.quantity", "", "li"),
        ("ip.quantity * im.quantity", figs.format(inv="li"), "fi"),
        ("ip.quantity * iset.quantity", subs, "ci"),
        ("ip.quantity * im.quantity * iset.quantity", subs + " " + figs.format(inv="ci"), "fi"),
    ]
    return "\nUNION ALL\n".join(
        f"SELECT {cols.format(qty=q)} FROM latest_inv li {joins} {parts.format(inv=inv)}{where}"
        for q, joins, inv in branches)


_SET_PARTS_SQL = _parts_sql(True)


def _download(name: str, dest: Path) -> None:
    url = f"{BASE_URL}{name}.csv.gz"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while chunk := r.read(1 << 16):
            f.write(chunk)
            got += len(chunk)
            if total:
                print(f"\r  {name:<20} {got / 1e6:6.1f} / {total / 1e6:.1f} MB", end="", flush=True)
    print(f"\r  {name:<20} done{' ' * 30}")


def setup(force: bool = False) -> Path:
    """Download the Rebrickable catalog and build the local database."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    raw = DATA_DIR / "raw"
    raw.mkdir(exist_ok=True)
    print("Downloading Rebrickable catalog...")
    for name in TABLES:
        dest = raw / f"{name}.csv.gz"
        if force or not dest.exists():
            _download(name, dest)
        else:
            print(f"  {name:<20} cached")

    tmp = DB_PATH.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    print("Building database...")
    for name, (cols, fields, indexes) in TABLES.items():
        t0 = time.time()
        con.execute(f"CREATE TABLE {name} ({cols})")
        with gzip.open(raw / f"{name}.csv.gz", "rt", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            rows = (tuple(conv(rec.get(col, "")) for col, conv in fields) for rec in reader)
            ph = ",".join("?" * len(fields))
            con.executemany(f"INSERT OR IGNORE INTO {name} VALUES ({ph})", rows)
        for ix in indexes:
            con.execute(ix)
        n = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"  {name:<20} {n:>9,} rows  ({time.time() - t0:.1f}s)")
    _build_derived(con)
    con.commit()
    con.close()
    if DB_PATH.exists():
        DB_PATH.unlink()
    tmp.rename(DB_PATH)
    print(f"Catalog ready: {DB_PATH}")
    return DB_PATH


def _build_derived(con: sqlite3.Connection) -> None:
    print("  indexing for set matching...")
    # Newest inventory version of every set and minifig.
    con.execute("""CREATE TABLE latest_inv AS
                   SELECT set_num, id AS inv_id, MAX(version) AS version
                     FROM inventories GROUP BY set_num""")
    con.execute("CREATE UNIQUE INDEX ix_li ON latest_inv(set_num)")

    # Canonical part numbers: printed / patterned versions and mould variants
    # count as the plain part, so a printed tile can stand in for a plain one.
    rel = {}
    for child, parent in con.execute(
            "SELECT child_part_num, parent_part_num FROM part_relationships WHERE rel_type IN ('P','T','M')"):
        rel.setdefault(child, parent)
    canon = {}
    for child in rel:
        p, seen = rel[child], {child}
        while p in rel and p not in seen:
            seen.add(p)
            p = rel[p]
        canon[child] = p
    con.execute("CREATE TABLE canon (part_num TEXT PRIMARY KEY, canon TEXT)")
    con.executemany("INSERT INTO canon VALUES (?,?)", canon.items())

    con.execute("CREATE TEMP TABLE raw AS " + _parts_sql(False))
    con.execute("""CREATE TABLE flat AS
                   SELECT r.set_num, COALESCE(c.canon, r.part_num) AS part, r.color_id, SUM(r.qty) AS qty
                     FROM raw r LEFT JOIN canon c ON c.part_num = r.part_num
                    WHERE r.set_num IN (SELECT set_num FROM sets)
                    GROUP BY 1, 2, 3""")
    con.execute("CREATE INDEX ix_flat_pc ON flat(part, color_id)")
    con.execute("CREATE INDEX ix_flat_set ON flat(set_num)")
    con.execute("""CREATE TABLE flat_nc AS
                   SELECT set_num, part, SUM(qty) AS qty FROM flat GROUP BY set_num, part""")
    con.execute("CREATE INDEX ix_flatnc_p ON flat_nc(part)")
    con.execute("""CREATE TABLE set_totals AS
                   SELECT set_num, SUM(qty) AS total, COUNT(DISTINCT part) AS uniq
                     FROM flat GROUP BY set_num""")
    con.execute("CREATE UNIQUE INDEX ix_st ON set_totals(set_num)")
    con.execute("DROP TABLE raw")


def connect() -> sqlite3.Connection:
    if not DB_PATH.exists():
        sys.exit("No catalog yet. Run:  python remix.py setup")
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def normalize_set_num(s: str) -> str:
    s = s.strip()
    return s if "-" in s else f"{s}-1"


def get_set(con, set_num: str):
    return con.execute(
        """SELECT s.*, t.name AS theme FROM sets s LEFT JOIN themes t ON t.id = s.theme_id
            WHERE s.set_num = ?""", (set_num,)).fetchone()


def search_sets(con, text: str, limit: int = 25):
    like = f"%{text}%"
    return con.execute(
        """SELECT s.set_num, s.name, s.year, s.num_parts, s.img_url, t.name AS theme
             FROM sets s LEFT JOIN themes t ON t.id = s.theme_id
            WHERE s.name LIKE ? OR s.set_num LIKE ?
            ORDER BY s.num_parts DESC LIMIT ?""", (like, like, limit)).fetchall()


class Inventory:
    """A pile of parts: {(part_num, color_id): qty} plus display metadata."""

    def __init__(self):
        self.qty: dict[tuple[str, int], int] = {}
        self.img: dict[tuple[str, int], str] = {}
        self.sources: list[dict] = []
        self.figs: list[dict] = []  # minifigures: {"fig_num", "name", "parts": [(part, color, qty)]}

    def add(self, part, color, n, img=None):
        key = (part, int(color))
        self.qty[key] = self.qty.get(key, 0) + int(n)
        if img and key not in self.img:
            self.img[key] = img

    @property
    def total(self):
        return sum(self.qty.values())


def load_set(con, inv: Inventory, set_num: str) -> None:
    s = get_set(con, set_num)
    if s is None:
        hits = search_sets(con, set_num.split("-")[0], 5)
        hint = "".join(f"\n   {h['set_num']:<12} {h['name']}" for h in hits)
        sys.exit(f"Set {set_num} not found in the catalog." + (f" Did you mean:{hint}" if hint else ""))
    rows = con.execute(_SET_PARTS_SQL, {"s": set_num}).fetchall()
    if not rows:
        sys.exit(f"Set {set_num} ({s['name']}) has no parts inventory in the catalog.")
    for r in rows:
        inv.add(r["part_num"], r["color_id"], r["qty"], r["img_url"])
    inv.figs += set_minifigs(con, set_num)
    inv.sources.append({"set_num": s["set_num"], "name": s["name"], "year": s["year"],
                        "theme": s["theme"], "num_parts": s["num_parts"], "img_url": s["img_url"]})


def set_minifigs(con, set_num: str):
    """The minifigures in a set and the parts each is made of."""
    figs = []
    rows = con.execute(
        "SELECT im.fig_num, m.name, im.quantity, fi.inv_id FROM latest_inv li "
        "JOIN inventory_minifigs im ON im.inventory_id = li.inv_id "
        "JOIN minifigs m ON m.fig_num = im.fig_num "
        "JOIN latest_inv fi ON fi.set_num = im.fig_num WHERE li.set_num = ?", (set_num,)).fetchall()
    for fig_num, name, qty, inv_id in rows:
        parts = [(r[0], r[1], r[2]) for r in con.execute(
            "SELECT part_num, color_id, quantity FROM inventory_parts WHERE inventory_id = ? AND is_spare = 0",
            (inv_id,))]
        figs += [{"fig_num": fig_num, "name": name, "parts": parts}] * qty
    return figs


def load_parts_csv(con, inv: Inventory, path: str, text: str | None = None) -> None:
    """Read a parts list exported from Rebrickable / BrickLink style CSV.

    Accepts headers like Part/part_num, Color/color_id, Quantity/qty.
    Colors must be Rebrickable color ids (or names, which are looked up).
    text: the file's contents (an upload); path is then only its name."""
    by_name = {r["name"].lower(): r["id"] for r in con.execute("SELECT id, name FROM colors")}
    src = io.StringIO(text.lstrip("﻿"), newline="") if text is not None else         open(path, newline="", encoding="utf-8-sig")
    with src as f:
        reader = csv.DictReader(f)
        cols = {c.lower().strip(): c for c in reader.fieldnames or []}

        def pick(*names):
            for n in names:
                if n in cols:
                    return cols[n]
            sys.exit(f"{path}: needs a column named one of {names}")

        cp, cc, cq = pick("part", "part_num", "partnum"), pick("color", "color_id", "colour"), \
            pick("quantity", "qty", "count")
        spare = cols.get("is spare") or cols.get("is_spare")
        n = 0
        for rec in reader:
            if spare and rec[spare].strip().lower() in ("true", "1", "yes", "t"):
                continue
            color = rec[cc].strip()
            color = int(color) if color.lstrip("-").isdigit() else by_name.get(color.lower())
            qty = (rec[cq] or "0").strip()
            if color is None or not rec[cp].strip() or not qty.isdigit() or int(qty) <= 0:
                continue
            inv.add(rec[cp].strip(), color, int(qty))
            n += 1
    # fill in images where we can
    for (part, color) in inv.qty:
        if (part, color) not in inv.img:
            r = con.execute("SELECT img_url FROM inventory_parts WHERE part_num=? AND color_id=? "
                            "AND img_url IS NOT NULL LIMIT 1", (part, color)).fetchone()
            if r:
                inv.img[(part, color)] = r[0]
    inv.sources.append({"set_num": Path(path).name, "name": f"Custom parts list ({n} lines)",
                        "year": None, "theme": None, "num_parts": inv.total, "img_url": None})


def part_info(con, part_nums):
    out = {}
    for p in set(part_nums):
        r = con.execute("""SELECT p.name, p.part_cat_id, c.name AS cat FROM parts p
                           LEFT JOIN part_categories c ON c.id = p.part_cat_id WHERE p.part_num = ?""",
                        (p,)).fetchone()
        out[p] = dict(r) if r else {"name": p, "part_cat_id": None, "cat": "Unknown"}
    return out


def color_info(con):
    return {r["id"]: {"name": r["name"], "rgb": r["rgb"], "trans": bool(r["is_trans"])}
            for r in con.execute("SELECT * FROM colors")}
