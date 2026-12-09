import base64, io, json, os, sys
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from PIL import Image
import pipeline


def jpg(path, shade):
    Image.new("RGB", (64, 64), (shade,) * 3).save(path, "JPEG")


class FakeClient:
    """Matchningspoängen avläses ur drawing-bildens gråton: mörkare = längre från 'medelbilden' (vit)."""
    def __init__(self):
        self.calls = {"describe": 0, "prompt": 0, "match": 0, "edit_refs": 0}
        self.chat = NS(completions=NS(create=self._chat))
        self.images = NS(edit=self._edit)

    def _chat(self, **kw):
        content = kw["messages"][0]["content"]
        imgs = [c for c in content if c["type"] == "image_url"]
        if len(imgs) == 2:  # match
            self.calls["match"] += 1
            raw = base64.b64decode(imgs[1]["image_url"]["url"].split(",")[1])
            lum = Image.open(io.BytesIO(raw)).convert("L").getpixel((0, 0))
            out = {k: lum / 255 * 100 for k in pipeline.SCORE_KEYS}
        elif len(imgs) == 1:
            self.calls["describe"] += 1
            out = {k: "x" for k in pipeline.FEATURES}
        else:
            self.calls["prompt"] += 1
            out = {"prompt": "a santa"}
        return NS(choices=[NS(message=NS(content=json.dumps(out)))])

    def _edit(self, **kw):
        self.calls["edit_refs"] = len(kw["image"])
        buf = io.BytesIO(); Image.new("RGB", (8, 8), "white").save(buf, "PNG")
        return NS(data=[NS(b64_json=base64.b64encode(buf.getvalue()).decode())])


def test_two_step_pipeline(tmp_path):
    drawings = {}
    for n in range(20):  # fler än MAX_REFS
        p = tmp_path / f"t{n:02d}.jpg"; jpg(p, 255 - n * 10); drawings[f"t{n:02d}"] = str(p)
    c, avg = FakeClient(), tmp_path / "avg.png"
    png, ranking = pipeline.run(c, drawings, str(avg))
    assert avg.read_bytes() == png and png.startswith(b"\x89PNG")
    assert c.calls == {"describe": 20, "prompt": 1, "match": 20, "edit_refs": 16}
    assert [r["id"] for r in ranking][:2] == ["t00", "t01"]  # ljusast = mest lik
    assert [r["rank"] for r in ranking] == list(range(1, 21))


def test_rank_tiebreak_is_stable():
    r = pipeline.rank({"b": {"similarity": 50}, "a": {"similarity": 50}, "c": {"similarity": 60}})
    assert [x["id"] for x in r] == ["c", "a", "b"]


def test_api_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("CAPXMAS_DATA", str(tmp_path))
    import app as appmod
    from fastapi.testclient import TestClient
    monkeypatch.setattr(appmod, "get_client", FakeClient)
    t = TestClient(appmod.app)
    files = []
    for n in range(3):
        buf = io.BytesIO(); Image.new("RGB", (40, 40), (n * 80,) * 3).save(buf, "PNG")
        files.append(("files", (f"a{n}.png", buf.getvalue(), "image/png")))
    files.append(("files", ("bad.png", b"nope", "image/png")))
    r = t.post("/api/drawings", files=files).json()
    assert len(r["saved"]) == 3 and r["rejected"][0]["file"] == "bad.png"
    assert t.post("/api/analyze").status_code == 200
    import time
    for _ in range(50):
        if t.get("/api/status").json()["state"] != "running": break
        time.sleep(0.1)
    assert t.get("/api/status").json()["state"] == "done"
    assert t.get("/api/average.png").status_code == 200
    assert len(t.get("/api/result").json()["ranking"]) == 3
    assert t.get("/api/drawings/..%2Fx").status_code == 404
