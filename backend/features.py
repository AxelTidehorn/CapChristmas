"""Fast feature-schema, statistisk profil, distans och bildprompt. Ren logik, inget nätverk.

FIELDS är enda sanningskällan: JSON-schemat, valideringen, profilen och distansen genereras ur den.
"""
import os
from collections import Counter

ALGO_VERSION = "3.0"
ANALYSIS_PROMPT_VERSION = "analysis-5"
GENERATION_PROMPT_VERSION = "generation-5"

SCALE = "heltal 0–100"
COLORS = ["red", "white", "black", "pink", "skin", "gray", "blue", "green", "yellow", "brown", "uncolored", "other"]
# name: (typ, spec, vikt, beskrivning med mätpunkter)   typ: num = 0–100 | enum = alternativ | bool
# Vikterna är startvärden (ej kalibrerade). Högst vikt (3): det som avgör hur tomten ser ut och hur noggrant den är ritad.
FIELDS = {
    # --- utsnitt och layout ---
    "body_extent":     ("enum", ["full_body", "three_quarter", "half_body", "head_and_shoulders", "face_only"], 3,
                        "hur mycket av figuren som syns: full_body = hela kroppen hatt till fötter; three_quarter = ned till knäna; half_body = beskuren i midjan; head_and_shoulders = bara huvud och axlar; face_only = bara ansikte/mössa"),
    "view":            ("enum", ["front", "three_quarter_view", "profile", "peeking_over_edge", "other"], 2, "betraktningsvinkel: framifrån, 3/4, profil (sidan) eller tittar över en kant"),
    "figure_height":   ("num", None, 2, "andel av bildens höjd som motivet (allt ritat) tar: 25 = en fjärdedel, 50 = hälften, 100 = hela höjden"),
    "figure_width":    ("num", None, 1, "andel av bildens bredd som motivet tar (samma skala)"),
    "head_share":      ("num", None, 2, "huvudets höjd (med mössa) som andel av figurens synliga höjd: 100 = bara huvud syns, 50 = huvud är halva figuren, 20 = litet huvud på lång kropp"),
    # --- mössa ---
    "hat_shape":       ("enum", ["pointed_drooping", "pointed_straight", "round", "other", "none"], 2, "mössans form"),
    "hat_size":        ("num", None, 3, "mössans höjd relativt huvudets höjd utan mössa: 0 = ingen mössa, 25 = liten kalott, 50 = lika hög som huvudet, 75 = 1,5 gånger huvudets höjd, 100 = dubbelt så hög som huvudet eller mer"),
    "hat_direction":   ("enum", ["upright", "tip_falls_left", "tip_falls_right", "tip_falls_forward", "tip_points_left", "tip_points_right", "other", "none"], 3,
                        "mössspetsens riktning sett från betraktaren: upright = rakt upp; tip_falls_left/right = spetsen hänger ned åt vänster/höger; tip_points_left/right = spetsen pekar utåt/uppåt snett åt sidan; tip_falls_forward = hänger framåt över pannan"),
    "hat_brim":        ("bool", None, 1, "vit pälskant/kant längst ned på mössan"),
    "hat_pompom":      ("bool", None, 1, "tofs/boll på mössans spets"),
    "hat_color":       ("enum", COLORS, 1, "mössans huvudfärg"),
    # --- ansikte ---
    "face_size":       ("num", None, 1, "ansiktets storlek relativt hela figuren (som andel av figurens synliga höjd)"),
    "face_height_pos": ("num", None, 1, "ansiktets vertikala läge i bilden: 0 = längst ned, 100 = längst upp"),
    "face_color":      ("enum", COLORS, 1, "ansiktets färg (uncolored = bara papper/kontur)"),
    "eye_style":       ("enum", ["dots", "circles", "lines", "closed_happy_arcs", "other", "none"], 2, "hur ögonen är ritade"),
    "eye_size":        ("num", None, 1, "ögonens storlek relativt ansiktet: 10 = små prickar, 50 = normala, 100 = mycket stora"),
    "eye_spacing":     ("num", None, 1, "avstånd mellan ögonen som andel av ansiktets bredd"),
    "eyebrows":        ("enum", ["none", "thin", "thick", "angry_furrowed", "raised"], 2, "ögonbryn"),
    "glasses":         ("bool", None, 3, "glasögon syns"),
    "cheek_blush":     ("bool", None, 1, "röda/rosa kinder"),
    "expression":      ("enum", ["happy", "neutral", "grumpy", "surprised", "other"], 2, "ansiktsuttryck"),
    "mouth_style":     ("enum", ["smile", "open_smile", "line", "frown", "hidden_by_beard", "none", "other"], 1, "munnen"),
    "nose_shape":      ("enum", ["round", "triangular", "oval", "line", "other", "none"], 3, "näsans form"),
    "nose_size":       ("num", None, 3, "näsans storlek relativt ansiktet: 10 = liten prick, 30 = liten, 50 = normal, 75 = stor, 100 = mycket stor bollnäsa"),
    "nose_color":      ("enum", COLORS, 1, "näsans färg"),
    # --- skägg ---
    "beard_shape":     ("enum", ["full_round", "long_pointed", "short", "mustache_only", "other", "none"], 2, "skäggets övergripande form"),
    "beard_length":    ("num", None, 3, "skäggets längd: 0 = inget skägg, 25 = bara hakan, 50 = når bröstet, 75 = når bältet/midjan, 100 = långt nedanför bältet"),
    "beard_width":     ("num", None, 2, "skäggets bredd relativt ansiktets bredd: 50 = lika brett, 100 = dubbelt så brett"),
    "beard_outline":   ("enum", ["smooth", "wavy", "jagged_spiky", "scalloped", "none"], 1, "skäggets kontur"),
    "mustache":        ("bool", None, 1, "tydlig mustasch syns"),
    "beard_color":     ("enum", COLORS, 1, "skäggets färg (uncolored = bara papper/kontur)"),
    # --- kropp ---
    "body_shape":      ("enum", ["narrow", "medium", "round", "other", "none"], 2, "kroppens form (none om ingen kropp syns)"),
    "coat_color":      ("enum", COLORS, 1, "kappans/kroppens huvudfärg"),
    "pose":            ("enum", ["arms_down", "waving_one_arm", "both_arms_up", "hands_on_belly", "holding_item", "walking", "other", "none"], 2, "pose/armar (none om inga armar syns)"),
    "has_legs_boots":  ("bool", None, 1, "ben och/eller stövlar syns"),
    "has_belt":        ("bool", None, 1, "bälte syns"),
    "has_buttons":     ("bool", None, 1, "knappar på kappan syns"),
    "has_coat_trim":   ("bool", None, 1, "vit pälskant på kappa/ärmar syns"),
    "has_mittens":     ("bool", None, 1, "vantar/handskar syns"),
    # --- rekvisita ---
    "has_sack":        ("bool", None, 3, "säck (gåvosäck) syns"),
    "sack_size":       ("num", None, 1, "säckens storlek relativt figuren (0 = ingen säck, 50 = lika stor som överkroppen, 100 = större än hela figuren)"),
    "has_pipe":        ("bool", None, 1, "pipa syns"),
    "props_other":     ("enum", ["none", "gift", "tree", "lantern", "sign", "sleigh", "other"], 1, "annan rekvisita (utöver säck och pipa)"),
    "has_background":  ("bool", None, 1, "bakgrund eller omgivning är ritad (marklinje, träd, kant)"),
    # --- utförande (noggrannhet och skicklighet; alla har samma ritmaterial, medium bedöms inte) ---
    "skill_level":     ("num", None, 3, "ritskicklighet: 0 = mycket barnslig/naiv, vinglig, fel proportioner; 50 = vanlig amatör; 100 = mycket skicklig och polerad"),
    "proportion_accuracy": ("num", None, 1, "hur konsekventa och trovärdiga proportionerna är (0 = helt skeva, 100 = harmoniska)"),
    "stylization":     ("enum", ["realistic", "cartoon", "simplified_iconic", "abstract", "other"], 2, "hur uppgiften tolkats: realistisk, tecknad serie, förenklad/ikonisk, abstrakt"),
    "line_style":      ("enum", ["shaky", "even", "sketchy", "bold"], 1, "linjernas karaktär"),
    "detail_level":    ("num", None, 2, "detaljrikedom: 0 = några få enkla former, 50 = normalt, 100 = mycket detaljerad med skuggning/textur"),
    "fill_coverage":   ("num", None, 3, "hur stor andel av de färgläggbara ytorna som faktiskt är färglagda: 0 = bara konturer, 50 = hälften, 100 = allt"),
    "fill_neatness":   ("num", None, 3, "hur noggrant färgläggningen är gjord: 0 = slarvigt, färg över linjerna, fläckigt och ojämnt; 50 = ganska ojämnt men inom linjerna; 100 = jämnt och exakt inom linjerna"),
    "color_count":     ("num", None, 1, "antal olika färger i teckningen: 10 = en färg, 30 = tre färger, 100 = tio eller fler"),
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
    props = {"observations": {"type": "string", "description": "Skriv först 3–6 korta meningar om vad du faktiskt ser: utsnitt, mössa (storlek/riktning), ansikte, näsa, skägg, kropp, rekvisita och hur noggrant det är färglagt. Fyll sedan i fälten utifrån dessa observationer."}, **props}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def validate(f: dict) -> dict:
    """Trust boundary: modellsvar måste matcha schemat exakt."""
    if not isinstance(f.get("observations"), str):
        raise ValueError("observations saknas")
    keys = set(f) - {"observations", "analysis_spread"}
    if keys != set(FIELDS):
        raise ValueError(f"fel nycklar: saknas {set(FIELDS) - keys}, extra {keys - set(FIELDS)}")
    for k, (t, spec, _, _) in FIELDS.items():
        v = f[k]
        ok = (t == "num" and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100) \
            or (t == "enum" and v in spec) or (t == "bool" and isinstance(v, bool))
        if not ok:
            raise ValueError(f"ogiltigt värde för {k}: {v!r}")
    return f


# Fält som bara är meningsfulla för teckningar med samma utsnitt (en ansiktsbild har ingen kroppsform eller benlängd).
# Profilen räknar dem enbart över teckningar med det vanligaste utsnittet, annars blir medelvärdet en omöjlig blandning.
FRAMED = {"figure_height", "figure_width", "head_share", "face_size", "face_height_pos", "body_shape", "coat_color", "pose", "has_legs_boots",
          "has_belt", "has_buttons", "has_coat_trim", "has_mittens", "has_sack", "sack_size"}


def _mode(vals):
    c = Counter(vals)
    return min(c, key=lambda v: (-c[v], v))


def profile(analyses: list[dict]) -> dict:
    """Statistisk profil: medelvärde (tal), typvärde (kategori, lika → först i alfabetet), majoritet (ja/nej, lika → true).
    FRAMED-fälten räknas bara över teckningar med det vanligaste utsnittet (`body_extent`)."""
    modal = _mode([a["body_extent"] for a in analyses])
    same = [a for a in analyses if a["body_extent"] == modal]
    out = {}
    for k, (t, _, _, _) in FIELDS.items():
        vals = [a[k] for a in (same if k in FRAMED else analyses)]
        out[k] = sum(vals) / len(vals) if t == "num" else (sum(vals) * 2 >= len(vals) if t == "bool" else _mode(vals))
    return out


def consensus(passes: list[dict]) -> dict:
    """Flera analyser av samma bild → en: median (tal), typvärde (kategori), majoritet (ja/nej). `analysis_spread` = största
    parvisa distans mellan passen (hur osäker analysen är). Observationerna tas från första passet."""
    out = {k: v for k, v in profile(passes).items()}
    for k, (t, _, _, _) in FIELDS.items():
        if t == "num":
            v = sorted(a[k] for a in passes)
            out[k] = (v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2)
    out["observations"] = passes[0]["observations"]
    out["analysis_spread"] = max((distance(a, b) for i, a in enumerate(passes) for b in passes[i + 1:]), default=0.0)
    return out


def distribution(analyses: list[dict]) -> dict:
    """Rådata bakom profilen, för transparens/visning: tal → medel, min, max, kvartiler; kategorier/ja-nej → antal."""
    out = {}
    for k, (t, _, _, _) in FIELDS.items():
        v = sorted(a[k] for a in analyses) if t == "num" else None
        out[k] = ({"mean": sum(v) / len(v), "min": v[0], "max": v[-1], "p25": v[(len(v) - 1) // 4], "p75": v[(3 * (len(v) - 1)) // 4]} if v
                  else dict(sorted(Counter(a[k] for a in analyses).items())))
    return out


# Delkredit för "nästan rätt" kategorier: 1 - kredit = avstånd. Startvärden, ej kalibrerade mot verkliga data.
_near = lambda *pairs: {frozenset(p[:2]): p[2] for p in pairs}
NEAR_COLOR = _near(("red", "pink", .5), ("red", "brown", .3), ("white", "gray", .5), ("black", "gray", .5), ("skin", "pink", .4),
                   ("skin", "white", .4), ("skin", "uncolored", .4), ("white", "uncolored", .3), ("blue", "green", .2), ("brown", "yellow", .2))
NEAR = {
    "body_extent": _near(("full_body", "three_quarter", .6), ("three_quarter", "half_body", .6), ("half_body", "head_and_shoulders", .6), ("head_and_shoulders", "face_only", .6),
                         ("full_body", "half_body", .2), ("half_body", "face_only", .15)),
    "view": _near(("front", "three_quarter_view", .5), ("three_quarter_view", "profile", .5), ("front", "peeking_over_edge", .2)),
    "hat_direction": _near(("tip_falls_left", "tip_falls_right", .3), ("tip_points_left", "tip_points_right", .3), ("tip_falls_left", "tip_points_left", .3),
                           ("tip_falls_right", "tip_points_right", .3), ("upright", "tip_points_left", .3), ("upright", "tip_points_right", .3), ("tip_falls_forward", "upright", .2)),
    "expression": _near(("happy", "neutral", .4), ("neutral", "grumpy", .4), ("neutral", "surprised", .3)),
    "eyebrows": _near(("thin", "thick", .5), ("thick", "angry_furrowed", .4), ("thin", "raised", .3)),
    "beard_outline": _near(("wavy", "scalloped", .5), ("wavy", "jagged_spiky", .4), ("smooth", "wavy", .3)),
    "body_shape": _near(("narrow", "medium", .5), ("medium", "round", .5)),
    "stylization": _near(("realistic", "cartoon", .4), ("cartoon", "simplified_iconic", .5), ("simplified_iconic", "abstract", .3)),
    "line_style": _near(("shaky", "sketchy", .5), ("even", "bold", .4)),
    "pose": _near(("both_arms_up", "waving_one_arm", .5), ("arms_down", "holding_item", .3), ("waving_one_arm", "holding_item", .3), ("arms_down", "hands_on_belly", .4), ("walking", "arms_down", .3)),
    "hat_shape": _near(("pointed_drooping", "pointed_straight", .5), ("pointed_straight", "round", .2)),
    "eye_style": _near(("dots", "circles", .5), ("dots", "lines", .3), ("lines", "closed_happy_arcs", .4)),
    "nose_shape": _near(("round", "oval", .5), ("round", "triangular", .2), ("oval", "triangular", .2)),
    "mouth_style": _near(("smile", "open_smile", .5), ("line", "frown", .4), ("line", "hidden_by_beard", .3)),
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


MAX_ANALYSIS_SPREAD = float(os.getenv("AN_MAX_SPREAD", "0.15"))  # okalibrerad: störst parvis distans mellan analyspassen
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
_COL = {"uncolored": "left uncolored (white paper, outline only)", "skin": "peach skin-tone", "other": "an unusual color"}
_FRAME = {"full_body": "Show the WHOLE figure from hat to feet, with the full body visible",
          "three_quarter": "Show the figure from the hat down to the knees, cropped at the knees",
          "half_body": "Show the figure from the hat down to the waist only (half body), cropped at the waist, no legs",
          "head_and_shoulders": "Show only head and shoulders, cropped below the chest, no waist, no legs",
          "face_only": "Show only the face and hat, tightly cropped, no body, no shoulders"}
_VIEW = {"front": "seen straight from the front", "three_quarter_view": "turned in three-quarter view", "profile": "in side profile",
         "peeking_over_edge": "peeking over an edge so only the top of the head and the hands show", "other": ""}
_HATDIR = {"upright": "tip stands straight up", "tip_falls_left": "tip flops down to the viewer's left", "tip_falls_right": "tip flops down to the viewer's right",
           "tip_falls_forward": "tip flops forward over the forehead", "tip_points_left": "tip points sideways up and to the viewer's left",
           "tip_points_right": "tip points sideways up and to the viewer's right", "other": "tip has an unusual shape", "none": "tip is not shown"}
_POSE = {"arms_down": "arms hanging down at the sides", "waving_one_arm": "one arm raised, waving", "both_arms_up": "both arms raised up",
         "hands_on_belly": "hands resting on the belly", "holding_item": "holding an item", "walking": "walking, mid-stride", "other": "a neutral pose", "none": ""}
_SKILL = ["a very childlike, naive drawing by someone who can barely draw: wobbly lines, crude shapes, off proportions",
          "a clumsy amateur drawing with uneven lines and slightly off proportions", "an average amateur drawing",
          "a competent, confident drawing", "a skilled, polished drawing with accurate proportions"]
_STYL = {"realistic": "realistic proportions", "cartoon": "a cartoon interpretation", "simplified_iconic": "a simplified, iconic interpretation",
         "abstract": "an abstract interpretation", "other": "an unusual interpretation"}
_LINE = {"shaky": "shaky, uneven lines", "even": "even, clean lines", "sketchy": "loose, sketchy lines", "bold": "thick, bold outlines"}
_COVER = ["left almost entirely uncolored (outline only)", "only a few areas colored in", "about half of the areas colored in",
          "mostly colored in with some small gaps", "completely colored in"]
_NEAT = ["very sloppy: color scribbled across the lines, patchy and uneven", "sloppy: color often crosses the lines, uneven strokes",
         "moderately neat: mostly inside the lines but uneven", "neat: color stays inside the lines and fairly even", "very neat: precise, even color strictly inside the lines"]
MEDIUM = os.getenv("DRAWING_MEDIUM", "felt-tip ink markers (tusch): black ink outlines and flat marker coloring with visible strokes, on white paper; "
                                     "no pencil, crayon or wax texture")  # fast för alla deltagare, därför ingen del av analysen


def image_prompt(p: dict) -> str:
    """Deterministisk, detaljerad bildprompt ur profilen. Tal blir ord med mätpunkter (bildmodeller ignorerar 'x/100')."""
    c = lambda k: _COL.get(p[k], p[k])
    n = lambda k: round(p[k])
    ext = p["body_extent"]
    body_visible = ext in ("full_body", "three_quarter", "half_body", "head_and_shoulders")
    hat = "No hat." if p["hat_shape"] == "none" else (
        f"Hat: {_lvl(p['hat_size'], ['a tiny cap-like', 'a short', 'a head-high (as tall as the head)', 'a tall (about 1.5 times the head height)', 'a very tall (twice the head height or more)'])} "
        f"{c('hat_color')} {p['hat_shape'].replace('_', ' ')} hat whose {_HATDIR[p['hat_direction']]}; "
        f"{'with a white fur brim' if p['hat_brim'] else 'without a brim'}, {'with a pompom on the tip' if p['hat_pompom'] else 'no pompom'}.")
    eyes = "no eyes" if p["eye_style"] == "none" else (
        f"eyes drawn as {p['eye_style'].replace('_', ' ')}, {_lvl(p['eye_size'], ['tiny', 'small', 'medium', 'large', 'very large'])}, "
        f"set {_lvl(p['eye_spacing'], ['very close', 'close', 'normally', 'wide', 'very wide'])} apart")
    nose = "no nose" if p["nose_shape"] == "none" else \
        f"a {_lvl(p['nose_size'], ['tiny dot-sized', 'small', 'medium-sized', 'large', 'very large ball-like'])} {p['nose_shape']} {c('nose_color')} nose"
    beard = "no beard" if p["beard_shape"] == "none" else (
        f"a {c('beard_color')} {p['beard_shape'].replace('_', ' ')} beard with a {p['beard_outline'].replace('_', ' ')} outline, "
        f"{_lvl(p['beard_length'], ['barely there (stubble)', 'short, covering just the chin', 'reaching the chest', 'reaching the belt line', 'very long, hanging far below the belt'])}, "
        f"{_lvl(p['beard_width'], ['narrow, tight to the chin', 'about as wide as the face', 'much wider than the face'])}"
        + (", with a clear mustache" if p["mustache"] else ", no separate mustache"))
    yes = lambda items: [t for k, t in items if p[k]]
    no = lambda items: [t for k, t in items if not p[k]]
    legs = ext in ("full_body", "three_quarter")  # synliga ben är en följd av utsnittet, inte ett eget val
    gear = ([("has_belt", "a belt"), ("has_buttons", "coat buttons"), ("has_coat_trim", "white fur trim"), ("has_mittens", "mittens")]
            + ([("has_legs_boots", "legs and boots")] if legs else [])) if body_visible else []
    props = [("has_sack", "a sack of gifts"), ("has_pipe", "a pipe")]
    sack = f", {_lvl(p['sack_size'], ['small', 'medium', 'large', 'huge'])} relative to the figure" if p["has_sack"] else ""
    other = "" if p["props_other"] == "none" else f" Also a {p['props_other']} is drawn."
    pose = _POSE[p["pose"]] or "arms hanging down at the sides"
    body = f"Body: {p['body_shape'] if p['body_shape'] != 'none' else 'medium'}-shaped, {c('coat_color')} coat, {pose}." if body_visible else "No body visible."
    return " ".join(filter(None, [
        f"A single Santa Claus drawn with {MEDIUM}.",
        f"Skill and style: {_lvl(p['skill_level'], _SKILL)}; {_STYL[p['stylization']]}, with {_LINE[p['line_style']]}; "
        f"{_lvl(p['detail_level'], ['extremely minimal', 'minimal', 'moderately detailed', 'detailed', 'highly detailed'])}; proportions {_lvl(p['proportion_accuracy'], ['badly off', 'somewhat off', 'fairly consistent', 'consistent', 'harmonious'])}.",
        f"Coloring: {_lvl(p['fill_coverage'], _COVER)}; {_lvl(p['fill_neatness'], _NEAT)}. Palette limited to about {max(1, round(p['color_count'] / 10))} colors.",
        f"Framing: {_FRAME[ext]}, {_VIEW[p['view']]}; the figure fills about {n('figure_height')}% of the image height and {n('figure_width')}% of its width; "
        f"the head (with hat) makes up about {n('head_share')}% of the visible figure's height.",
        hat,
        f"Face: {c('face_color')}, {p['expression']} expression, {eyes}; eyebrows: {p['eyebrows'].replace('_', ' ')}; {'round glasses on the nose' if p['glasses'] else 'no glasses'}; "
        f"{'pink blushing cheeks' if p['cheek_blush'] else 'no blush on the cheeks'}; {nose}; mouth: {p['mouth_style'].replace('_', ' ')}.",
        f"Beard: {beard}.",
        body,
        ("Drawn details: " + ", ".join(yes(gear)) + "." if yes(gear) else "") + (" Not drawn: " + ", ".join(no(gear)) + "." if no(gear) else ""),
        ("Props: " + ", ".join(yes(props)) + sack + "." if yes(props) else "No sack and no pipe.") + other,
        ("Background: a simple drawn ground line or surroundings on white paper, no vignette, no glow, no border, no text." if p["has_background"] else
         "Background: completely flat plain white paper filling the whole image, no vignette, no glow, no shadow, no border, no frame, no text, no scenery."),
        "Follow these averaged traits faithfully, including the imperfections implied by the skill level and the sloppiness of the coloring; do not idealize or polish the drawing.",
    ]))
