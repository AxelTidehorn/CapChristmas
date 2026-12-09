"""Foto av ifylld mall -> rättad teckning + namnlapp. Perspektiv och rotation hanteras via ArUco-markörerna."""
import cv2
import numpy as np

from .template import CARD, DICT, DRAW, MARKER, MARKERS, NAME, SCALE

MAX_ERR_MM = 2.0   # shortcut: ej kalibrerad mot riktiga foton, justera efter första skarpa körningen
_det = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(DICT), cv2.aruco.DetectorParameters())
W, H = int(CARD[0] * SCALE), int(CARD[1] * SCALE)


class RegistrationError(ValueError):
    pass


def _corners_of(i):
    x, y = MARKERS[i]
    return [(x, y), (x + MARKER, y), (x + MARKER, y + MARKER), (x, y + MARKER)]


def _crop(sheet, box):
    x, y, w, h = (int(v * SCALE) for v in box)
    return sheet[y:y + h, x:x + w]


def register(bgr, corners=None) -> dict:
    """corners: fyra klickade markörcentrum (px i bgr) i ordning övre vä, övre hö, nedre hö, nedre vä.
    Returnerar draw, name (BGR), warnings, needs_review."""
    src, dst, warnings = [], [], []
    if corners is not None:
        for i, p in enumerate(corners):
            x, y = MARKERS[i]
            src.append(p); dst.append((x + MARKER / 2, y + MARKER / 2))
    else:
        found, ids, _ = _det.detectMarkers(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
        seen = {}
        for c, i in zip(found or [], (ids.flatten() if ids is not None else [])):
            if int(i) in MARKERS and int(i) not in seen:
                seen[int(i)] = c.reshape(4, 2)
        if len(seen) < 3:
            raise RegistrationError(f"hittade {len(seen)} av 4 markörer (minst 3 krävs)")
        for i, c in seen.items():
            src += c.tolist(); dst += _corners_of(i)
        if len(seen) < 4:
            warnings.append(f"endast {len(seen)} av 4 markörer synliga")
    Hm, _ = cv2.findHomography(np.float32(src), np.float32(dst) * SCALE, 0)
    if Hm is None:
        raise RegistrationError("kunde inte beräkna perspektivet")
    proj = cv2.perspectiveTransform(np.float32(src).reshape(-1, 1, 2), Hm).reshape(-1, 2)
    err = float(np.abs(proj - np.float32(dst) * SCALE).max() / SCALE)
    if err > MAX_ERR_MM:
        warnings.append(f"markörerna passar dåligt ({err:.1f} mm avvikelse)")
    # ligger rityta och namnruta fullt inne i fotot?
    h, w = bgr.shape[:2]
    inv = np.linalg.inv(Hm)
    pts = []
    for x, y, bw, bh in (DRAW, NAME):
        pts += [(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)]
    back = cv2.perspectiveTransform(np.float32(pts).reshape(-1, 1, 2) * SCALE, inv).reshape(-1, 2)
    if (back < 0).any() or (back[:, 0] >= w).any() or (back[:, 1] >= h).any():
        warnings.append("delar av ramen ligger utanför fotot")
    sheet = cv2.warpPerspective(bgr, Hm, (W, H), flags=cv2.INTER_AREA if min(h, w) > W else cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_REPLICATE)
    return {"draw": _crop(sheet, DRAW), "name": _crop(sheet, NAME), "warnings": warnings, "needs_review": bool(warnings)}
