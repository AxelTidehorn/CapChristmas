"""Utskriftsmallen (A4) och dess geometri. Allt i mm; registration.py delar konstanterna."""
import cv2

SCALE = 5  # px per mm i den rättade bilden
A4 = (210, 297)
MARKER = 18
MARKERS = {0: (8, 8), 1: (184, 8), 2: (184, 271), 3: (8, 271)}  # id -> övre vänstra hörn
FRAME = (14, 32, 182, 196)       # x, y, w, h  (yttre ram)
DRAW = (21, 39, 168, 182)        # ritytan, innanför ramens kant
NAME = (40, 238, 154, 22)        # namnruta under ramen
DICT = cv2.aruco.DICT_4X4_50


def _marker_rects(i, x0, y0):
    bits = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(DICT), i, 6, borderBits=1)
    c = MARKER / 6
    return "".join(f'<rect x="{x0 + cx * c:.3f}" y="{y0 + cy * c:.3f}" width="{c:.3f}" height="{c:.3f}"/>'
                   for cy in range(6) for cx in range(6) if bits[cy, cx] == 0)


def sheet_svg() -> str:
    fx, fy, fw, fh = FRAME
    nx, ny, nw, nh = NAME
    holly = "".join(f'<g transform="translate({x} {y})"><path d="M0 0 Q4 -5 8 0 Q4 5 0 0Z M0 0 Q-4 -5 -8 0 Q-4 5 0 0Z" fill="#1f7a3a"/>'
                    '<circle cx="-2" cy="2" r="1.8" fill="#c8102e"/><circle cx="2" cy="2.4" r="1.8" fill="#c8102e"/></g>'
                    for x, y in [(fx + 6, fy + 6), (fx + fw - 6, fy + 6), (fx + 6, fy + fh - 6), (fx + fw - 6, fy + fh - 6)])
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297" font-family="Georgia,serif">
<rect width="210" height="297" fill="#fff"/>
<g fill="#000">{"".join(_marker_rects(i, *xy) for i, xy in MARKERS.items())}</g>
<text x="105" y="19" text-anchor="middle" font-size="9" font-weight="bold" fill="#c8102e" letter-spacing="1.5">MEDELTOMTEN</text>
<text x="105" y="26" text-anchor="middle" font-size="3.6" fill="#1f7a3a">Rita din tomte inuti ramen – ingen skriver utanför!</text>
<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="3" fill="none" stroke="#c8102e" stroke-width="4"/>
<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="3" fill="none" stroke="#fff" stroke-width="4" stroke-dasharray="3 3"/>
{holly}
<text x="{nx - 3}" y="{ny + nh / 2 + 1.5}" text-anchor="end" font-size="5" fill="#1f7a3a">Namn:</text>
<rect x="{nx}" y="{ny}" width="{nw}" height="{nh}" rx="2" fill="none" stroke="#1f7a3a" stroke-width="0.8"/>
<text x="105" y="285" text-anchor="middle" font-size="3" fill="#888">Papperet får vara lite snett i fotot – håll alla fyra svarta hörn synliga.</text>
</svg>'''
