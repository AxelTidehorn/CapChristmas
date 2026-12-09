"""Fast feature-schema, statistisk profil, distans och bildprompt. Ren logik, inget nätverk.

FIELDS är enda sanningskällan: JSON-schemat, valideringen, profilen och distansen genereras ur den.
"""
import os
from collections import Counter

ALGO_VERSION = "2.3"
ANALYSIS_PROMPT_VERSION = "analysis-4"
GENERATION_PROMPT_VERSION = "generation-4"

SCALE = "heltal 0–100"
COLORS = ["red", "white", "black", "pink", "skin", "gray", "blue", "green", "yellow", "brown", "uncolored", "other"]
# name: (typ, spec, vikt, beskrivning)   typ: num = 0–100 | enum = alternativ | bool
FIELDS = {
    "figure_height":   ("num", None, 2, "andel av ritytans höjd som tomten tar (100 = hela höjden)"),
    "figure_width":    ("num", None, 2, "andel av ritytans bredd som tomten tar"),
    # Alla deltagare har samma ritmaterial: medium är medvetet INTE ett fält. Nivån avgörs av skicklighet och tolkning.
    "skill_level":     ("num", None, 3, "ritskicklighet (0 = mycket barnslig/naiv, vinglig, fel proportioner; 100 = mycket skicklig och polerad)"),
    "stylization":     ("enum", ["realistic", "cartoon", "simplified_iconic", "abstract", "other"], 2, "hur uppgiften tolkats: realistisk, tecknad serie, förenklad/ikonisk, abstrakt"),
    "line_style":      ("enum", ["shaky", "even", "sketchy", "bold"], 1, "linjernas karaktär"),
    "detail_level":    ("num", None, 2, "detaljrikedom (0 = några få enkla former, 100 = mycket detaljerad med skuggning/textur)"),
    "fill_style":      ("enum", ["outline_only", "partly_colored", "fully_colored", "shaded"], 1, "hur mycket som är färglagt"),
    "pose":            ("enum", ["arms_down", "arms_up", "one_arm_raised", "holding_item", "other"], 1, "figurens pose/armar"),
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
    "stylization": _near(("realistic", "cartoon", .4), ("cartoon", "simplified_iconic", .5), ("simplified_iconic", "abstract", .3)),
    "line_style": _near(("shaky", "sketchy", .5), ("even", "bold", .4)),
    "fill_style": _near(("partly_colored", "fully_colored", .5), ("fully_colored", "shaded", .5), ("outline_only", "partly_colored", .3)),
    "pose": _near(("arms_up", "one_arm_raised", .5), ("arms_down", "holding_item", .3), ("one_arm_raised", "holding_item", .3)),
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


_lvl = lambda v, words: words[min(len(words) - 1, int(v / 100 * len(words)))]
_COL = {"uncolored": "left uncolored", "skin": "peach skin-tone", "other": "unusual color"}
_SKILL = ["a very childlike, naive drawing by someone who can barely draw: wobbly lines, crude shapes, off proportions",
          "a clumsy amateur drawing with uneven lines and slightly off proportions", "an average amateur drawing",
          "a competent, confident drawing", "a skilled, polished drawing with accurate proportions"]
_STYL = {"realistic": "realistic proportions", "cartoon": "a cartoon interpretation", "simplified_iconic": "a simplified, iconic interpretation",
         "abstract": "an abstract interpretation", "other": "an unusual interpretation"}
MEDIUM = os.getenv("DRAWING_MEDIUM", "colored pencils on white paper")  # fast för alla deltagare, därför ingen del av analysen
_LINE = {"shaky": "shaky, uneven lines", "even": "even, clean lines", "sketchy": "loose, sketchy lines", "bold": "thick, bold outlines"}
_FILL = {"outline_only": "outlines only, no colouring", "partly_colored": "only partly coloured in, leaving some areas uncoloured",
         "fully_colored": "fully coloured in", "shaded": "coloured with shading"}
_POSE = {"arms_down": "arms hanging down at the sides", "arms_up": "both arms raised up", "one_arm_raised": "one arm raised, waving",
         "holding_item": "holding an item", "other": "a neutral pose"}


def image_prompt(p: dict) -> str:
    """Deterministisk bildprompt ur profilen. Tal blir ord (bildmodeller ignorerar 'x/100'); stil kommer från stilfälten."""
    c = lambda k: _COL.get(p[k], p[k])
    sz = lambda k: _lvl(p[k], ["tiny", "small", "medium-sized", "large", "huge"])
    ln = lambda: _lvl(p["beard_length"], ["very short", "short", "medium-length", "long", "very long, reaching the belt"])
    hat = "no hat" if p["hat_shape"] == "none" else \
        f"a {sz('hat_size')} {c('hat_color')} {p['hat_shape'].replace('_', ' ')} hat" + (" with a pompom" if p["hat_pompom"] else " without a pompom")
    eyes = "no eyes" if p["eye_style"] == "none" else \
        f"eyes drawn as {p['eye_style']}, set {_lvl(p['eye_spacing'], ['very close', 'close', 'normally', 'wide', 'very wide'])} apart"
    nose = "no nose" if p["nose_shape"] == "none" else f"a {sz('nose_size')} {p['nose_shape']} {c('nose_color')} nose"
    mouth = {"hidden": "mouth hidden by the beard", "none": "no mouth"}.get(p["mouth_style"], f"a {p['mouth_style']} mouth")
    beard = "no beard" if p["beard_shape"] == "none" else f"a {ln()} {c('beard_color')} {p['beard_shape'].replace('_', ' ')} beard"
    extras = [t for k, t in [("has_belt", "a belt"), ("has_boots", "boots"), ("has_sack", "a sack of gifts")] if p[k]]
    return " ".join([
        f"A single Santa Claus drawn with {MEDIUM}: {_lvl(p['skill_level'], _SKILL)}; {_STYL[p['stylization']]}, with {_LINE[p['line_style']]}, {_FILL[p['fill_style']]}; "
        f"{_lvl(p['detail_level'], ['extremely minimal', 'minimal', 'moderately detailed', 'detailed', 'highly detailed'])} overall.",
        f"The {p['body_shape']}-bodied figure fills about {round(p['figure_height'])}% of the image height and {round(p['figure_width'])}% of its width, "
        f"with a {c('coat_color')} coat, {_POSE[p['pose']]}.",
        f"Head: {hat}; the face is {c('face_color')}, {sz('face_size')} relative to the body and placed {_lvl(p['face_height_pos'], ['very low', 'low', 'mid-height', 'high', 'very high'])} on the figure; "
        f"{eyes}; {nose}; {mouth}; {beard}.",
        f"Palette limited to about {max(1, round(p['color_count'] / 10))} colors." + (f" Also drawn: {', '.join(extras)}." if extras else " No belt, boots or sack."),
        ("Background: a simple drawn background or ground on white paper, no vignette, no glow, no border, no text." if p["has_background"] else
         "Background: completely flat plain white paper filling the whole image, no vignette, no glow, no shadow, no border, no frame, no text, no scenery."),
        "Follow these averaged traits faithfully, including the imperfections implied by the skill level; do not idealize or polish the drawing.",
    ])
