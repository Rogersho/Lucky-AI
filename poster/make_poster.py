"""Draws the holiday poster as HTML. Run it, then render poster.html at 1080x1350."""
import random

RED, DEEP, CREAM, INK, GOLD, GREEN = "#A81E24", "#8C141C", "#FFF3DC", "#1D1212", "#F2A62B", "#1F6B4A"
random.seed(27)
CX, TOP, BOTTOM, HALF = 540, 205, 905, 330
out = []


def poly(points, fill):
    out.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in points)}" fill="{fill}"/>')


def zigzag(y, h, color, thick, tooth=55):
    top, x, up = [], CX - 440, True
    while x <= CX + 440:
        top.append((x, y if up else y + h - thick))
        x, up = x + tooth, not up
    poly(top + [(a, b + thick) for a, b in reversed(top)], color)


def diamonds(y, h, color, inner, step=110):
    for i in range(-5, 6):
        x = CX + i * step
        for s, c in ((1, color), (.48, inner)):
            poly([(x, y + h / 2 * (1 - s)), (x + step / 2 * s, y + h / 2), (x, y + h / 2 * (1 + s)),
                  (x - step / 2 * s, y + h / 2)], c)


def band(y, h, color):
    out.append(f'<rect x="100" y="{y}" width="880" height="{h}" fill="{color}"/>')


# Quiet snow of small diamonds, kept clear of the tree and the words
for _ in range(60):
    x, y = random.randint(50, 1030), random.randint(60, 880)
    edge = HALF * max(0, (y - TOP)) / (BOTTOM - TOP)
    if abs(x - CX) > edge + 70:
        r = random.choice((4, 6, 9))
        poly([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], random.choice((CREAM, CREAM, GOLD)))

poly([(CX - 38, BOTTOM - 5), (CX + 38, BOTTOM - 5), (CX + 38, BOTTOM + 55), (CX - 38, BOTTOM + 55)], INK)
out.append(f'<clipPath id="t"><polygon points="{CX},{TOP} {CX + HALF},{BOTTOM} {CX - HALF},{BOTTOM}"/></clipPath>'
           '<g clip-path="url(#t)">')
band(TOP, 700, GREEN)
zigzag(TOP + 70, 78, CREAM, 26)
band(TOP + 165, 14, INK)
band(TOP + 179, 100, CREAM)
diamonds(TOP + 184, 90, RED, GOLD)
band(TOP + 279, 14, INK)
zigzag(TOP + 312, 84, GOLD, 26)
zigzag(TOP + 356, 84, CREAM, 26)
band(TOP + 458, 14, INK)
band(TOP + 472, 104, GOLD)
diamonds(TOP + 477, 94, INK, CREAM)
band(TOP + 576, 14, INK)
zigzag(TOP + 606, 84, CREAM, 26)
out.append("</g>")

# Eight-point star
star = []
for i in range(16):
    from math import cos, pi, sin
    r = (72 if i % 4 == 0 else 46) if i % 2 == 0 else 20
    star.append((CX + r * sin(i * pi / 8), TOP - 38 - r * cos(i * pi / 8)))
poly(star, GOLD)

html = f"""<!doctype html><meta charset="utf-8"><style>
html,body{{margin:0;width:1080px;height:1350px;overflow:hidden;background:{RED}}}
svg{{position:absolute;inset:0}}
text{{font-family:Bahnschrift,'Arial Narrow',sans-serif;text-anchor:middle}}
</style><svg width="1080" height="1350" viewBox="0 0 1080 1350">
<rect width="1080" height="1350" fill="{RED}"/><polygon points="0,1350 0,985 540,925 1080,985 1080,1350" fill="{DEEP}"/>
{"".join(out)}
<text x="540" y="1112" font-size="138" font-weight="700" fill="{CREAM}" textLength="930" lengthAdjust="spacingAndGlyphs">Merry Christmas</text>
<text x="540" y="1206" font-size="70" font-weight="400" fill="{GOLD}">and a happy new year 2027</text>
<text x="540" y="1280" font-size="33" font-weight="300" fill="{CREAM}">Wishing you peace, joy and good company</text>
</svg>"""
open("poster.html", "w", encoding="utf-8").write(html)
