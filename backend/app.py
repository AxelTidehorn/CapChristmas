import io, json, os, threading
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

import pipeline
from imaging.registration import RegistrationError, register
from imaging.template import print_svg, sheet_svg
from presentation import Presentation, view
from services.openai_service import OpenAIService

DATA = Path(os.getenv("CAPXMAS_DATA", Path(__file__).parent.parent / "data"))
DRAW = DATA / "drawings"
AVG = DATA / "average_ai.png"
PIXAVG = DATA / "average_pixel.png"
RESULT = DATA / "result.json"
DRAFT = DATA / "draft.json"
MAX_BYTES = 20 * 1024 * 1024
ORIG, NAMES, META = DATA / "originals", DATA / "names", DATA / "meta.json"
for d in (DRAW, ORIG, NAMES):
    d.mkdir(parents=True, exist_ok=True)

app = FastAPI()
status = {"state": "idle", "step": "", "done": 0, "total": 0, "error": None}
lock = threading.Lock()


def get_service():
    return OpenAIService()  # kräver OPENAI_API_KEY i miljön


def drawings() -> dict[str, str]:
    return {p.stem: str(p) for p in sorted(DRAW.glob("*.jpg"))}


def meta() -> dict:
    return json.loads(META.read_text()) if META.exists() else {}


def save_meta(m: dict):
    META.write_text(json.dumps(m, ensure_ascii=False, indent=1))


def new_id() -> str:
    n = 1
    while (DRAW / f"t{n:03d}.jpg").exists() or (ORIG / f"t{n:03d}.jpg").exists():
        n += 1
    return f"t{n:03d}"


def apply_registration(id: str, corners=None) -> dict:
    """Läser originalfotot, rättar perspektivet och skriver teckning + namnlapp. Namnlappen går aldrig till analysen."""
    bgr = cv2.imread(str(ORIG / f"{id}.jpg"))
    r = register(bgr, corners)
    cv2.imwrite(str(DRAW / f"{id}.jpg"), r["draw"], [cv2.IMWRITE_JPEG_QUALITY, 92])
    cv2.imwrite(str(NAMES / f"{id}.jpg"), r["name"], [cv2.IMWRITE_JPEG_QUALITY, 92])
    return {"status": "review" if r["needs_review"] else "ok", "warnings": r["warnings"]}


@app.get("/api/template.svg")
def template_svg():
    return Response(sheet_svg(), media_type="image/svg+xml")


@app.get("/print")
def print_page():
    return HTMLResponse('<!doctype html><title>Mall</title><style>@page{size:A4 landscape;margin:0}body{margin:0}svg{display:block}</style>'
                        + print_svg())


@app.post("/api/drawings")
async def upload(files: list[UploadFile] = File(...), raw: bool = Form(False)):
    """raw=True: bilden är redan en färdig teckning (testläge). Annars ett foto av utskriven mall."""
    saved, rejected, m = [], [], meta()
    for f in files:
        try:
            data = await f.read()
            if len(data) > MAX_BYTES:
                raise ValueError("filen är större än 20 MB")
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
            id = new_id()
            if raw:
                im.thumbnail((1536, 1536))
                im.save(DRAW / f"{id}.jpg", quality=90)
                m[id] = {"name": "", "status": "ok", "warnings": [], "has_name": False}
            else:
                im.thumbnail((3200, 3200))
                im.save(ORIG / f"{id}.jpg", quality=92)
                try:
                    m[id] = {"name": "", "has_name": True, **apply_registration(id)}
                except RegistrationError as e:
                    m[id] = {"name": "", "status": "failed", "warnings": [str(e)], "has_name": False}
            saved.append(id)
        except Exception as e:
            rejected.append({"file": f.filename, "error": str(e)})
    save_meta(m)
    return {"saved": [i for i in saved if m[i]["status"] != "failed"], "failed": [i for i in saved if m[i]["status"] == "failed"],
            "rejected": rejected, "total": len(drawings())}


@app.get("/api/entries")
def entries():
    return [{"id": i, **v} for i, v in sorted(meta().items())]


