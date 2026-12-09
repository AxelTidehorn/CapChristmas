"""RIKTIGA API-ANROP. Hoppas över utan OPENAI_API_KEY. Kostar pengar.

  export OPENAI_API_KEY=sk-...
  export LIVE_DRAWINGS_DIR=/sökväg/till/10-15/riktiga/teckningar     # krävs för fullkörningen
  # valfritt för kostnadsuppskattning, USD per miljon tokens:
  export OPENAI_PRICE_VISION_IN=.. OPENAI_PRICE_VISION_OUT=.. OPENAI_PRICE_IMAGE_IN=.. OPENAI_PRICE_IMAGE_OUT=..
  python -m pytest tests/test_live.py -s

Rapport skrivs till $LIVE_REPORT (standard: data/live_report.json).
"""
import json, os, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from PIL import Image, ImageDraw

import features, pipeline
from services.openai_service import OpenAIService

pytestmark = pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="OPENAI_API_KEY saknas")
REPORT = Path(os.getenv("LIVE_REPORT", Path(__file__).parent.parent.parent / "data" / "live_report.json"))


def cost(u: dict):
    p = {k: os.getenv(f"OPENAI_PRICE_{k.upper()}") for k in ("vision_in", "vision_out", "image_in", "image_out")}
    if not all(p.values()):
        return "okänd: sätt OPENAI_PRICE_VISION_IN/OUT och OPENAI_PRICE_IMAGE_IN/OUT (USD per miljon tokens)"
    return round((u["vision_input_tokens"] * float(p["vision_in"]) + u["vision_output_tokens"] * float(p["vision_out"])
                  + u["image_input_tokens"] * float(p["image_in"]) + u["image_output_tokens"] * float(p["image_out"])) / 1e6, 4)


def save_report(key, value):
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    r = json.loads(REPORT.read_text()) if REPORT.exists() else {}
    r[key] = value
    REPORT.write_text(json.dumps(r, indent=1, ensure_ascii=False))


@pytest.fixture(scope="module")
def svc():
    return OpenAIService()


@pytest.fixture(scope="module")
def crude_santa(tmp_path_factory):
    """SYNTETISK streckteckning, bara för att testa API-flödet (inte en riktig deltagarteckning)."""
    p = tmp_path_factory.mktemp("live") / "santa.jpg"
    im = Image.new("RGB", (512, 512), "white"); d = ImageDraw.Draw(im)
    d.ellipse([180, 200, 330, 350], fill=(240, 200, 170), outline="black"); d.polygon([(170, 220), (340, 220), (255, 60)], fill="red", outline="black")
    d.ellipse([245, 255, 265, 275], fill="red"); d.polygon([(190, 300), (320, 300), (255, 450)], fill="white", outline="black")
    im.save(p); return str(p)


def test_live_1_single_analysis(svc, crude_santa):
    a = svc.analyze(crude_santa)
    features.validate(a)
    save_report("1_single_analysis", {"features": a, "usage": dict(svc.usage), "settings": svc.settings.meta()})


def test_live_2_generate_and_analyse_generated(svc, tmp_path, crude_santa):
    prof = features.profile([svc.analyze(crude_santa)])
    png = svc.generate(features.image_prompt(prof))
    assert png.startswith(b"\x89PNG")
    (tmp_path / "gen.png").write_bytes(png)
    ref = svc.analyze(str(tmp_path / "gen.png"))
    qc = features.quality_check(prof, ref)
    save_report("2_generate_and_analyse", {"qc": qc, "usage": dict(svc.usage), "png_bytes": len(png)})


def test_live_3_analysis_repeatability(svc, crude_santa):
    """Samma bild två gånger utan cache: hur mycket går det att lita på analysen?"""
    a, b = svc.analyze(crude_santa), svc.analyze(crude_santa)
    diff = {k: [a[k], b[k]] for k in a if a[k] != b[k]}
    save_report("3_repeatability", {"distance_between_two_runs": features.distance(a, b), "differing_fields": diff})


@pytest.mark.skipif(not os.getenv("LIVE_DRAWINGS_DIR"), reason="LIVE_DRAWINGS_DIR saknas")
def test_live_4_full_run_on_real_drawings(tmp_path):
    files = sorted(p for p in Path(os.environ["LIVE_DRAWINGS_DIR"]).iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
    assert len(files) >= 10, "minst 10 riktiga teckningar krävs"
    drawings = {}
    for n, p in enumerate(files):
        q = tmp_path / f"t{n:03d}.jpg"; Image.open(p).convert("RGB").save(q); drawings[q.stem] = str(q)  # samma format som importen
    s = OpenAIService()
    draft = pipeline.build_draft(s, drawings, str(tmp_path))
    res = pipeline.lock(str(tmp_path))
    again = pipeline.lock(str(tmp_path))
    assert [r["id"] for r in res["ranking"]] == [r["id"] for r in again["ranking"]]
    dists = [r["distance"] for r in res["ranking"]]
    save_report("4_full_run", {
        "n_drawings": len(files), "qc": draft["qc"], "attempt": draft["attempt"], "usage": s.usage, "estimated_cost_usd": cost(s.usage),
        "distance_min_max_spread": [min(dists), max(dists), max(dists) - min(dists)], "n_tied": sum(r["tied"] for r in res["ranking"]),
        "top5": [{"id": r["id"], "rank": r["rank"], "distance": r["distance"]} for r in res["ranking"][:5]],
        "settings": s.settings.meta(),
    })
    print("\nRapport:", REPORT)
