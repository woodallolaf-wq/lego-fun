"""Things the builder knows how to make, and how to recognise them in an idea.

Each object type is a blueprint function `fn(spec) -> Target | None` registered with
the words people use for it.  spec.size is a scale (the builder tries several and
keeps the one that uses the most pieces while still looking right)."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

REGISTRY: dict[str, "ObjectType"] = {}


@dataclass
class ObjectType:
    key: str
    title: str
    blurb: str
    fn: object
    words: tuple
    sizes: list
    styles: dict = field(default_factory=dict)   # style -> words that ask for it


@dataclass
class Spec:
    """Everything a blueprint gets."""
    size: int
    rng: random.Random
    stock: object = None      # a copy: blueprints take the special parts they place from it
    lib: object = None        # LDraw library (part shapes), may be None
    cinfo: dict = None        # color table
    request: object = None    # the parsed idea (intent.Request)
    choose_colors: object = None  # fn(target) -> region color preferences (for blueprints that need them early)


def register(key, title, blurb, words=(), sizes=range(4, 20), styles=None):
    def deco(fn):
        REGISTRY[key] = ObjectType(key, title, blurb, fn, tuple(words), list(sizes), dict(styles or {}))
        return fn
    return deco


from . import classic, car  # noqa: E402,F401  (registers the blueprints)
