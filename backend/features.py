"""Fast feature-schema, statistisk profil, distans och bildprompt. Ren logik, inget nätverk.

FIELDS är enda sanningskällan: JSON-schemat, valideringen, profilen och distansen genereras ur den.
"""
import os
from collections import Counter

ALGO_VERSION = "2.1"
ANALYSIS_PROMPT_VERSION = "analysis-2"
GENERATION_PROMPT_VERSION = "generation-2"

SCALE = "heltal 0–100"
COLORS = ["red", "white", "black", "pink", "skin", "gray", "blue", "green", "yellow", "brown", "uncolored", "other"]
# name: (typ, spec, vikt, beskrivning)   typ: num = 0–100 | enum = alternativ | bool
FIELDS = {
    "figure_height":   ("num", None, 2, "andel av ritytans höjd som tomten tar (100 = hela höjden)"),
    "figure_width":    ("num", None, 2, "andel av ritytans bredd som tomten tar"),
    "body_shape":      ("enum", ["narrow", "medium", "round", "other"], 2, "kroppens övergripande form"),
    "hat_shape":       ("enum", ["pointed_drooping", "pointed_straight", "round", "other", "none"], 2, "mössans form"),
    "hat_size":        ("num", None, 1, "mössans storlek relativt huvudet"),
    "hat_pompom":      ("bool", None, 1, "har mössan en tofs/boll"),
    "hat_color":       ("enum", COLORS, 1, "mössans huvudfärg"),
    "face_size":       ("num", None, 1, "ansiktets storlek relativt hela figuren"),
    "face_height_pos": ("num", None, 1, "ansiktets vertikala läge i figuren (100 = högst upp)"),
    "face_color":      ("enum", COLORS, 1, "ansiktets färg"),
    "eye_style":       ("enum", ["dots", "circles", "lines", "other", "none"], 1, "hur ögonen är ritade"),
    "eye_spacing":     ("num", None, 1, "avstånd mellan ögonen relativt ansiktets bredd"),
    "nose_shape":      ("enum", ["round", "triangular", "oval", "line", "other", "none"], 2, "näsans form"),
    "nose_size":       ("num", None, 2, "näsans storlek relativt ansiktet"),
    "nose_color":      ("enum", COLORS, 1, "näsans färg"),
    "mouth_style":     ("enum", ["smile", "line", "open", "hidden", "none", "other"], 1, "munnen"),
    "beard_shape":     ("enum", ["full_round", "long_pointed", "short", "mustache_only", "other", "none"], 2, "skäggets form"),
    "beard_length":    ("num", None, 2, "skäggets längd (0 = inget skägg)"),
    "beard_color":     ("enum", COLORS, 1, "skäggets färg"),
    "coat_color":      ("enum", COLORS, 1, "kappans/kroppens huvudfärg"),
    "color_count":     ("num", None, 1, "antal olika färger i teckningen (10 färger = 100, 1 färg = 10)"),
    "has_belt":        ("bool", None, 1, "bälte syns"),
    "has_boots":       ("bool", None, 1, "stövlar/skor syns"),
    "has_sack":        ("bool", None, 1, "säck/gåvor syns"),
    "has_background":  ("bool", None, 1, "bakgrund eller omgivning är ritad"),
}


def schema() -> dict:
    """JSON Schema (strict structured outputs: alla fält required, inga extra)."""
    props = {}
    for k, (t, spec, _, desc) in FIELDS.items():
        if t == "num":
            props[k] = {"type": "integer", "minimum": 0, "maximum": 100, "description": f"{desc} ({SCALE})"}
        elif t == "enum":
            props[k] = {"type": "string", "enum": spec, "description": desc}
        else:
            props[k] = {"type": "boolean", "description": desc}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def validate(f: dict) -> dict:
    """Trust boundary: modellsvar måste matcha schemat exakt."""
    if set(f) != set(FIELDS):
        raise ValueError(f"fel nycklar: saknas {set(FIELDS) - set(f)}, extra {set(f) - set(FIELDS)}")
    for k, (t, spec, _, _) in FIELDS.items():
        v = f[k]
        ok = (t == "num" and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100) \
            or (t == "enum" and v in spec) or (t == "bool" and isinstance(v, bool))
        if not ok:
            raise ValueError(f"ogiltigt värde för {k}: {v!r}")
    return f


def profile(analyses: list[dict]) -> dict:
    """Statistisk profil: medelvärde (num), typvärde (enum, lika → först i alfabetet), majoritet (bool, lika → true)."""
    out = {}
    for k, (t, _, _, _) in FIELDS.items():
        vals = [a[k] for a in analyses]
        if t == "num":
            out[k] = sum(vals) / len(vals)
        elif t == "bool":
            out[k] = sum(vals) * 2 >= len(vals)
        else:
            c = Counter(vals)
            out[k] = min(c, key=lambda v: (-c[v], v))
    return out


def distribution(analyses: list[dict]) -> dict:
    """Rådata bakom profilen, för transparens i resultatet."""
    return {k: ({"mean": sum(a[k] for a in analyses) / len(analyses)} if FIELDS[k][0] == "num"
                else dict(sorted(Counter(a[k] for a in analyses).items()))) for k in FIELDS}


