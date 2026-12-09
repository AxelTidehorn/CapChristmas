"""Officiell metod (ALGO_VERSION i features.py):
deltagarbilder → AI-analys → statistisk profil → genererad Genomsnittstomte (average_ai.png)
→ samma analys av average_ai.png → distans för varje deltagare mot den analysen → lägst distans vinner.
Rankingen är ren funktion av de sparade analyserna (se features.rank); modellen väljer aldrig vinnare.
"""
import hashlib, json, os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import diagnostics, features


def _analyze_cached(svc, path: str, cache: Path) -> dict:
    """Cachar per (bildhash, modell, promptversion, schema) så en omkörning ger samma analys."""
    h = hashlib.sha256(Path(path).read_bytes())
    h.update(json.dumps([svc.settings.vision_model, features.ANALYSIS_PROMPT_VERSION, features.schema()], sort_keys=True).encode())
    f = cache / (h.hexdigest() + ".json")
    if f.exists():
        return json.loads(f.read_text())
    a = svc.analyze(path)
    f.write_text(json.dumps(a))
    return a


def run(svc, drawings: dict[str, str], out_dir: str, progress=lambda step, done, total: None, workers=4) -> dict:
    """drawings: id → filväg (godkända bilder). Skriver average_ai.png + average_pixel.png i out_dir, returnerar resultatdict."""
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

    prof = features.profile(list(analyses.values()))
    prompt = features.image_prompt(prof)
    progress("Genererar Genomsnittstomten", 0, 1)
    (out / "average_ai.png").write_bytes(svc.generate(prompt))

    progress("Analyserar Genomsnittstomten", 0, 1)
    ref = svc.analyze(str(out / "average_ai.png"))  # exakt samma schema och anrop som för deltagarna

    ranking = features.rank(analyses, ref)
    for r in ranking:
        r["features"] = analyses[r["id"]]
    diagnostics.pixel_mean([drawings[i] for i in ids]).save(out / "average_pixel.png")
    progress("Klar", 1, 1)
    return {
        "method": {"algo_version": features.ALGO_VERSION, "analysis_prompt": features.ANALYSIS_PROMPT_VERSION,
                   "generation_prompt": features.GENERATION_PROMPT_VERSION, "models": svc.settings.meta(),
                   "weights": {k: v[2] for k, v in features.FIELDS.items()}},
        "profile": prof, "distribution": features.distribution(list(analyses.values())),
        "generation_prompt_text": prompt,
        "average_ai": {"file": "average_ai.png", "features": ref,
                       "profile_vs_image_distance": features.distance(prof, ref)},  # hur troget bilden följde profilen
        "pixel_average_file": "average_pixel.png (diagnostik, ej officiell)",
        "ranking": ranking,
    }
