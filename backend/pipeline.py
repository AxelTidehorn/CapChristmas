"""Officiell metod (ALGO_VERSION i features.py), i två faser så arrangören kan granska referensen innan resultatet låses:

 Fas 1  build_draft:  deltagarbilder → AI-analys → statistisk profil → genererad Genomsnittstomte (average_ai.png)
                      → samma analys av bilden → kvalitetskontroll mot profilen          (sparas som draft.json)
 Fas 1b regenerate:   ny bild + ny analys + ny kvalitetskontroll, deltagaranalyserna återanvänds
 Fas 2  lock:         distans per deltagare mot analysen av average_ai.png → ranking     (sparas som result.json)

Rankingen är en ren funktion av de sparade analyserna (features.rank); modellen väljer aldrig vinnare.
"""
import hashlib, json, shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import diagnostics, features


def _analyze_cached(svc, path: str, cache: Path) -> dict:
    """Cachar per (bildhash, modell, reasoning, promptversion, schema) så en omkörning ger samma analys."""
    h = hashlib.sha256(Path(path).read_bytes())
    key = [svc.settings.vision_model, svc.settings.reasoning_effort, svc.settings.analysis_passes, features.ANALYSIS_PROMPT_VERSION, features.schema()]
    h.update(json.dumps(key, sort_keys=True).encode())
    f = cache / (h.hexdigest() + ".json")
    if f.exists():
        return json.loads(f.read_text())
    a = svc.analyze(path)
    f.write_text(json.dumps(a))
    return a


def _generate_reference(svc, draft: dict, out: Path):
    """Genererar en ny bild ur draftens profil, analyserar den och uppdaterar draften (attempt +1)."""
    draft["attempt"] = draft.get("attempt", 0) + 1
    img = out / f"average_ai_attempt{draft['attempt']}.png"
    img.write_bytes(svc.generate(draft["generation_prompt_text"]))
    shutil.copyfile(img, out / "average_ai.png")  # aktuell referens
    ref = svc.analyze(str(img))  # exakt samma schema och anrop som för deltagarna
    draft["average_ai"] = {"file": "average_ai.png", "attempt": draft["attempt"], "features": ref}
    draft["qc"] = features.quality_check(draft["profile"], ref)
    draft["method"]["usage"] = dict(svc.usage)


def build_draft(svc, drawings: dict[str, str], out_dir: str, progress=lambda step, done, total: None, workers=8) -> dict:
    out, ids = Path(out_dir), sorted(drawings)
    cache = out / "analysis_cache"
    cache.mkdir(parents=True, exist_ok=True)
    analyses, n = {}, 0
    progress("Analyserar teckningar", 0, len(ids))
    with ThreadPoolExecutor(workers) as ex:
        for i, a in zip(ids, ex.map(lambda i: _analyze_cached(svc, drawings[i], cache), ids)):
            analyses[i] = a
            n += 1
            progress("Analyserar teckningar", n, len(ids))
    vals = list(analyses.values())
    prof = features.profile(vals)
    draft = {
        "method": {"algo_version": features.ALGO_VERSION, "analysis_prompt": features.ANALYSIS_PROMPT_VERSION,
                   "generation_prompt": features.GENERATION_PROMPT_VERSION, "models": svc.settings.meta(),
                   "weights": {k: v[2] for k, v in features.FIELDS.items()}},
        "analyses": analyses, "profile": prof, "distribution": features.distribution(vals),
        "generation_prompt_text": features.image_prompt(prof),
    }
    progress("Genererar och analyserar Genomsnittstomten", 0, 1)
    _generate_reference(svc, draft, out)
    diagnostics.pixel_mean([drawings[i] for i in ids]).save(out / "average_pixel.png")
    progress("Klar för granskning", 1, 1)
    (out / "draft.json").write_text(json.dumps(draft, ensure_ascii=False))
    return draft


def regenerate(svc, out_dir: str) -> dict:
    out = Path(out_dir)
    draft = json.loads((out / "draft.json").read_text())
    _generate_reference(svc, draft, out)
    (out / "draft.json").write_text(json.dumps(draft, ensure_ascii=False))
    return draft


def lock(out_dir: str) -> dict:
    """Ren beräkning, inga API-anrop."""
    out = Path(out_dir)
    draft = json.loads((out / "draft.json").read_text())
    ranking = features.rank(draft["analyses"], draft["average_ai"]["features"])
    for r in ranking:
        r["features"] = draft["analyses"][r["id"]]
    res = {**draft, "uncertain_analyses": sorted(i for i, a in draft["analyses"].items() if a.get("analysis_spread", 0) > features.MAX_ANALYSIS_SPREAD),
           "ranking": ranking, "locked_attempt": draft["attempt"],
           "pixel_average_file": "average_pixel.png (diagnostik, ej officiell)"}
    del res["analyses"]
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False))
    return res