# Delkredit för "nästan rätt" kategorier: 1 - kredit = avstånd. Startvärden, ej kalibrerade mot verkliga data.
_near = lambda *pairs: {frozenset(p[:2]): p[2] for p in pairs}
NEAR_COLOR = _near(("red", "pink", .5), ("red", "brown", .3), ("white", "gray", .5), ("black", "gray", .5), ("skin", "pink", .4),
                   ("skin", "white", .4), ("skin", "uncolored", .4), ("white", "uncolored", .3), ("blue", "green", .2), ("brown", "yellow", .2))
NEAR = {
    "body_shape": _near(("narrow", "medium", .5), ("medium", "round", .5)),
    "hat_shape": _near(("pointed_drooping", "pointed_straight", .5), ("pointed_straight", "round", .2)),
    "eye_style": _near(("dots", "circles", .5), ("dots", "lines", .3)),
    "nose_shape": _near(("round", "oval", .5), ("round", "triangular", .2), ("oval", "triangular", .2)),
    "mouth_style": _near(("smile", "open", .4), ("line", "hidden", .3)),
    "beard_shape": _near(("full_round", "long_pointed", .4), ("short", "mustache_only", .3), ("full_round", "short", .3)),
}


def field_distance(k: str, x, y) -> float:
    t = FIELDS[k][0]
    if t == "num":
        return abs(x - y) / 100
    if x == y:
        return 0.0
    if t == "enum":
        near = NEAR.get(k, NEAR_COLOR if "color" in k else {})
        return 1 - near.get(frozenset((x, y)), 0)
    return 1.0


def breakdown(a: dict, b: dict) -> dict:
    """Viktat bidrag per fält till distansen (summerar till distance)."""
    w = sum(v[2] for v in FIELDS.values())
    return {k: FIELDS[k][2] * field_distance(k, a[k], b[k]) / w for k in FIELDS}


def distance(a: dict, b: dict) -> float:
    """Viktat medel av fältavstånd i [0,1]. Symmetrisk, deterministisk; avrundad så att lika tal är exakt lika."""
    return round(sum(breakdown(a, b).values()), 9)


def rank(analyses: dict[str, dict], reference: dict) -> list[dict]:
    """Lägst distans först. Exakt lika distans = delad placering (1,1,3 …); id styr bara visningsordningen."""
    d = {i: distance(a, reference) for i, a in analyses.items()}
    order = sorted(d, key=lambda i: (d[i], i))
    out = []
    for n, i in enumerate(order):
        r = out[-1]["rank"] if n and d[i] == out[-1]["distance"] else n + 1
        out.append({"id": i, "rank": r, "distance": d[i], "tied": False})
    for r in out:
        r["tied"] = sum(o["rank"] == r["rank"] for o in out) > 1
    return out


MAX_PROFILE_DISTANCE = float(os.getenv("AVG_MAX_PROFILE_DISTANCE", "0.25"))  # okalibrerad; justera efter första riktiga körningen


def quality_check(prof: dict, ref: dict, threshold: float | None = None) -> dict:
    """Flaggar när den genererade bilden (analyserad) avviker för mycket från den statistiska profilen."""
    th = MAX_PROFILE_DISTANCE if threshold is None else threshold
    bd = breakdown(prof, ref)
    worst = sorted(bd, key=lambda k: -bd[k])[:5]
    d = distance(prof, ref)
    return {"ok": d <= th, "distance": d, "threshold": th,
            "worst_fields": [{"field": k, "profile": round(prof[k], 1) if FIELDS[k][0] == "num" else prof[k], "image": ref[k],
                              "contribution": round(bd[k], 4)} for k in worst if bd[k] > 0]}


def image_prompt(p: dict) -> str:
    """Deterministisk bildprompt ur profilen (ingen LLM i mellanledet)."""
    n = lambda k: round(p[k])  # 0–100
    yn = lambda k, s: s if p[k] else ""
    parts = [
        f"A simple hand-drawn Santa Claus on plain white paper, pen/pencil/crayon style, a single figure, no text.",
        f"Body: {p['body_shape']}, filling about {n('figure_height')}% of the page height and {n('figure_width')}% of its width; coat {p['coat_color']}.",
        f"Hat: {p['hat_shape'].replace('_', ' ')}, {p['hat_color']}, size {n('hat_size')}/100 relative to the head" + (", with a pompom." if p["hat_pompom"] else ", no pompom."),
        f"Face: {p['face_color']}, size {n('face_size')}/100 of the figure, centered at height {n('face_height_pos')}/100 from the bottom of the figure.",
        f"Eyes: {p['eye_style']}, spacing {n('eye_spacing')}/100. Nose: {p['nose_shape']}, {p['nose_color']}, size {n('nose_size')}/100. Mouth: {p['mouth_style']}.",
        f"Beard: {p['beard_shape'].replace('_', ' ')}, {p['beard_color']}, length {n('beard_length')}/100.",
        f"About {max(1, n('color_count') // 10)} distinct colors in total.",
        " ".join(s for s in [yn("has_belt", "Belt visible."), yn("has_boots", "Boots visible."), yn("has_sack", "Sack of gifts visible."),
                             yn("has_background", "Simple background drawn.") or "No background."] if s),
        "Depict exactly these averaged traits, not an idealized Santa.",
    ]
    return " ".join(parts)
