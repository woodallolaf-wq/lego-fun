"""Turn an idea ("a black sports car with white stripes and gold wheels") into a Request:
what to build, in what style and colors, what to add or leave off, and which
functions (if any) have to work."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import colors as C
from .objects import REGISTRY

FEATURES = {
    "stripes": ("stripe", "stripes", "striped", "racing stripe", "racing stripes"),
    "wing": ("wing", "spoiler", "rear wing"),
    "driver": ("driver", "minifig", "minifigure", "minifigures", "figure", "pilot", "crew"),
    "passenger": ("passenger", "passengers"),
    "humps": ("fairing", "fairings", "headrest", "headrests", "humps"),
    "exhaust": ("exhaust", "exhausts", "exhaust pipes", "tailpipes"),
    "lights": ("light", "lights", "headlight", "headlights", "lamp", "lamps"),
    "wheels": ("wheel", "wheels", "rim", "rims", "hub", "hubs", "hubcaps", "tire", "tires", "tyre", "tyres"),
    "interior": ("interior", "seat", "seats", "cockpit", "upholstery"),
    "body": ("body", "paint", "paintwork", "bodywork"),
    "roof": ("roof", "roofs"),
    "walls": ("wall", "walls"),
}
SMALL = ("small", "little", "tiny", "mini", "compact", "micro", "smaller")
MEDIUM = ("medium", "mid-size", "midsize", "medium-sized")
LARGE = ("big", "large", "huge", "giant", "massive", "biggest", "largest", "enormous", "max", "maximum")
# "wheels that turn", "rolling wheels", "it should roll"...
FUNCTION_WHEELS = re.compile(
    r"\b(?:wheels? (?:that|which|to|should|must|can|will)? ?(?:actually |really )?(?:turn|spin|roll|rotate|move)s?"
    r"|(?:turning|rolling|working|spinning|moving|rotating|functional|functioning|real) wheels?"
    r"|(?:it |that |which |should |must |can |to )(?:actually |really )?(?:roll|rolls|drive|drives)\b"
    r"|free[- ]rolling|functional|functioning|playable|working)\b")
FUNCTION_OTHER = {
    "doors": re.compile(r"\b(?:opening|working|moving) doors?|doors? (?:that|which) open"),
    "steering": re.compile(r"\b(?:working|functional|real) steering|steering (?:that|which) works"),
    "suspension": re.compile(r"\bsuspension\b"),
    "hood": re.compile(r"\b(?:opening|working) (?:hood|bonnet|trunk|boot)"),
}
NEGATE = re.compile(r"\b(?:no|without|minus|skip|leave off|leave out|not? (?:a|any)|don'?t (?:add|want|need|include))\s+"
                    r"((?:[a-z]+ ){0,2}[a-z]+)")


@dataclass
class Request:
    text: str
    kind: str | None = None
    style: str | None = None
    colors: list = field(default_factory=list)     # [(word, rgb)] not tied to a feature, in order
    bound: dict = field(default_factory=dict)       # feature -> rgb ("stripes": white...)
    size: str | None = None                         # small | medium | large | None (as big as possible)
    features: set = field(default_factory=set)
    without: set = field(default_factory=set)
    functional: set = field(default_factory=set)    # functions that must work ("wheels")
    unsupported: list = field(default_factory=list)  # functions asked for that the builder can't make
    words: set = field(default_factory=set)

    def describe(self):
        bits = [self.style or "", REGISTRY[self.kind].title.lower() if self.kind else "?"]
        if self.colors:
            bits.insert(0, "/".join(w for w, _ in self.colors))
        extra = [f"{k}: {v}" for k, v in (("bound", ", ".join(self.bound)), ("with", ", ".join(sorted(self.features))),
                                          ("without", ", ".join(sorted(self.without))),
                                          ("working", ", ".join(sorted(self.functional))), ("size", self.size or "")) if v]
        return " ".join(b for b in bits if b) + (f"  ({'; '.join(extra)})" if extra else "")


def _phrase_index(text, phrases):
    """{phrase: first position} for phrases present as whole words."""
    out = {}
    for p in phrases:
        m = re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", text)
        if m:
            out[p] = m.start()
    return out


def _feature_at(text, pos):
    """The feature named right after a color word (within two words), if any."""
    tail = text[pos:].split()[:4]
    window = " ".join(tail[1:4])
    best = None
    for feat, words in FEATURES.items():
        for w in words:
            m = re.match(r"(?:[a-z]+ )?" + re.escape(w) + r"\b", window)
            if m and (best is None or m.end() < best[1]):
                best = (feat, m.end())
    return best[0] if best else None


def parse(text: str, cinfo=None) -> Request:
    raw = text.strip()
    t = " " + re.sub(r"[^a-z0-9' -]+", " ", raw.lower()) + " "
    t = re.sub(r"\s+", " ", t)
    req = Request(raw, words=set(t.split()))

    # what to build: the longest object word wins, the earliest on a tie
    best = None
    for key, ot in REGISTRY.items():
        for w, pos in _phrase_index(t, ot.words).items():
            cand = (-len(w), pos, key)
            if best is None or cand < best:
                best = cand
    req.kind = best[2] if best else None
    if req.kind:
        sbest = None
        for style, words in REGISTRY[req.kind].styles.items():
            for w, pos in _phrase_index(t, words).items():
                cand = (-len(w), pos, style)
                if sbest is None or cand < sbest:
                    sbest = cand
        req.style = sbest[2] if sbest else None

    # what to leave off ("no wing", "without stripes")
    negated = set()
    for m in NEGATE.finditer(t):
        span = m.group(1)
        for feat, words in FEATURES.items():
            if any(re.search(r"\b" + re.escape(w) + r"\b", span) for w in words):
                req.without.add(feat)
                negated.add(feat)

    # colors, tied to the feature that follows them when there is one
    for word, rgb in C.find_colors(t, cinfo):
        m = re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", t)
        feat = _feature_at(t, m.start()) if m else None
        if feat and feat not in req.bound:
            req.bound[feat] = rgb
            req.features.add(feat)
        else:
            req.colors.append((word, rgb))
    if "body" in req.bound:
        req.colors.insert(0, ("body", req.bound["body"]))

    # features asked for by name
    for feat, words in FEATURES.items():
        if feat not in negated and _phrase_index(t, words):
            req.features.add(feat)
    req.features -= {"body", "wheels", "interior"} - set(req.bound)

    # size
    if _phrase_index(t, SMALL):
        req.size = "small"
    elif _phrase_index(t, MEDIUM):
        req.size = "medium"
    elif _phrase_index(t, LARGE):
        req.size = "large"

    # functions that have to work
    if FUNCTION_WHEELS.search(t):
        req.functional.add("wheels")
    for name, rx in FUNCTION_OTHER.items():
        if rx.search(t):
            req.unsupported.append(name)
    return req


def known_objects():
    return [(ot.key, ot.title, ot.words[:6]) for ot in REGISTRY.values()]
