import io, json, os, threading
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

import pipeline

DATA = Path(os.getenv("CAPXMAS_DATA", Path(__file__).parent.parent / "data"))
DRAW = DATA / "drawings"
AVG = DATA / "average.png"
RESULT = DATA / "result.json"
MAX_BYTES = 20 * 1024 * 1024
DRAW.mkdir(parents=True, exist_ok=True)

app = FastAPI()
status = {"state": "idle", "step": "", "done": 0, "total": 0, "error": None}
lock = threading.Lock()


def get_client():
    from openai import OpenAI  # kräver OPENAI_API_KEY i miljön
    return OpenAI()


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


@app.post("/api/analyze")
def analyze():
    d = drawings()
    if len(d) < 2:
        raise HTTPException(400, "Minst 2 teckningar krävs")
    with lock:
        if status["state"] == "running":
            raise HTTPException(409, "Analys pågår redan")
        status.update(state="running", step="Startar", done=0, total=len(d), error=None)
    RESULT.unlink(missing_ok=True)

    def job():
        try:
            def prog(step, done, total):
                status.update(step=step, done=done, total=total)
            _, ranking = pipeline.run(get_client(), d, str(AVG), prog)
            RESULT.write_text(json.dumps({"ranking": ranking}, ensure_ascii=False))
            status.update(state="done", step="Klar")
        except Exception as e:
            status.update(state="failed", error=f"{type(e).__name__}: {e}")

    threading.Thread(target=job, daemon=True).start()
    return status


@app.get("/api/status")
def get_status():
    return status


@app.get("/api/result")
def result():
    if not RESULT.exists():
        raise HTTPException(404, "Inget resultat än")
    return json.loads(RESULT.read_text())


@app.get("/api/average.png")
def average():
    if not AVG.exists():
        raise HTTPException(404)
    return FileResponse(AVG, headers={"Cache-Control": "no-store"})


@app.delete("/api/session")
def reset():
    for p in [*DRAW.glob("*.jpg"), AVG, RESULT]:
        p.unlink(missing_ok=True)
    status.update(state="idle", step="", done=0, total=0, error=None)
    return {"ok": True}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
