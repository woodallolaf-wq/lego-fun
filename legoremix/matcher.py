"""Find official LEGO sets you can build (or nearly build) from a pile of parts."""
from __future__ import annotations

from .catalog import Inventory


def _canonical(con, part):
    r = con.execute("SELECT canon FROM canon WHERE part_num = ?", (part,)).fetchone()
    return r[0] if r else part


def match_sets(con, inv: Inventory, ignore_color=False, top=25, min_parts=25, exclude=(), min_unique=8):
    """Rank every official set by how much of it your parts cover.

    coverage = sum over its parts of min(needed, have) / total parts needed.
    Printed/patterned parts and mould variants count as the plain part.
    Sets with fewer than `min_unique` different parts (bulk packs of one brick)
    are skipped: they aren't really something to build."""
    mine: dict[tuple, int] = {}
    for (part, color), n in inv.qty.items():
        key = (_canonical(con, part),) if ignore_color else (_canonical(con, part), color)
        mine[key] = mine.get(key, 0) + n

    con.execute("DROP TABLE IF EXISTS temp.mine")
    if ignore_color:
        con.execute("CREATE TEMP TABLE mine (part TEXT PRIMARY KEY, qty INTEGER)")
        con.executemany("INSERT INTO mine VALUES (?,?)", [(k[0], v) for k, v in mine.items()])
        have_sql = """SELECT f.set_num, SUM(MIN(f.qty, m.qty)) AS have
                        FROM mine m JOIN flat_nc f ON f.part = m.part GROUP BY f.set_num"""
    else:
        con.execute("CREATE TEMP TABLE mine (part TEXT, color INTEGER, qty INTEGER, PRIMARY KEY (part, color))")
        con.executemany("INSERT INTO mine VALUES (?,?,?)", [(k[0], k[1], v) for k, v in mine.items()])
        have_sql = """SELECT f.set_num, SUM(MIN(f.qty, m.qty)) AS have
                        FROM mine m JOIN flat f ON f.part = m.part AND f.color_id = m.color
                       GROUP BY f.set_num"""

    excl = list(exclude) or ["-"]
    ph = ",".join("?" * len(excl))
    rows = con.execute(
        f"""WITH h AS ({have_sql})
            SELECT s.set_num, s.name, s.year, s.img_url, t.name AS theme, st.total, h.have,
                   1.0 * h.have / st.total AS coverage
              FROM h JOIN set_totals st ON st.set_num = h.set_num
                     JOIN sets s ON s.set_num = h.set_num
                     LEFT JOIN themes t ON t.id = s.theme_id
             WHERE st.total >= ? AND st.uniq >= ? AND s.set_num NOT IN ({ph})
             ORDER BY ROUND(coverage, 2) DESC, st.total DESC
             LIMIT ?""", (min_parts, min_unique, *excl, top)).fetchall()
    con.execute("DROP TABLE temp.mine")
    return [dict(r, missing=r["total"] - r["have"]) for r in rows]


def missing_parts(con, inv: Inventory, set_num: str, ignore_color=False):
    """What you'd still need to buy to build `set_num` from your parts."""
    mine: dict[tuple, int] = {}
    for (part, color), n in inv.qty.items():
        key = (_canonical(con, part),) if ignore_color else (_canonical(con, part), color)
        mine[key] = mine.get(key, 0) + n
    need = []
    table = "flat_nc" if ignore_color else "flat"
    cols = "part, NULL AS color_id, qty" if ignore_color else "part, color_id, qty"
    for r in con.execute(f"SELECT {cols} FROM {table} WHERE set_num = ?", (set_num,)):
        key = (r["part"],) if ignore_color else (r["part"], r["color_id"])
        short = r["qty"] - mine.get(key, 0)
        if short > 0:
            name = con.execute("SELECT name FROM parts WHERE part_num=?", (r["part"],)).fetchone()
            cname = con.execute("SELECT name FROM colors WHERE id=?", (r["color_id"],)).fetchone() \
                if r["color_id"] is not None else None
            need.append({"part": r["part"], "name": name[0] if name else r["part"],
                         "color": cname[0] if cname else "any color", "qty": short})
    return sorted(need, key=lambda d: -d["qty"])
