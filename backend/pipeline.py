"""Tvåstegs-pipeline: (1) generera Genomsnittstomte-bild, (2) matcha varje teckning mot den bilden.

All OpenAI-kontakt går via `client` (en openai.OpenAI) så att testerna kan injicera en fejk.
"""
import base64, io, json, os
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

# Modellnamn kan bytas via env utan kodändring.
VISION_MODEL = os.getenv("OPENAI_VISION_MODEL", "gpt-4.1")
IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1")
MAX_REFS = 16  # images.edit tar högst 16 indatabilder
FEATURES = ["form_proportioner", "farger", "nasa", "skagg", "mossa", "ansiktsdelar_placering"]
SCORE_KEYS = FEATURES + ["helhetsintryck"]  # likhetsvärdet = medel av dessa, 0–100


def _data_url(path: str, side: int = 768) -> str:
    im = Image.open(path).convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _ask_json(client, content: list) -> dict:
    r = client.chat.completions.create(
        model=VISION_MODEL,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": content}],
    )
    return json.loads(r.choices[0].message.content)


def _img(path):
    return {"type": "image_url", "image_url": {"url": _data_url(path)}}


# ---------- Steg 1: Genomsnittstomten ----------

def describe(client, path: str) -> dict:
    return _ask_json(client, [
        {"type": "text", "text": (
            "Detta är en handritad jultomte. Beskriv den kort och konkret som JSON med nycklarna: "
            + ", ".join(FEATURES) + ", ovrigt. Ange form, storlek relativt hela figuren och placering."
        )},
        _img(path),
    ])


def synthesize_prompt(client, descriptions: list[dict]) -> str:
    out = _ask_json(client, [{"type": "text", "text": (
        f"Här är beskrivningar av {len(descriptions)} handritade jultomtar:\n"
        + json.dumps(descriptions, ensure_ascii=False)
        + "\n\nFastställ den statistiskt genomsnittliga tomten: välj det vanligaste draget per egenskap och "
        "medelvärdet för storlekar/proportioner/placering. Skriv en bildgenereringsprompt på engelska "
        "som beskriver exakt denna tomte (form, proportioner, färger, näsa, skägg, mössa, placering av "
        "ansiktsdelar, återkommande detaljer) och som ber om en enkel handritad teckning på vitt papper "
        "i samma stil som referensbilderna, en ensam tomte, ingen text. Svara som JSON: {\"prompt\": \"...\"}"
    )}])
    return out["prompt"]


def generate_average(client, paths: list[str], descriptions: list[dict]) -> bytes:
    prompt = synthesize_prompt(client, descriptions)
    step = max(1, len(paths) / MAX_REFS)
    refs = [paths[int(i * step)] for i in range(min(MAX_REFS, len(paths)))]  # jämnt spridda, deterministiskt
    files = [(os.path.basename(p), open(p, "rb"), "image/jpeg") for p in refs]
    try:
        r = client.images.edit(
            model=IMAGE_MODEL, image=files, size="1024x1024",
            prompt="The reference images are hand drawings of Santa by different people. "
                   "Create ONE new drawing of the average Santa they represent: " + prompt,
        )
    finally:
        for _, f, _ in files:
            f.close()
    return base64.b64decode(r.data[0].b64_json)


# ---------- Steg 2: matchning mot Genomsnittstomten ----------

def match(client, avg_path: str, path: str) -> dict:
    out = _ask_json(client, [
        {"type": "text", "text": (
            "Bild 1 är referensen (Genomsnittstomten). Bild 2 är en deltagares teckning. Bedöm hur lik "
            "Bild 2 är Bild 1 visuellt, oavsett konstnärlig kvalitet. Ge heltalspoäng 0–100 som JSON med "
            "nycklarna: " + ", ".join(SCORE_KEYS) + ". Använd hela skalan och undvik avrundade tiotal."
        )},
        _img(avg_path), _img(path),
    ])
    scores = {k: float(out[k]) for k in SCORE_KEYS}
    return {"scores": scores, "similarity": sum(scores.values()) / len(scores)}


def rank(results: dict[str, dict]) -> list[dict]:
    """Högst likhet först; id är stabil tie-break."""
    order = sorted(results, key=lambda i: (-results[i]["similarity"], i))
    return [{"id": i, "rank": n + 1, **results[i]} for n, i in enumerate(order)]


# ---------- Orkestrering ----------

def run(client, drawings: dict[str, str], avg_path: str, progress=lambda step, done, total: None, workers=4) -> tuple[bytes, list[dict]]:
    """drawings: id -> filväg. Skriver Genomsnittstomten till avg_path och returnerar (png, ranking)."""
    ids = sorted(drawings)
    paths = [drawings[i] for i in ids]
    progress("Beskriver teckningar", 0, len(ids))
    with ThreadPoolExecutor(workers) as ex:
        descs = []
        for d in ex.map(lambda p: describe(client, p), paths):
            descs.append(d)
            progress("Beskriver teckningar", len(descs), len(ids))
    progress("Genererar Genomsnittstomten", 0, 1)
    png = generate_average(client, paths, descs)
    with open(avg_path, "wb") as f:
        f.write(png)
    progress("Genomsnittstomten klar", 1, 1)
    results, n = {}, 0
    with ThreadPoolExecutor(workers) as ex:
        for i, m in zip(ids, ex.map(lambda i: match(client, avg_path, drawings[i]), ids)):
            results[i] = m
            n += 1
            progress("Matchar mot Genomsnittstomten", n, len(ids))
    return png, rank(results)
