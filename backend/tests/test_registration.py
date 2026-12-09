import cv2, numpy as np, pytest
from imaging.registration import RegistrationError, register
from imaging.template import CARD, CENTERS, DRAW, R, RINGS, SCALE, sheet_svg

S = 4  # px/mm på det syntetiska arket


def bullseye(im, x, y, anchor, scale=1.0):
    for k, r in enumerate(RINGS[anchor]):
        cv2.circle(im, (int(x * S), int(y * S)), int(r * scale * S), (0, 0, 0) if k % 2 == 0 else (255, 255, 255), -1)


def make_sheet(decoy=False):
    """Rastrerad mall (cirklar + ett mönster i rityta och namnruta) som referens."""
    im = np.full((int(CARD[1] * S), int(CARD[0] * S), 3), 255, np.uint8)
    for i, (x, y) in enumerate(CENTERS):
        bullseye(im, x, y, i == 0)
    for box, col in ((DRAW, (0, 0, 200)), ((28, 174, 92, 18), (0, 150, 0))):
        x, y, w, h = (int(v * S) for v in box)
        cv2.rectangle(im, (x + 20, y + 20), (x + w // 2, y + h // 3), col, -1)   # asymmetriskt => rotation syns
        cv2.circle(im, (x + w - 40, y + h - 40), 25, (200, 0, 0), -1)
    if decoy:  # ögon i teckningen: liten cirkel med ring och pupill
        for x, y in ((60, 80), (95, 85)):
            bullseye(im, x, y, False, .4)
            bullseye(im, x + 5, y + 40, True, .3)
    return im


def photo(sheet, angle=0.0, tilt=0.0, out=(1600, 1600)):
    h, w = sheet.shape[:2]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    k = tilt * w
    dst = np.float32([[250 + k, 220], [out[0] - 250, 220 + k / 2], [out[0] - 250 - k / 3, out[1] - 200], [250, out[1] - 220]])
    M = cv2.getPerspectiveTransform(src, dst)
    M = np.vstack([cv2.getRotationMatrix2D((out[0] / 2, out[1] / 2), angle, 1), [0, 0, 1]]) @ M
    return cv2.warpPerspective(sheet, M, out, borderValue=(90, 90, 90)), M


def expected(sheet, box):
    x, y, w, h = (int(v * S) for v in box)
    return cv2.resize(sheet[y:y + h, x:x + w], (int(box[2] * SCALE), int(box[3] * SCALE)))


@pytest.mark.parametrize("angle,tilt", [(0, 0), (8, 0.08), (-12, 0.12), (180, 0.05), (90, 0.1), (-90, 0.1)])
@pytest.mark.parametrize("decoy", [False, True])
def test_registers_rotated_and_tilted(angle, tilt, decoy):
    sheet = make_sheet(decoy)
    r = register(photo(sheet, angle, tilt)[0])
    assert not r["needs_review"], r["warnings"]
    ref = make_sheet()
    for k, box in (("draw", DRAW), ("card", (0, 0, *CARD))):
        diff = np.abs(r[k].astype(int) - expected(ref, box).astype(int)).mean()
        assert diff < 14, (k, diff)


def test_missing_circle_fails_and_manual_corners_fix_it():
    sheet = make_sheet()
    img, M = photo(sheet, 3, 0.05)
    pts = cv2.perspectiveTransform(np.float32([[(x * S, y * S)] for x, y in CENTERS]), M).reshape(-1, 2)
    broken = img.copy()
    x, y = pts[2].astype(int)
    broken[y - 90:y + 90, x - 90:x + 90] = 90
    with pytest.raises(RegistrationError):
        register(broken)
    r = register(broken, corners=pts.tolist())
    assert not r["needs_review"]
    assert np.abs(r["draw"].astype(int) - expected(sheet, DRAW).astype(int)).mean() < 14


def test_svg_has_circles_and_label():
    s = sheet_svg()
    assert s.startswith("<svg") and s.count("<text") == 1 and s.count("<circle") >= 4 * 3


def test_api_template_and_card_privacy(tmp_path, monkeypatch):
    monkeypatch.setenv("CAPXMAS_DATA", str(tmp_path))
    import importlib, app as appmod
    from fastapi.testclient import TestClient
    importlib.reload(appmod)
    t = TestClient(appmod.app)
    assert t.get("/api/template.svg").status_code == 200 and "<svg" in t.get("/print").text
    img, _ = photo(make_sheet(), 6, 0.06)
    ok = cv2.imencode(".jpg", img)[1].tobytes()
    bad = cv2.imencode(".jpg", np.full((300, 300, 3), 120, np.uint8))[1].tobytes()
    r = t.post("/api/drawings", files=[("files", ("a.jpg", ok, "image/jpeg")), ("files", ("b.jpg", bad, "image/jpeg"))]).json()
    assert r["saved"] == ["t001"] and r["failed"] == ["t002"]
    assert t.get("/api/drawings").json()["ids"] == ["t001"]
    assert cv2.imread(str(appmod.DRAW / "t001.jpg")).shape[:2] != cv2.imread(str(appmod.CARDS / "t001.jpg")).shape[:2]  # ritytan != hela kortet
    assert t.delete("/api/entries/t002").json()["ok"] and len(t.get("/api/entries").json()) == 1
    # hela kortet (med namnet) lämnas bara ut för vinnaren och först vid avslöjandet
    assert t.get("/api/cards/t001").status_code == 404
    monkeypatch.setattr(appmod, "locked_result", lambda: {"ranking": [{"id": "t001", "rank": 1, "distance": 0.1, "tied": False},
                                                                      {"id": "t009", "rank": 2, "distance": 0.2, "tied": False}], "distribution": {}})
    assert t.get("/api/cards/t001").status_code == 404           # standby
    appmod.pres.i = 5                                             # reveal
    assert t.get("/api/cards/t001").status_code == 200 and t.get("/api/cards/t009").status_code == 404
