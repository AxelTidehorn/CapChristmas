import cv2, numpy as np, pytest
from imaging.registration import RegistrationError, register
from imaging.template import CARD, DICT, DRAW, MARKER, MARKERS, NAME, SCALE, sheet_svg

S = 4  # px/mm på det syntetiska arket


def make_sheet():
    """Rastrerad mall (markörer + ett mönster i rityta och namnruta) som referens."""
    im = np.full((int(CARD[1] * S), int(CARD[0] * S), 3), 255, np.uint8)
    d = cv2.aruco.getPredefinedDictionary(DICT)
    for i, (x, y) in MARKERS.items():
        m = cv2.aruco.generateImageMarker(d, i, int(MARKER * S), borderBits=1)
        im[int(y * S):int((y + MARKER) * S), int(x * S):int((x + MARKER) * S)] = m[..., None]
    for box, col in ((DRAW, (0, 0, 200)), (NAME, (0, 150, 0))):
        x, y, w, h = (int(v * S) for v in box)
        cv2.rectangle(im, (x + 20, y + 20), (x + w // 2, y + h // 3), col, -1)   # asymmetriskt => rotation syns
        cv2.circle(im, (x + w - 40, y + h - 40), 25, (200, 0, 0), -1)
    return im


def photo(sheet, angle=0.0, tilt=0.0, out=(1600, 1200), cut=None):
    h, w = sheet.shape[:2]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    k = tilt * w
    dst = np.float32([[150 + k, 120], [out[0] - 150, 120 + k / 2], [out[0] - 150 - k / 3, out[1] - 100], [150, out[1] - 120]])
    M = cv2.getPerspectiveTransform(src, dst)
    R = cv2.getRotationMatrix2D((out[0] / 2, out[1] / 2), angle, 1)
    M = np.vstack([R, [0, 0, 1]]) @ M
    img = cv2.warpPerspective(sheet, M, out, borderValue=(90, 90, 90))
    if cut:
        img = img.copy(); img[cut] = (90, 90, 90)
    return img, M


def expected(sheet, box):
    x, y, w, h = (int(v * S) for v in box)
    return cv2.resize(sheet[y:y + h, x:x + w], (int(box[2] * SCALE), int(box[3] * SCALE)))


@pytest.mark.parametrize("angle,tilt", [(0, 0), (8, 0.08), (-12, 0.12), (180, 0.05), (90, 0.1)])
def test_registers_rotated_and_tilted(angle, tilt):
    sheet = make_sheet()
    img, _ = photo(sheet, angle, tilt, out=(1600, 1600))
    r = register(img)
    assert not r["needs_review"], r["warnings"]
    for k, box in (("draw", DRAW), ("name", NAME)):
        diff = np.abs(r[k].astype(int) - expected(sheet, box).astype(int)).mean()
        assert diff < 12, (k, diff)


def test_three_markers_ok_but_flagged():
    sheet = make_sheet()
    img, M = photo(sheet, 5, 0.05, out=(1600, 1600))
    x, y = MARKERS[2]
    p = cv2.perspectiveTransform(np.float32([[[(x + MARKER / 2) * S, (y + MARKER / 2) * S]]]), M)[0, 0]
    r = int(MARKER * S * 1.4)
    img[int(p[1]) - r:int(p[1]) + r, int(p[0]) - r:int(p[0]) + r] = 90
    out = register(img)
    assert out["needs_review"] and "3 av 4" in out["warnings"][0]


def test_two_markers_fails_and_manual_corners_fix_it():
    sheet = make_sheet()
    img, M = photo(sheet, 3, 0.05, out=(1600, 1600))
    img[:, 800:] = 90   # tar bort höger sida => 2 markörer kvar
    with pytest.raises(RegistrationError):
        register(img)
    full, M = photo(sheet, 3, 0.05, out=(1600, 1600))
    cs = [(x + MARKER / 2, y + MARKER / 2) for x, y in (MARKERS[i] for i in range(4))]
    pts = cv2.perspectiveTransform(np.float32([[(x * S, y * S)] for x, y in cs]), M).reshape(-1, 2)
    r = register(full, corners=pts.tolist())
    assert not r["needs_review"]
    assert np.abs(r["draw"].astype(int) - expected(sheet, DRAW).astype(int)).mean() < 12


def test_svg_contains_all_markers_and_name_box():
    s = sheet_svg()
    assert s.startswith("<svg") and "Namn:" in s and s.count("<rect") > 40


def test_api_template_names_and_privacy(tmp_path, monkeypatch):
    monkeypatch.setenv("CAPXMAS_DATA", str(tmp_path))
    import importlib, app as appmod
    from fastapi.testclient import TestClient
    importlib.reload(appmod)
    t = TestClient(appmod.app)
    assert t.get("/api/template.svg").status_code == 200 and "<svg" in t.get("/print").text
    img, _ = photo(make_sheet(), 6, 0.06, out=(1600, 1600))
    ok = cv2.imencode(".jpg", img)[1].tobytes()
    bad = cv2.imencode(".jpg", np.full((300, 300, 3), 120, np.uint8))[1].tobytes()
    r = t.post("/api/drawings", files=[("files", ("a.jpg", ok, "image/jpeg")), ("files", ("b.jpg", bad, "image/jpeg"))]).json()
    assert r["saved"] == ["t001"] and r["failed"] == ["t002"]
    assert t.get("/api/entries/t001/name").status_code == 200 and t.get("/api/entries/t002/name").status_code == 404
    assert t.post("/api/entries/t001/name", json={"name": " Greta "}).json()["name"] == "Greta"
    assert t.get("/api/drawings").json()["ids"] == ["t001"]          # namnlappen finns inte bland teckningarna
    assert t.delete("/api/entries/t002").json()["ok"] and len(t.get("/api/entries").json()) == 1
    v = appmod.with_names({"phase": "profile"})
    assert "names" not in v
    assert appmod.with_names({"winners": [{"id": "t001"}]})["names"] == {"t001": "Greta"}
