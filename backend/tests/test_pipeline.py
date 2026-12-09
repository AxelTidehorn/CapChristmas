"""MOCKTESTER: fejkad OpenAI-klient. Verifierar vår logik, inte OpenAI-modellernas beteende (se tests/test_live.py)."""
import base64, io, json, os, sys, time
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from PIL import Image

import features, pipeline
from services.openai_service import OpenAIService, Settings


def base_features(**over):
    f = {"observations": "obs"}
    for k, (t, spec, _, _) in features.FIELDS.items():
        f[k] = 50 if t == "num" else (spec[0] if t == "enum" else False)
    f.update(over)
    return f


class FakeClient:
    """nose_size = bildens ljushet i 0–100; genererad bild har gråton `gen_shade`."""
    def __init__(self, bad_first=False, gen_shade=128):
        self.lums, self.kwargs, self.prompts, self.bad, self.gen_shade = [], [], [], bad_first, gen_shade
        self.responses = NS(create=self._resp)
        self.images = NS(generate=self._gen)

    def _resp(self, **kw):
        assert kw["text"]["format"]["strict"] and kw["text"]["format"]["schema"] == features.schema()
        self.kwargs.append(kw)
        url = kw["input"][0]["content"][1]["image_url"]
        lum = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).convert("L").getpixel((0, 0))
        self.lums.append(lum)
        if self.bad:
            self.bad = False
            return NS(output_text="{}", usage=NS(input_tokens=10, output_tokens=1))
        return NS(output_text=json.dumps(base_features(nose_size=round(lum / 255 * 100))), usage=NS(input_tokens=1000, output_tokens=200))

    def _gen(self, **kw):
        self.prompts.append(kw["prompt"])
        buf = io.BytesIO(); Image.new("RGB", (16, 16), (self.gen_shade,) * 3).save(buf, "PNG")
        return NS(data=[NS(b64_json=base64.b64encode(buf.getvalue()).decode())], usage=NS(input_tokens=100, output_tokens=4000))


def svc(**kw):
    return OpenAIService(FakeClient(**kw), Settings(analysis_passes=1))


def make_drawings(tmp_path, shades):
    d = {}
    for n, sh in enumerate(shades):
        p = tmp_path / f"t{n:02d}.jpg"; Image.new("RGB", (32, 32), (sh,) * 3).save(p, "JPEG"); d[f"t{n:02d}"] = str(p)
    return d


# ---------- konfiguration ----------

def test_settings_defaults_and_env(monkeypatch):
    s = Settings()
    assert (s.vision_model, s.image_model, s.reasoning_effort) == ("gpt-6.2-sol", "gpt-image-2.6-sunburst", "low")
    monkeypatch.setenv("OPENAI_VISION_MODEL", "x"); monkeypatch.setenv("OPENAI_IMAGE_MODEL", "y"); monkeypatch.setenv("OPENAI_REASONING_EFFORT", "")
    s = Settings()
    assert (s.vision_model, s.image_model) == ("x", "y")


def test_responses_call_has_reasoning_and_no_temperature(tmp_path):
    v = svc(); v.analyze(make_drawings(tmp_path, [100])["t00"])
    kw = v.client.kwargs[0]
    assert "temperature" not in kw and kw["reasoning"] == {"effort": "low"} and kw["model"] == "gpt-6.2-sol"
    v2 = OpenAIService(FakeClient(), Settings(reasoning_effort="")); v2.analyze(make_drawings(tmp_path, [100])["t00"])
    assert "reasoning" not in v2.client.kwargs[0]


def test_usage_is_tracked(tmp_path):
    v = svc(); v.analyze(make_drawings(tmp_path, [100])["t00"]); v.generate("p")
    assert v.usage["vision_calls"] == 1 and v.usage["vision_input_tokens"] == 1000 and v.usage["image_output_tokens"] == 4000


# ---------- matchning ----------

