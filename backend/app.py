import io, json, os, threading
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

import pipeline
from presentation import Presentation, view
from services.openai_service import OpenAIService

DATA = Path(os.getenv("CAPXMAS_DATA", Path(__file__).parent.parent / "data"))
DRAW = DATA / "drawings"
AVG = DATA / "average_ai.png"
PIXAVG = DATA / "average_pixel.png"
RESULT = DATA / "result.json"
DRAFT = DATA / "draft.json"
MAX_BYTES = 20 * 1024 * 1024
DRAW.mkdir(parents=True, exist_ok=True)

app = FastAPI()
status = {"state": "idle", "step": "", "done": 0, "total": 0, "error": None}
lock = threading.Lock()


def get_service():
    return OpenAIService()  # kräver OPENAI_API_KEY i miljön


def drawings() -> dict[str, str]:
    return {p.stem: str(p) for p in sorted(DRAW.glob("*.jpg"))}


@app.post("/api/drawings")
async def upload(files: list[UploadFile] = File(...)):
    saved, rejected = [], []
    for f in files:
        raw = await f.read()
        try:
            if len(raw) > MAX_BYTES:
                raise ValueError("filen är större än 20 MB")
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
            im.thumbnail((1536, 1536))
            n = len(list(DRAW.glob("*.jpg"))) + 1
            while (DRAW / f"t{n:03d}.jpg").exists():
                n += 1
            im.save(DRAW / f"t{n:03d}.jpg", quality=90)
            saved.append(f"t{n:03d}")
        except Exception as e:
            rejected.append({"file": f.filename, "error": str(e)})
    return {"saved": saved, "rejected": rejected, "total": len(drawings())}


@app.get("/api/drawings")
def list_drawings():
    return {"ids": list(drawings())}


@app.get("/api/drawings/{id}")
def drawing(id: str):
    p = DRAW / f"{id}.jpg"
    if id not in drawings():  # whitelist mot path traversal
        raise HTTPException(404)
    return FileResponse(p)


def start_job(step: str, total: int, fn):
    with lock:
        if status["state"] == "running":
            raise HTTPException(409, "Ett jobb pågår redan")
        status.update(state="running", step=step, done=0, total=total, error=None)

    def job():
        try:
            fn()
            status.update(state="done", step="Klar")
        except Exception as e:
            status.update(state="failed", error=f"{type(e).__name__}: {e}")

    threading.Thread(target=job, daemon=True).start()
    return status


@app.get("/api/thumbs/{id}")
def thumb(id: str):
    """Miniatyr (320 px) för showen; cachad på disk med mtime i namnet så ersatta bilder aldrig ger gammal miniatyr."""
    if id not in drawings():
        raise HTTPException(404)
    src = DRAW / f"{id}.jpg"
    t = DATA / "thumbs" / f"{id}_{src.stat().st_mtime_ns}.jpg"
    if not t.exists():
        t.parent.mkdir(exist_ok=True)
        im = Image.open(src).convert("RGB")
        im.thumbnail((320, 320))
        im.save(t, quality=82)
    return FileResponse(t)


@app.post("/api/analyze")
def analyze():
    d = drawings()
    if len(d) < 2:
        raise HTTPException(400, "Minst 2 teckningar krävs")
    for p in (RESULT, DRAFT, AVG, PIXAVG):
        p.unlink(missing_ok=True)
    pres.reset()

    def prog(step, done, total):
        status.update(step=step, done=done, total=total)

    return start_job("Startar", len(d), lambda: pipeline.build_draft(get_service(), d, str(DATA), prog))


@app.post("/api/regenerate")
def regenerate():
    if not DRAFT.exists() or RESULT.exists():
        raise HTTPException(409, "Ingen olåst referens att generera om")
    return start_job("Genererar ny Genomsnittstomte", 1, lambda: pipeline.regenerate(get_service(), str(DATA)))


@app.get("/api/draft")
def draft():
    """Referensbild + kvalitetskontroll för arrangören. Innehåller ingen ranking."""
    if not DRAFT.exists():
        raise HTTPException(404, "Ingen referens än")
    d = json.loads(DRAFT.read_text())
    return {"attempt": d["attempt"], "qc": d["qc"], "locked": RESULT.exists(), "average_ai_features": d["average_ai"]["features"]}


@app.post("/api/lock")
def lock_result():
    if not DRAFT.exists():
        raise HTTPException(409, "Ingen referens att låsa")
    return {"ok": True, "n": len(pipeline.lock(str(DATA))["ranking"])}


@app.get("/api/status")
def get_status():
    return status


@app.get("/api/result")
def result():
    if not RESULT.exists():
        raise HTTPException(404, "Resultatet är inte låst än")
    return json.loads(RESULT.read_text())


pres = Presentation()


def locked_result():
    return json.loads(RESULT.read_text()) if RESULT.exists() else None


@app.get("/api/show")
def show_state():
    return view(pres, locked_result())


@app.post("/api/show/{action}")
def show_action(action: str):
    r = locked_result()
    if r is None:
        raise HTTPException(409, "Resultatet är inte låst än")
    try:
        pres.act(action, len(r["ranking"]))
    except ValueError:
        raise HTTPException(404, "Okänd åtgärd")
    return view(pres, r)


@app.get("/show")
def show_page():
    return FileResponse(Path(__file__).parent / "static" / "show.html")


@app.get("/api/average_ai.png")
def average():
    if not AVG.exists():
        raise HTTPException(404)
    return FileResponse(AVG, headers={"Cache-Control": "no-store"})


@app.get("/api/average_pixel.png")
def average_pixel():
    if not PIXAVG.exists():
        raise HTTPException(404)
    return FileResponse(PIXAVG, headers={"Cache-Control": "no-store"})


@app.delete("/api/session")
def reset():
    for p in [*DRAW.glob("*.jpg"), *(DATA / "thumbs").glob("*.jpg"), *DATA.glob("average_ai_attempt*.png"), AVG, PIXAVG, RESULT, DRAFT, *(DATA / "analysis_cache").glob("*.json")]:
        p.unlink(missing_ok=True)
    pres.reset()
    status.update(state="idle", step="", done=0, total=0, error=None)
    return {"ok": True}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
