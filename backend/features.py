"""Fast feature-schema, statistisk profil, distans och bildprompt. Ren logik, inget nätverk.

FIELDS är enda sanningskällan: JSON-schemat, valideringen, profilen och distansen genereras ur den.
"""
from collections import Counter

ALGO_VERSION = "2.0"
ANALYSIS_PROMPT_VERSION = "analysis-1"
GENERATION_PROMPT_VERSION = "generation-1"

SCALE = "heltal 0–10"
COLORS = ["red", "white", "black", "pink", "skin", "gray", "blue", "green", "yellow", "brown", "uncolored", "other"]
# name: (typ, spec, vikt, beskrivning)   typ: num = 0–10 | enum = alternativ | bool
FIELDS = {
    "figure_height":   ("num", None, 2, "andel av ritytans höjd som tomten tar (10 = hela höjden)"),
    "figure_width":    ("num", None, 2, "andel av ritytans bredd som tomten tar"),
    "body_shape":      ("enum", ["narrow", "medium", "round", "other"], 2, "kroppens övergripande form"),
    "hat_shape":       ("enum", ["pointed_drooping", "pointed_straight", "round", "other", "none"], 2, "mössans form"),
    "hat_size":        ("num", None, 1, "mössans storlek relativt huvudet"),
    "hat_pompom":      ("bool", None, 1, "har mössan en tofs/boll"),
    "hat_color":       ("enum", COLORS, 1, "mössans huvudfärg"),
    "face_size":       ("num", None, 1, "ansiktets storlek relativt hela figuren"),
    "face_height_pos": ("num", None, 1, "ansiktets vertikala läge i figuren (10 = högst upp)"),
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
    "color_count":     ("num", None, 1, "antal olika färger i teckningen (10 = tio eller fler)"),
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
            props[k] = {"type": "integer", "minimum": 0, "maximum": 10, "description": f"{desc} ({SCALE})"}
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
        ok = (t == "num" and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 10) \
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


def distance(a: dict, b: dict) -> float:
    """Viktat medel av fältavstånd i [0,1]; num: |Δ|/10, enum/bool: 0 om lika annars 1. Symmetrisk, deterministisk."""
    tot = w = 0
    for k, (t, _, wt, _) in FIELDS.items():
        d = abs(a[k] - b[k]) / 10 if t == "num" else float(a[k] != b[k])
        tot += wt * d
        w += wt
    return tot / w


def rank(analyses: dict[str, dict], reference: dict) -> list[dict]:
    """Lägst distans först; id är stabil tie-break."""
    d = {i: distance(a, reference) for i, a in analyses.items()}
    return [{"id": i, "rank": n + 1, "distance": d[i]} for n, i in enumerate(sorted(d, key=lambda i: (d[i], i)))]


def image_prompt(p: dict) -> str:
    """Deterministisk bildprompt ur profilen (ingen LLM i mellanledet)."""
    n = lambda k: round(p[k])
    yn = lambda k, s: s if p[k] else ""
    parts = [
        f"A simple hand-drawn Santa Claus on plain white paper, pen/pencil/crayon style, a single figure, no text.",
        f"Body: {p['body_shape']}, filling about {n('figure_height')*10}% of the page height and {n('figure_width')*10}% of its width; coat {p['coat_color']}.",
        f"Hat: {p['hat_shape'].replace('_', ' ')}, {p['hat_color']}, size {n('hat_size')}/10 relative to the head" + (", with a pompom." if p["hat_pompom"] else ", no pompom."),
        f"Face: {p['face_color']}, size {n('face_size')}/10 of the figure, centered at height {n('face_height_pos')}/10 from the bottom of the figure.",
        f"Eyes: {p['eye_style']}, spacing {n('eye_spacing')}/10. Nose: {p['nose_shape']}, {p['nose_color']}, size {n('nose_size')}/10. Mouth: {p['mouth_style']}.",
        f"Beard: {p['beard_shape'].replace('_', ' ')}, {p['beard_color']}, length {n('beard_length')}/10.",
        f"About {n('color_count')} distinct colors in total.",
        " ".join(s for s in [yn("has_belt", "Belt visible."), yn("has_boots", "Boots visible."), yn("has_sack", "Sack of gifts visible."),
                             yn("has_background", "Simple background drawn.") or "No background."] if s),
        "Depict exactly these averaged traits, not an idealized Santa.",
    ]
    return " ".join(parts)