def test_profile_mean_mode_majority():
    a = [base_features(nose_size=20, hat_shape="round", has_belt=True), base_features(nose_size=40, hat_shape="round", has_belt=True),
         base_features(nose_size=90, hat_shape="none", has_belt=False)]
    p = features.profile(a)
    assert p["nose_size"] == 50 and p["hat_shape"] == "round" and p["has_belt"] is True


def test_distance_properties_and_validation():
    a, b = base_features(), base_features(nose_size=100, beard_shape="none")
    assert features.distance(a, a) == 0 and features.distance(a, b) == features.distance(b, a) > 0
    for bad in ({**a, "nose_size": 101}, {**a, "extra": 1}):
        with pytest.raises(ValueError):
            features.validate(bad)
    assert features.image_prompt(features.profile([a, b]))


def test_graded_distance_is_finer_than_binary():
    ref = base_features(hat_shape="pointed_drooping", hat_color="red")
    assert 0 < features.distance(base_features(hat_shape="pointed_straight", hat_color="red"), ref) \
             < features.distance(base_features(hat_shape="none", hat_color="red"), ref)
    assert features.distance(base_features(hat_color="pink"), ref) < features.distance(base_features(hat_color="blue"), ref)
    assert features.distance(base_features(nose_size=51), base_features()) < features.distance(base_features(nose_size=60), base_features())
    for k, pairs in features.NEAR.items():  # tabellerna får bara referera till giltiga värden
        assert all(v in features.FIELDS[k][1] for p in pairs for v in p)
    assert all(v in features.COLORS for p in features.NEAR_COLOR for v in p)


def test_exact_ties_share_rank():
    r = features.rank({"b": base_features(), "a": base_features(), "c": base_features(nose_size=0), "d": base_features(nose_size=100)}, base_features())
    assert [(x["id"], x["rank"], x["tied"]) for x in r] == [("a", 1, True), ("b", 1, True), ("c", 3, True), ("d", 3, True)]
    assert features.rank({"a": base_features(), "b": base_features(nose_size=10)}, base_features())[1]["rank"] == 2


# ---------- kvalitetskontroll ----------

def test_quality_check_flags_drift_and_names_fields():
    prof = base_features()
    assert features.quality_check(prof, prof)["ok"]
    qc = features.quality_check(prof, base_features(hat_shape="none", beard_shape="none", nose_shape="none", body_shape="other", nose_size=0), threshold=0.05)
    assert not qc["ok"] and qc["worst_fields"][0]["field"] in {"hat_shape", "beard_shape", "nose_shape", "body_shape"}


# ---------- pipeline ----------

def test_draft_then_lock_ranks_against_analysed_generated_image(tmp_path):
    v = svc()
    d = make_drawings(tmp_path, [255, 153, 51, 0])  # nose_size 100, 60, 20, 0; profil 45; genererad bild 128 → 50
    draft = pipeline.build_draft(v, d, str(tmp_path))
    assert draft["average_ai"]["features"]["nose_size"] == 50 and draft["profile"]["nose_size"] == 45
    assert "ranking" not in draft and (tmp_path / "average_ai.png").exists() and (tmp_path / "average_pixel.png").exists()
    assert len(v.client.lums) == 5 and "nose" in v.client.prompts[0]
    res = pipeline.lock(str(tmp_path))
    assert [r["id"] for r in res["ranking"]] == ["t01", "t02", "t00", "t03"]  # |60-50|<|20-50|<|100-50|<|0-50| → 10,30,50,50
    assert res["ranking"][2]["rank"] == res["ranking"][3]["rank"] == 3 and res["ranking"][2]["tied"]
    assert res["method"]["usage"]["vision_calls"] == 5 and res["method"]["algo_version"] and "analyses" not in res


