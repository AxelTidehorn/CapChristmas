"""Foto av ifylld mall -> rättad teckning + namnlapp. Perspektiv och rotation hanteras via de fyra registreringscirklarna."""
import itertools

import cv2
import numpy as np

from .template import CARD, CENTERS, DRAW, R, SCALE

MAX_DEV_MM = 0.8   # shortcut: tolerans för cirkelradie efter rättning, ej kalibrerad mot riktiga foton
W, H = int(CARD[0] * SCALE), int(CARD[1] * SCALE)
DST = np.float32(CENTERS) * SCALE


class RegistrationError(ValueError):
    pass


def _crop(sheet, box):
    x, y, w, h = (int(v * SCALE) for v in box)
    return sheet[y:y + h, x:x + w]


def _depth(h, i):
    c, d = h[i][2], 0
    while c != -1:
        d = max(d, 1 + _depth(h, c))
        c = h[c][0]
    return d


def _circles(gray):
    """Mörka, runda fläckar med ringar i sig. Djup >=4 = ankaret (övre vänstra), 2-3 = vanlig cirkel."""
    k = max(31, (min(gray.shape) // 12) | 1)
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, k, 12)
    cs, h = cv2.findContours(bw, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE)
    out = []
    for i, c in enumerate(cs):
        if len(c) < 20:
            continue
        a, p = cv2.contourArea(c), cv2.arcLength(c, True)
        d = _depth(h[0], i)
        if a < 80 or 4 * np.pi * a / p ** 2 < .7 or d < 2:
            continue
        out.append({"c": c.reshape(-1, 2).astype(np.float32), "ctr": cv2.fitEllipse(c)[0], "anchor": d >= 4, "a": a})
    return sorted(out, key=lambda o: -o["a"])[:16]


def _order(pts, anchor):
    """Ankaret först, sedan medurs; None om fyrhörningen inte är konvex."""
    ctr = np.mean([p["ctr"] for p in pts], axis=0)
    ang = lambda p: np.arctan2(p["ctr"][1] - ctr[1], p["ctr"][0] - ctr[0])
    o = sorted(pts, key=lambda p: (ang(p) - ang(anchor)) % (2 * np.pi))
    v = [np.subtract(o[(i + 1) % 4]["ctr"], o[i]["ctr"]) for i in range(4)]
    cr = [v[i][0] * v[(i + 1) % 4][1] - v[i][1] * v[(i + 1) % 4][0] for i in range(4)]
    return o if all(c > 0 for c in cr) or all(c < 0 for c in cr) else None


def _find_markers(bgr):
    """Letar fyra cirklar vars storlek efter rättning stämmer med mallen. Returnerar (homografi, max radieavvikelse mm)."""
    cands = _circles(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
    best = None
    for a in (c for c in cands if c["anchor"]):
        for tri in itertools.combinations([c for c in cands if not c["anchor"]], 3):
            o = _order([a, *tri], a)
            if o is None:
                continue
            Hm = cv2.getPerspectiveTransform(np.float32([p["ctr"] for p in o]), DST)
            dev = 0.
            for p in o:
                q = cv2.perspectiveTransform(p["c"].reshape(-1, 1, 2), Hm).reshape(-1, 2)
                dev = max(dev, abs(np.linalg.norm(q - q.mean(0), axis=1).mean() / SCALE - R))
            if best is None or dev < best[1]:
                best = (Hm, dev)
    return best


def register(bgr, corners=None) -> dict:
    """corners: fyra klickade cirkelcentrum (px i bgr), samma ordning som mallen (övre vä = ankaret, medurs).
    Returnerar draw (bara ritytan, det enda som analyseras), card (hela kortet inkl. handskrivet namn, bara för avslöjandet), warnings, needs_review."""
    warnings = []
    if corners is not None:
        Hm = cv2.getPerspectiveTransform(np.float32(corners), DST)
    else:
        best = _find_markers(bgr)
        if best is None or best[1] > 2.5:  # shortcut: hård gräns, ej kalibrerad
            raise RegistrationError("hittade inte de fyra registreringscirklarna")
        Hm, dev = best
        if dev > MAX_DEV_MM:
            warnings.append(f"cirklarna ser inte ut som förväntat ({dev:.1f} mm avvikelse)")
    # ligger hela kortet inne i fotot?
    h, w = bgr.shape[:2]
    pts = []
    for x, y, bw, bh in (DRAW, (0, 0, *CARD)):
        pts += [(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)]
    back = cv2.perspectiveTransform(np.float32(pts).reshape(-1, 1, 2) * SCALE, np.linalg.inv(Hm)).reshape(-1, 2)
    if (back < 0).any() or (back[:, 0] >= w).any() or (back[:, 1] >= h).any():
        warnings.append("delar av kortet ligger utanför fotot")
    sheet = cv2.warpPerspective(bgr, Hm, (W, H), flags=cv2.INTER_AREA if min(h, w) > W else cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_REPLICATE)
    return {"draw": _crop(sheet, DRAW), "card": sheet, "warnings": warnings, "needs_review": bool(warnings)}
