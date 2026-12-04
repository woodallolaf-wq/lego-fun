"""Minifigures from the set: pick a whole one and pose it (standing or seated)."""
from __future__ import annotations

import re

from .shape import Decor

_FIG_ROT_LEGS_SEATED = (1, 0, 0, 0, 0, 1, 0, -1, 0)   # legs swung forward 90 degrees at the hip


def pick_minifig(stock, prefer=("Captain", "Driver", "Racer")):
    """A whole minifigure (torso, legs, head) whose parts are all still in the stock."""
    best = None
    for fig in stock.figs:
        names = [stock.names.get(p, "") for p, _, _ in fig["parts"]]
        if not any(n.startswith("Torso") for n in names) or not any("Hips" in n for n in names) \
                or not any(n.startswith("Minifig Head") for n in names):
            continue
        if not all(stock.has_part(p, c, q) for p, c, q in fig["parts"]):
            continue
        text = fig["name"] + " " + " ".join(names)
        score = sum(3 for w in prefer if w in text) + ("Hat" in text) - ("Skeleton" in text) * 5
        if best is None or score > best[0]:
            best = (score, fig)
    return best[1] if best else None


def minifig_decor(fig, stock, cinfo, origin, seated=True, host=None):
    """LDraw pieces for a minifigure standing (or sitting) with its neck at `origin` (LDraw coords),
    facing -Z.  Printed torsos and heads are drawn plain."""
    by_name = {v["name"].lower(): k for k, v in cinfo.items()}

    def color_named(text, default):
        return by_name.get(text.lower().strip(), default) if text else default

    out = []
    ox, oy, oz = origin
    I = (1, 0, 0, 0, 1, 0, 0, 0, 1)

    def put(part, color, file, x, y, z, rot=I, listed=True):
        out.append(Decor(part, color, "place", (ox + x, oy + y, oz + z), rot=rot, host=host, last=True,
                         file=file, listed=listed))

    for part, color, qty in fig["parts"]:
        name = stock.names.get(part, "")
        if name.startswith("Torso"):
            arms = re.search(r"([A-Z][a-z]+(?: [A-Z][a-z]+)?) Arms", name)
            hands = re.search(r"([A-Z][a-z]+(?: [A-Z][a-z]+)?) Hands", name)
            ac = color_named(arms.group(1) if arms else "", color)
            hc = color_named(hands.group(1) if hands else "", 14)
            if arms and "Arms and Hands" in name:
                hc = ac
            put(part, color, "973.dat", 0, 0, 0)
            put(part, ac, "3819.dat", 15.552, 9, 0, (0.985, 0.17, 0, -0.17, 0.985, 0, 0, 0, 1), False)
            put(part, ac, "3818.dat", -15.552, 9, 0, (0.985, -0.17, 0, 0.17, 0.985, 0, 0, 0, 1), False)
            hand_rot = (1, 0, 0, 0, 0.766, -0.643, 0, 0.643, 0.766)
            put(part, hc, "3820.dat", 23.6, 24.7, -9.8, hand_rot, False)
            put(part, hc, "3820.dat", -23.6, 24.7, -9.8, hand_rot, False)
        elif "Hips" in name or name.startswith("Leg"):
            legs = _FIG_ROT_LEGS_SEATED if seated else I
            put(part, color, "3815.dat", 0, 32, 0)
            put(part, color, "3816.dat", 0, 44, 0, legs, False)
            put(part, color, "3817.dat", 0, 44, 0, legs, False)
        elif name.startswith("Minifig Head"):
            put(part, color, None, 0, -24, 0)
        elif re.match(r"^(Hat|Hair|Minifig Hat|Minifig Hair)", name) or name.startswith("Hair and Hat"):
            put(part, color, None, 0, -24, 0)
        elif "Neckwear" in name:
            put(part, color, None, 0, 0, 0)
    return out