def test_regenerate_reuses_participant_analyses(tmp_path):
    v = svc(); d = make_drawings(tmp_path, [200, 100])
    pipeline.build_draft(v, d, str(tmp_path)); calls = len(v.client.lums)
    v.client.gen_shade = 30
    draft = pipeline.regenerate(v, str(tmp_path))
    assert draft["attempt"] == 2 and len(v.client.lums) == calls + 1  # bara den nya bilden analyseras
    assert draft["average_ai"]["features"]["nose_size"] == 12 and (tmp_path / "average_ai_attempt1.png").exists()


def test_analysis_cache_makes_rerun_free(tmp_path):
    v = svc(); d = make_drawings(tmp_path, [200, 100])
    pipeline.build_draft(v, d, str(tmp_path)); n = len(v.client.lums)
    pipeline.build_draft(v, d, str(tmp_path))
    assert len(v.client.lums) == n + 1


def test_retry_on_invalid_model_output(tmp_path):
    v = svc(bad_first=True)
    assert v.analyze(make_drawings(tmp_path, [100])["t00"])["nose_size"] == 39 and len(v.client.lums) == 2


def test_api_flow_draft_regenerate_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("CAPXMAS_DATA", str(tmp_path))
    import app as appmod
    from fastapi.testclient import TestClient
    shared = svc()
    monkeypatch.setattr(appmod, "get_service", lambda: shared)
    t = TestClient(appmod.app)

    def wait():
        for _ in range(100):
            if t.get("/api/status").json()["state"] != "running": break
            time.sleep(0.05)
        assert t.get("/api/status").json()["state"] == "done", t.get("/api/status").json()

    files = []
    for n in range(3):
        buf = io.BytesIO(); Image.new("RGB", (40, 40), (n * 80,) * 3).save(buf, "PNG")
        files.append(("files", (f"a{n}.png", buf.getvalue(), "image/png")))
    files.append(("files", ("bad.png", b"nope", "image/png")))
    r = t.post("/api/drawings", files=files, data={"raw": "true"}).json()
    assert len(r["saved"]) == 3 and r["rejected"][0]["file"] == "bad.png"
    assert t.post("/api/analyze").status_code == 200; wait()
    assert t.get("/api/result").status_code == 404  # ingen ranking före låsning
    d = t.get("/api/draft").json()
    assert d["attempt"] == 1 and "ranking" not in d and not d["locked"]
    assert t.post("/api/regenerate").status_code == 200; wait()
    assert t.get("/api/draft").json()["attempt"] == 2
    assert t.post("/api/lock").json()["n"] == 3
    assert len(t.get("/api/result").json()["ranking"]) == 3 and t.get("/api/draft").json()["locked"]
    assert t.post("/api/regenerate").status_code == 409  # låst
    assert t.get("/api/average_ai.png").status_code == 200 and t.get("/api/average_pixel.png").status_code == 200
    assert t.get("/api/drawings/..%2Fx").status_code == 404


# ---------- show ----------

def _result(n=8):
    dist = {"hat_direction": {"tip_falls_right": 6, "upright": 2}, "beard_length": {"mean": 50, "min": 10, "max": 90, "p25": 30, "p75": 70}, "secret": {"x": 1}}
    rk = [{"id": f"t{i:03d}", "rank": 1 if i < 2 else i + 1, "distance": i / 10, "tied": i < 2} for i in range(n)]
    return {"ranking": rk, "distribution": dist}


