"""Utskriftsmallen (kort = halv A4) och dess geometri. Allt i mm; registration.py delar konstanterna."""
import cv2

SCALE = 7  # px per mm i den rättade bilden
CARD = (148.5, 210)  # ett kort = halv A4 stående; två kort per A4 liggande
MARKER = 10
MARKERS = {0: (7.5, 7.5), 1: (131, 7.5), 2: (131, 192.5), 3: (7.5, 192.5)}  # id -> övre vänstra hörn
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


def _holly(x, y, d):
    """Kristtorn: två blad kring riktningen d (grader, inåt) och tre bär."""
    leaf = '<path d="M0 0C1.2 -1.9 3 -1.9 3.8 0C3 1.9 1.2 1.9 0 0ZM.4 0H3.3" fill="none"/>'
    return (f'<g transform="translate({x} {y})" stroke="#000" stroke-width=".35" stroke-linejoin="round">'
            f'<g transform="scale(1.25)"><g transform="rotate({d - 38})">{leaf}</g><g transform="rotate({d + 38})">{leaf}</g>'
            '<circle cx="-.5" cy="-.3" r=".7" fill="#000"/><circle cx=".5" cy="-.4" r=".7" fill="#000"/><circle cx="0" cy=".5" r=".7" fill="#000"/></g></g>')


def _rule(cx, y, half):
    """Dubbel linje med romb i mitten."""
    return (f'<path d="M{cx - half} {y - .5}H{cx - 3}M{cx - half} {y + .5}H{cx - 3}M{cx + 3} {y - .5}H{cx + half}M{cx + 3} {y + .5}H{cx + half}" stroke="#000" stroke-width=".25"/>'
            f'<path d="M{cx} {y - 1.6}L{cx + 1.6} {y}L{cx} {y + 1.6}L{cx - 1.6} {y}Z" fill="#000"/>')


def _card_body() -> str:
    fx, fy, fw, fh = FRAME
    nx, ny, nw, nh = NAME
    cx = CARD[0] / 2
    ix, iy, iw, ih = fx + 7, fy + 7, fw - 14, fh - 14
    flakes = "".join(_holly(x, y, d) for x, y, d in [(fx + 3.5, fy + 3.5, 45), (fx + fw - 3.5, fy + 3.5, 135), (fx + fw - 3.5, fy + fh - 3.5, 225), (fx + 3.5, fy + fh - 3.5, 315)])
    mid = "".join(_flake(x, y, 1.5) for x, y in [(cx, fy + 3.5), (cx, fy + fh - 3.5), (fx + 3.5, fy + fh / 2), (fx + fw - 3.5, fy + fh / 2)])
    o, e = 3.5, 10.5   # bandets inställning från ramen, och var de raka bitarna börjar (efter hörnprydnaden)
    lines = [((fx + e, fy + o), (fx + fw - e, fy + o)), ((fx + e, fy + fh - o), (fx + fw - e, fy + fh - o)),
             ((fx + o, fy + e), (fx + o, fy + fh - e)), ((fx + fw - o, fy + e), (fx + fw - o, fy + fh - e))]
    spots = [(cx, fy + o), (cx, fy + fh - o), (fx + o, fy + fh / 2), (fx + fw - o, fy + fh / 2)]
    dots = []
    for (x0, y0), (x1, y1) in lines:
        n = round(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** .5 / 4)
        for k in range(n + 1):
            x, y = x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n
            if all((x - a) ** 2 + (y - b) ** 2 > 3.6 ** 2 for a, b in spots):  # inte under snöflingorna
                dots.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r=".6"/>')
    dots = f'<g fill="#000">{"".join(dots)}</g>'
    return f'''<g fill="#000">{"".join(_marker_rects(i, *xy) for i, xy in MARKERS.items())}</g>
<g fill="none" stroke="#000">{"".join(f'<rect x="{x - 2.5}" y="{y - 2.5}" width="{MARKER + 5}" height="{MARKER + 5}" rx="4" stroke-width=".35"/><rect x="{x - 3.5}" y="{y - 3.5}" width="{MARKER + 7}" height="{MARKER + 7}" rx="5" stroke-width=".15"/>' for x, y in MARKERS.values())}</g>
{_rule(cx, 10.5, 46)}
<text x="{cx}" y="17.5" text-anchor="middle" font-size="4.6" font-style="italic" letter-spacing=".4" fill="#000">rita din tomte inuti ramen</text>
{_rule(cx, 21.5, 46)}
<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="9" fill="none" stroke="#000" stroke-width=".6"/>
<rect x="{fx + 1.6}" y="{fy + 1.6}" width="{fw - 3.2}" height="{fh - 3.2}" rx="7.5" fill="none" stroke="#000" stroke-width=".2"/>
{dots}
<rect x="{ix}" y="{iy}" width="{iw}" height="{ih}" rx="3" fill="none" stroke="#000" stroke-width=".35"/>
{flakes}{mid}
<text x="{nx}" y="{ny - 1.6}" font-size="3.2" font-style="italic" fill="#000">Namn:</text>
<rect x="{nx}" y="{ny}" width="{nw}" height="{nh}" rx="3" fill="none" stroke="#000" stroke-width=".4"/>
<rect x="{nx - 1}" y="{ny - 1}" width="{nw + 2}" height="{nh + 2}" rx="4" fill="none" stroke="#000" stroke-width=".15"/>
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