def entry(id: str) -> dict:
    m = meta()
    if id not in m:
        raise HTTPException(404)
    return m


@app.post("/api/names/read")
def read_names():
    """Förifyller namn som saknas genom att läsa namnlapparna med vision-modellen. Arrangören kollar igenom resultatet."""
    from concurrent.futures import ThreadPoolExecutor
    m = meta()
    todo = [i for i, v in m.items() if v.get("has_name") and not v["name"] and (NAMES / f"{i}.jpg").exists()]
    svc = get_service()

    def one(i):
        try:
            return i, svc.read_name(str(NAMES / f"{i}.jpg"))
        except Exception:
            return i, ""  # en misslyckad läsning ska inte stoppa resten; namnet skrivs då för hand

    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, todo))
    m = meta()  # läs om ifall något ändrats under tiden
    for i, n in res:
        if i in m and not m[i]["name"] and n:
            m[i].update(name=n, name_auto=True)
    save_meta(m)
    return {"tried": len(todo), "read": sum(1 for _, n in res if n)}


@app.post("/api/entries/{id}/name")
def set_name(id: str, body: dict):
    m = entry(id)
    m[id]["name_auto"] = False
    m[id]["name"] = str(body.get("name", "")).strip()[:60]
    save_meta(m)
    return m[id]


@app.post("/api/entries/{id}/corners")
def set_corners(id: str, body: dict):
    """body.points: fyra markörcentrum i originalbildens pixlar (övre vä, övre hö, nedre hö, nedre vä)."""
    m = entry(id)
    pts = body.get("points")
    if not (isinstance(pts, list) and len(pts) == 4 and all(len(p) == 2 for p in pts)):
        raise HTTPException(422, "fyra punkter krävs")
    m[id].update(apply_registration(id, [[float(x), float(y)] for x, y in pts]), has_name=True)
    save_meta(m)
    return m[id]


@app.delete("/api/entries/{id}")
def delete_entry(id: str):
    m = entry(id)
    for p in (DRAW / f"{id}.jpg", ORIG / f"{id}.jpg", NAMES / f"{id}.jpg"):
        p.unlink(missing_ok=True)
    del m[id]
    save_meta(m)
    return {"ok": True}


@app.get("/api/entries/{id}/{kind}")
def entry_image(id: str, kind: str):
    entry(id)
    p = {"original": ORIG, "name": NAMES}.get(kind)
    if p is None or not (p / f"{id}.jpg").exists():
        raise HTTPException(404)
    return FileResponse(p / f"{id}.jpg")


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


def with_names(v: dict) -> dict:
    """Namn lämnar servern först när visningen nått avslöjandet (view() har redan grindat vinnare/topp5/galleri)."""
    ids = {x["id"] for k in ("winners", "top5", "ranking") for x in v.get(k, [])}
    if "deviant" in v:
        ids.add(v["deviant"]["id"])
    if ids:
        m = meta()
        v["names"] = {i: m[i]["name"] for i in ids if m.get(i, {}).get("name")}
    return v


@app.get("/api/show")
def show_state():
    return with_names(view(pres, locked_result()))


@app.post("/api/show/{action}")
def show_action(action: str):
    r = locked_result()
    if r is None:
        raise HTTPException(409, "Resultatet är inte låst än")
    try:
        pres.act(action, len(r["ranking"]))
    except ValueError:
        raise HTTPException(404, "Okänd åtgärd")
    return with_names(view(pres, r))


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
    for p in [*DRAW.glob("*.jpg"), *ORIG.glob("*.jpg"), *NAMES.glob("*.jpg"), META, *(DATA / "thumbs").glob("*.jpg"), *DATA.glob("average_ai_attempt*.png"), AVG, PIXAVG, RESULT, DRAFT, *(DATA / "analysis_cache").glob("*.json")]:
        p.unlink(missing_ok=True)
    pres.reset()
    status.update(state="idle", step="", done=0, total=0, error=None)
    return {"ok": True}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