def test_show_state_machine_manual_after_reveal_and_no_early_leak():
    from presentation import Presentation, view, durations
    now = [0.0]; p = Presentation(clock=lambda: now[0]); res = _result(); n = 8
    assert view(p, None)["ready"] is False
    v = view(p, res); assert v["phase"] == "standby" and "winners" not in v and "ranking" not in v
    p.act("start", n); assert view(p, res)["phase"] == "composite"
    now[0] += 6; v = view(p, res); assert v["phase"] == "composite" and "winners" not in v and "candidates" not in v and "distribution" not in v
    now[0] += 2; v = view(p, res); assert v["phase"] == "profile" and "candidates" not in v and len(v["order"]) == n
    assert set(v["distribution"]) == {"hat_direction", "beard_length"} and "winners" not in v and "ranking" not in v  # bara valda fält, inget om bidrag
    now[0] += 3600; assert view(p, res)["phase"] == "profile"  # profilen är manuell
    p.act("advance", n); assert view(p, res)["phase"] == "identify"
    now[0] += durations(n)["identify"]; v = view(p, res)
    assert v["phase"] == "narrowing" and len(v["candidates"]) == 5 and "winners" not in v
    p.act("pause", n); now[0] += 100; v = view(p, res); assert v["phase"] == "narrowing" and not v["running"]  # pausad flyttas inte
    p.act("resume", n); now[0] += 5.1; v = view(p, res)
    assert v["phase"] == "reveal" and [w["id"] for w in v["winners"]] == ["t000", "t001"] and "top5" not in v and "ranking" not in v
    now[0] += 3600; assert view(p, res)["phase"] == "reveal"  # reveal flyttas aldrig automatiskt
    p.act("advance", n); v = view(p, res); assert v["phase"] == "top5" and len(v["top5"]) == 5 and "deviant" not in v and "ranking" not in v
    p.act("advance", n); v = view(p, res); assert v["phase"] == "deviant" and v["deviant"]["id"] == "t007" and "ranking" not in v
    now[0] += 3600; assert view(p, res)["phase"] == "deviant"
    p.act("advance", n); assert len(view(p, res)["ranking"]) == n
    p.act("advance", n); assert view(p, res)["phase"] == "gallery"  # sista steget
    p.act("back", n); assert view(p, res)["phase"] == "deviant"
    p.act("reset", n); assert view(p, res)["phase"] == "standby"
    p.act("replay", n); assert view(p, res)["phase"] == "composite"


def test_show_api_requires_lock_and_reads_locked_result(tmp_path, monkeypatch):
    import app as appmod
    from fastapi.testclient import TestClient
    monkeypatch.setattr(appmod, "RESULT", tmp_path / "result.json")  # appmod är cachad från tidigare test
    appmod.pres.reset()
    t = TestClient(appmod.app)
    assert t.get("/api/show").json()["ready"] is False and t.post("/api/show/start").status_code == 409
    (tmp_path / "result.json").write_text(json.dumps(_result()))
    assert t.post("/api/show/start").json()["phase"] == "composite"
    assert t.post("/api/show/nonsens").status_code == 404
    assert t.get("/show").status_code == 200 and b"MATCH FOUND" in t.get("/show").content


def test_medium_is_fixed_not_analysed_and_skill_drives_prompt():
    assert "art_style" not in features.FIELDS and "skill_level" in features.FIELDS and "stylization" in features.FIELDS
    lo, hi = features.image_prompt(base_features(skill_level=5)), features.image_prompt(base_features(skill_level=95))
    assert "childlike" in lo and "polished" in hi and features.MEDIUM in lo and features.MEDIUM in hi
    for w in ("colored pencil", "vector", "watercolor"):  # inget annat medium än den fasta inställningen får smyga in
        assert w not in lo.lower() and w not in hi.lower()
    assert "tusch" in features.MEDIUM
    assert features.distance(base_features(skill_level=10), base_features(skill_level=90)) > 0.02


# ---------- noggrann analys: konsensus, osäkerhet, detaljerad prompt ----------

def test_consensus_median_mode_and_spread():
    a = [base_features(nose_size=10, hat_direction="upright", has_sack=True), base_features(nose_size=50, hat_direction="upright", has_sack=True),
         base_features(nose_size=60, hat_direction="tip_falls_left", has_sack=False)]
    c = features.consensus(a)
    assert c["nose_size"] == 50 and c["hat_direction"] == "upright" and c["has_sack"] is True
    assert c["analysis_spread"] > 0 and features.consensus([a[0]])["analysis_spread"] == 0
    features.validate(c)  # konsensus är fortfarande giltig analys


