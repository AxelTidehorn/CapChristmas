import base64, io, json, os, sys, time
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from PIL import Image

import features, pipeline
from services.openai_service import OpenAIService, Settings


def base_features(**over):
    f = {}
    for k, (t, spec, _, _) in features.FIELDS.items():
        f[k] = 5 if t == "num" else (spec[0] if t == "enum" else False)
    f.update(over)
    return f


class FakeClient:
    """Fejk av Responses/Images-API. Beskrivning ur bildens gråton: nose_size = ljushet/25.5. Genererad bild är mellangrå."""
    def __init__(self, bad_first=False):
        self.analyses, self.generated_prompt, self.bad = [], None, bad_first
        self.responses = NS(create=self._resp)
        self.images = NS(generate=self._gen)

    def _resp(self, **kw):
        assert kw["text"]["format"]["strict"] and kw["text"]["format"]["schema"] == features.schema()
        url = kw["input"][0]["content"][1]["image_url"]
        lum = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).convert("L").getpixel((0, 0))
        self.analyses.append(lum)
        if self.bad:
            self.bad = False
            return NS(output_text="{}")
        return NS(output_text=json.dumps(base_features(nose_size=round(lum / 25.5))))

    def _gen(self, **kw):
        self.generated_prompt = kw["prompt"]
        buf = io.BytesIO(); Image.new("RGB", (16, 16), (128,) * 3).save(buf, "PNG")
        return NS(data=[NS(b64_json=base64.b64encode(buf.getvalue()).decode())])


def svc(**kw):
    return OpenAIService(FakeClient(**kw), Settings(temperature="0"))


def make_drawings(tmp_path, shades):
    d = {}
    for n, sh in enumerate(shades):
        p = tmp_path / f"t{n:02d}.jpg"; Image.new("RGB", (32, 32), (sh,) * 3).save(p, "JPEG"); d[f"t{n:02d}"] = str(p)
    return d


def test_profile_mean_mode_majority():
    a = [base_features(nose_size=2, hat_shape="round", has_belt=True), base_features(nose_size=4, hat_shape="round", has_belt=True),
         base_features(nose_size=9, hat_shape="none", has_belt=False)]
    p = features.profile(a)
    assert p["nose_size"] == 5 and p["hat_shape"] == "round" and p["has_belt"] is True


def test_distance_properties_and_validation():
    a, b = base_features(), base_features(nose_size=10, beard_shape="none")
    assert features.distance(a, a) == 0 and features.distance(a, b) == features.distance(b, a) > 0
    with pytest.raises(ValueError):
        features.validate({**a, "nose_size": 11})
    with pytest.raises(ValueError):
        features.validate({**a, "extra": 1})
    assert features.image_prompt(features.profile([a, b]))  # renderar utan fel


def test_rank_tiebreak_stable():
    ref = base_features()
    r = features.rank({"b": base_features(), "a": base_features(), "c": base_features(nose_size=0)}, ref)
    assert [x["id"] for x in r] == ["a", "b", "c"]


def test_pipeline_ranks_against_analysed_generated_image(tmp_path):
    # nose_size från ljushet: 255→10, 153→6, 51→2, 0→0. Genererad referens (gråton 128) analyseras till nose_size 5.
    s = svc()
    d = make_drawings(tmp_path, [255, 153, 51, 0])
    res = pipeline.run(s, d, str(tmp_path))
    assert (tmp_path / "average_ai.png").exists() and (tmp_path / "average_pixel.png").exists()
    ref = res["average_ai"]["features"]
    assert ref["nose_size"] == 5  # referensen är analysen av den GENERERADE bilden …
    assert res["profile"]["nose_size"] == 4.5  # … inte profilens medelvärde (4.5)
    assert [r["id"] for r in res["ranking"]] == ["t01", "t02", "t00", "t03"]
    assert res["ranking"][0]["distance"] < res["ranking"][-1]["distance"]
    assert len(s.client.analyses) == 5  # 4 teckningar + 1 genererad
    assert "Nose:" in s.client.generated_prompt
    # reproducerbar: ranking är ren funktion av sparade analyser
    again = features.rank({r["id"]: r["features"] for r in res["ranking"]}, ref)
    assert [r["id"] for r in again] == [r["id"] for r in res["ranking"]]
    assert res["method"]["models"]["vision_model"] and res["method"]["algo_version"]


def test_analysis_cache_makes_rerun_free(tmp_path):
    s = svc(); d = make_drawings(tmp_path, [200, 100])
    pipeline.run(s, d, str(tmp_path)); n = len(s.client.analyses)
    pipeline.run(s, d, str(tmp_path))
    assert len(s.client.analyses) == n + 1  # bara genererade bilden analyseras om


def test_retry_on_invalid_model_output(tmp_path):
    s = svc(bad_first=True); p = make_drawings(tmp_path, [100])["t00"]
    assert s.analyze(p)["nose_size"] == 4 and len(s.client.analyses) == 2


def test_api_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("CAPXMAS_DATA", str(tmp_path))
    import app as appmod
    from fastapi.testclient import TestClient
    monkeypatch.setattr(appmod, "get_service", svc)
    t = TestClient(appmod.app)
    files = []
    for n in range(3):
        buf = io.BytesIO(); Image.new("RGB", (40, 40), (n * 80,) * 3).save(buf, "PNG")
        files.append(("files", (f"a{n}.png", buf.getvalue(), "image/png")))
    files.append(("files", ("bad.png", b"nope", "image/png")))
    r = t.post("/api/drawings", files=files).json()
    assert len(r["saved"]) == 3 and r["rejected"][0]["file"] == "bad.png"
    assert t.post("/api/analyze").status_code == 200
    for _ in range(50):
        if t.get("/api/status").json()["state"] != "running": break
        time.sleep(0.1)
    assert t.get("/api/status").json()["state"] == "done", t.get("/api/status").json()
    assert t.get("/api/average_ai.png").status_code == 200 and t.get("/api/average_pixel.png").status_code == 200
    assert len(t.get("/api/result").json()["ranking"]) == 3
    assert t.get("/api/drawings/..%2Fx").status_code == 404
