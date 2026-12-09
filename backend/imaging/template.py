"""Utskriftsmallen (kort = halv A4) och dess geometri. Allt i mm; registration.py delar konstanterna."""
import cv2

SCALE = 7  # px per mm i den rättade bilden
CARD = (148.5, 210)  # ett kort = halv A4 stående; två kort per A4 liggande
MARKER = 15
MARKERS = {0: (6, 6), 1: (127.5, 6), 2: (127.5, 189), 3: (6, 189)}  # id -> övre vänstra hörn
FRAME = (10, 26, 128.5, 140)     # yttre ram
DRAW = (18, 34, 112.5, 124)      # ritytan, innanför ramens inre linje
NAME = (28, 174, 92, 18)         # namnruta under ramen
DICT = cv2.aruco.DICT_4X4_50


def _marker_rects(i, x0, y0):
    bits = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(DICT), i, 6, borderBits=1)
    c = MARKER / 6
    return "".join(f'<rect x="{x0 + cx * c:.3f}" y="{y0 + cy * c:.3f}" width="{c:.3f}" height="{c:.3f}"/>'
                   for cy in range(6) for cx in range(6) if bits[cy, cx] == 0)


def _flake(x, y, r):
    arm = f'<path d="M0 {-r}V{r}M{-r * .15} {-r * .72}L0 {-r * .5}L{r * .15} {-r * .72}M{-r * .15} {r * .72}L0 {r * .5}L{r * .15} {r * .72}"/>'
    return (f'<g transform="translate({x} {y})" stroke="#000" stroke-width=".45" fill="none" stroke-linecap="round">'
            f'<circle r="{r * 1.12}" fill="#fff" stroke-width=".6"/>{arm}'
            f'<g transform="rotate(60)">{arm}</g><g transform="rotate(120)">{arm}</g><circle r="{r * .16}" fill="#000"/></g>')


def _rule(cx, y, half):
    """Dubbel linje med romb i mitten."""
    return (f'<path d="M{cx - half} {y - .5}H{cx - 3}M{cx - half} {y + .5}H{cx - 3}M{cx + 3} {y - .5}H{cx + half}M{cx + 3} {y + .5}H{cx + half}" stroke="#000" stroke-width=".25"/>'
            f'<path d="M{cx} {y - 1.6}L{cx + 1.6} {y}L{cx} {y + 1.6}L{cx - 1.6} {y}Z" fill="#000"/>')


def _card_body() -> str:
    fx, fy, fw, fh = FRAME
    nx, ny, nw, nh = NAME
    cx = CARD[0] / 2
    ix, iy, iw, ih = fx + 7, fy + 7, fw - 14, fh - 14
    flakes = "".join(_flake(x, y, 2.6) for x, y in [(fx + 3.5, fy + 3.5), (fx + fw - 3.5, fy + 3.5), (fx + 3.5, fy + fh - 3.5), (fx + fw - 3.5, fy + fh - 3.5)])
    mid = "".join(_flake(x, y, 1.6) for x, y in [(cx, fy + 3.5), (cx, fy + fh - 3.5), (fx + 3.5, fy + fh / 2), (fx + fw - 3.5, fy + fh / 2)])
    return f'''<g fill="#000">{"".join(_marker_rects(i, *xy) for i, xy in MARKERS.items())}</g>
<text x="{cx}" y="16" text-anchor="middle" font-size="8" font-weight="bold" letter-spacing="1.6" fill="#000">MEDELTOMTEN</text>
{_rule(cx, 19.5, 46)}
<text x="{cx}" y="24" text-anchor="middle" font-size="2.9" font-style="italic" fill="#000">rita din tomte inuti ramen</text>
<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="1.5" fill="none" stroke="#000" stroke-width="1.1"/>
<rect x="{fx + 1.8}" y="{fy + 1.8}" width="{fw - 3.6}" height="{fh - 3.6}" fill="none" stroke="#000" stroke-width=".25"/>
<rect x="{fx + 3.5}" y="{fy + 3.5}" width="{fw - 7}" height="{fh - 7}" fill="none" stroke="#000" stroke-width="2.2" stroke-dasharray="0.01 2.4" stroke-linecap="round"/>
<rect x="{ix - .6}" y="{iy - .6}" width="{iw + 1.2}" height="{ih + 1.2}" fill="none" stroke="#000" stroke-width=".25"/>
<rect x="{ix}" y="{iy}" width="{iw}" height="{ih}" fill="none" stroke="#000" stroke-width=".5"/>
{flakes}{mid}
<text x="{nx}" y="{ny - 1.6}" font-size="3.2" font-style="italic" fill="#000">Namn:</text>
<rect x="{nx}" y="{ny}" width="{nw}" height="{nh}" fill="none" stroke="#000" stroke-width=".7"/>
<rect x="{nx - 1}" y="{ny - 1}" width="{nw + 2}" height="{nh + 2}" fill="none" stroke="#000" stroke-width=".2"/>
<text x="{cx}" y="203" text-anchor="middle" font-size="2" fill="#000">håll alla fyra svarta hörn synliga när du fotar</text>'''


def sheet_svg() -> str:
    """Ett kort (halv A4)."""
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{CARD[0]}mm" height="{CARD[1]}mm" viewBox="0 0 {CARD[0]} {CARD[1]}" font-family="Georgia,\'Times New Roman\',serif"><rect width="{CARD[0]}" height="{CARD[1]}" fill="#fff"/>{_card_body()}</svg>'


def print_svg() -> str:
    """A4 liggande med två kort; klipp längs den streckade mittlinjen."""
    w = CARD[0]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" viewBox="0 0 297 210" font-family="Georgia,\'Times New Roman\',serif">'
            f'<rect width="297" height="210" fill="#fff"/><g>{_card_body()}</g><g transform="translate({w} 0)">{_card_body()}</g>'
            f'<path d="M{w} 0V210" stroke="#000" stroke-width=".2" stroke-dasharray="2 2"/></svg>')