def test_passes_are_made_and_flagged_when_unstable(tmp_path):
    v = OpenAIService(FakeClient(), Settings(analysis_passes=3))
    a = v.analyze(make_drawings(tmp_path, [100])["t00"])
    assert len(v.client.lums) == 3 and a["analysis_spread"] == 0
    assert v.client.kwargs[0]["input"][0]["content"][1]["detail"] == "high"


def test_unstable_analyses_listed_in_result(tmp_path):
    d = make_drawings(tmp_path, [200, 100])
    pipeline.build_draft(svc(), d, str(tmp_path))
    draft = json.loads((tmp_path / "draft.json").read_text()); draft["analyses"]["t01"]["analysis_spread"] = 0.9
    (tmp_path / "draft.json").write_text(json.dumps(draft))
    assert pipeline.lock(str(tmp_path))["uncertain_analyses"] == ["t01"]


def test_prompt_covers_framing_hat_beard_sack_and_coloring_care():
    p = features.image_prompt(base_features(body_extent="face_only", body_shape="none", pose="none", view="profile", hat_size=100, hat_direction="tip_falls_right",
                                            beard_length=75, nose_shape="triangular", nose_size=90, has_sack=False, glasses=True, fill_neatness=5, fill_coverage=40))
    for w in ("Show only the face and hat", "side profile", "twice the head height", "flops down to the viewer's right", "reaching the belt line",
              "very large ball-like", "triangular", "round glasses", "very sloppy", "No sack", "No body visible"):
        assert w in p, w
    q = features.image_prompt(base_features(body_extent="full_body", has_sack=True, sack_size=80, fill_neatness=95, fill_coverage=100))
    assert "WHOLE figure" in q and "a sack of gifts" in q and "very neat" in q and "completely colored in" in q


def test_profile_framed_fields_only_over_modal_extent():
    a = [base_features(body_extent="full_body", head_share=25, has_legs_boots=True, pose="arms_down") for _ in range(2)] + \
        [base_features(body_extent="face_only", head_share=100, has_legs_boots=False, pose="none") for _ in range(1)]
    p = features.profile(a)
    assert p["body_extent"] == "full_body" and p["head_share"] == 25 and p["has_legs_boots"] is True and p["pose"] == "arms_down"
    q = features.image_prompt(p)
    assert "tip tip" not in q and ", ." not in q and "legs and boots" in q and "Not drawn: " in q  # ben följer utsnittet; bälte m.m. saknas i basfallet
    face = features.image_prompt(base_features(body_extent="face_only"))
    assert "legs and boots" not in face and "No body visible" in face


def test_thumb_endpoint(tmp_path, monkeypatch):
    import app as appmod
    from fastapi.testclient import TestClient
    monkeypatch.setattr(appmod, "DATA", tmp_path); monkeypatch.setattr(appmod, "DRAW", tmp_path / "drawings"); (tmp_path / "drawings").mkdir()
    Image.new("RGB", (1200, 900), "red").save(tmp_path / "drawings" / "t001.jpg")
    t = TestClient(appmod.app)
    r = t.get("/api/thumbs/t001"); assert r.status_code == 200
    assert max(Image.open(io.BytesIO(r.content)).size) == 320
    assert t.get("/api/thumbs/..%2Fx").status_code == 404 and t.get("/api/thumbs/nope").status_code == 404


def test_distribution_numeric_has_spread_and_cats_count():
    a = [base_features(nose_size=v, hat_direction="upright" if v < 80 else "tip_falls_left") for v in (10, 30, 50, 70, 90)]
    d = features.distribution(a)
    assert d["nose_size"] == {"mean": 50, "min": 10, "max": 90, "p25": 30, "p75": 70} and d["hat_direction"] == {"tip_falls_left": 1, "upright": 4}
