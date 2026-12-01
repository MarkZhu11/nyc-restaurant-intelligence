"""Pixel-art cover for the portal home: an NYC restaurant block at dusk.

Usage: python scripts/make_cover.py sites/market-trend-dashboard/portal/cover.svg
"""

import random
import sys

W, H = 192, 80
rng = random.Random(11)
px = [[None] * W for _ in range(H)]


def put(x, y, c):
    if 0 <= x < W and 0 <= y < H and c:
        px[y][x] = c


def rect(x0, y0, w, h, c):
    for y in range(y0, y0 + h):
        for x in range(x0, x0 + w):
            put(x, y, c)


# Sky: dusk bands with a checker dither on each seam (Hudson Dusk palette).
bands = ["#141b2d", "#1d2547", "#2b3166", "#4a3f86", "#7b4f93", "#b8608a", "#e07a2e", "#f1a65a"]
band_h = 7
for y in range(H):
    i = min(y // band_h, len(bands) - 1)
    for x in range(W):
        c = bands[i]
        if y % band_h == band_h - 1 and i + 1 < len(bands) and (x + y) % 2 == 0:
            c = bands[i + 1]
        put(x, y, c)
for _ in range(40):
    x, y = rng.randrange(W), rng.randrange(0, 18)
    put(x, y, "#e8ebfb" if rng.random() < 0.7 else "#a9b4ff")

# Setting sun behind the skyline.
cx, cy, r = 150, 46, 9
for y in range(cy - r, cy + r + 1):
    for x in range(cx - r, cx + r + 1):
        if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
            put(x, y, "#f7c46c" if y < cy - 3 else "#f4a24a")

# Back skyline with lit windows.
far = "#262d58"
x = 0
while x < W:
    w = rng.randrange(6, 14)
    h = rng.randrange(14, 30)
    rect(x, 56 - h, w, h, far)
    for wy in range(56 - h + 2, 54, 3):
        for wx in range(x + 1, x + w - 1, 2):
            if rng.random() < 0.18:
                put(wx, wy, "#f2c14e")
    x += w + rng.randrange(0, 2)

# A stepped art-deco tower with a spire.
tx = 24
rect(tx, 18, 14, 40, "#1c2349")
rect(tx + 2, 13, 10, 6, "#1c2349")
rect(tx + 4, 8, 6, 6, "#1c2349")
rect(tx + 6, 1, 2, 8, "#1c2349")
put(tx + 6, 0, "#ff6b6b")
for wy in range(20, 56, 3):
    for wx in range(tx + 2, tx + 13, 3):
        if rng.random() < 0.35:
            put(wx, wy, "#f2c14e")

# Bridge cables on the far right (a nod to the East River).
for i in range(0, 30):
    put(162 + i, 40 + abs(15 - i) // 3, "#3a4280")


# Mid buildings.
def building(x0, top, w, body, window_light=0.5, window="#f6d08a", dark="#0f1424"):
    rect(x0, top, w, 66 - top, body)
    rect(x0, top, w, 1, dark)
    for wy in range(top + 3, 44, 5):
        for wx in range(x0 + 2, x0 + w - 3, 5):
            lit = rng.random() < window_light
            rect(wx, wy, 3, 3, window if lit else "#2a3150")
            put(wx, wy + 3, dark)


building(0, 30, 22, "#5a4a6e", 0.4)
building(122, 24, 26, "#4b556e", 0.45)
building(148, 34, 44, "#6c4a3c", 0.5)

# Water tower on the left roof.
rect(6, 22, 8, 6, "#7a5a3a")
rect(5, 21, 10, 1, "#3d2b1c")
rect(7, 28, 1, 2, "#3d2b1c")
rect(12, 28, 1, 2, "#3d2b1c")
for y in range(17, 21):
    rect(10 - (y - 17), y, 1 + 2 * (y - 17), 1, "#3d2b1c")

# The restaurant: four-storey brick walk-up.
bx, btop, bw = 58, 18, 64
brick, mortar = "#a8432f", "#7d2f22"
rect(bx, btop, bw, 66 - btop, brick)
for y in range(btop, 44):
    for x in range(bx, bx + bw):
        if y % 3 == 0 or (x + (4 if (y // 3) % 2 else 0)) % 8 == 0:
            put(x, y, mortar)
rect(bx - 1, btop - 2, bw + 2, 2, "#5b2418")  # cornice
rect(bx - 1, btop, bw + 2, 1, "#c96a4e")
for wy in (22, 30):
    for wx in range(bx + 4, bx + bw - 6, 10):
        rect(wx - 1, wy - 1, 8, 7, "#e9dcc7")
        lit = rng.random() < 0.7
        rect(wx, wy, 6, 5, "#f6d08a" if lit else "#2f3655")
        rect(wx + 3, wy, 1, 5, "#e9dcc7")
        rect(wx - 1, wy + 6, 8, 1, "#d8c7aa")
# Fire escape on the right side.
fe = "#141b2d"
for wy in (28, 36):
    rect(bx + bw - 15, wy, 14, 1, fe)
    for x in range(bx + bw - 15, bx + bw - 1, 2):
        put(x, wy - 1, fe)
for i in range(8):
    put(bx + bw - 13 + i, 29 + i, fe)

# Sign board with a tiny pixel font.
FONT = {
    "E": ["111", "100", "110", "100", "111"],
    "A": ["010", "101", "111", "101", "101"],
    "T": ["111", "010", "010", "010", "010"],
    "S": ["011", "100", "010", "001", "110"],
    "N": ["1001", "1101", "1011", "1001", "1001"],
    "Y": ["101", "101", "010", "010", "010"],
    "C": ["011", "100", "100", "100", "011"],
    "O": ["010", "101", "101", "101", "010"],
    "P": ["110", "101", "110", "100", "100"],
    " ": ["000", "000", "000", "000", "000"],
}


def text(s, x0, y0, c):
    for ch in s:
        for dy, row in enumerate(FONT[ch]):
            for dx, bit in enumerate(row):
                if bit == "1":
                    put(x0 + dx, y0 + dy, c)
        x0 += len(FONT[ch][0]) + 1


rect(bx + 14, 38, 36, 8, "#141b2d")
rect(bx + 13, 37, 38, 1, "#f2c14e")
rect(bx + 13, 46, 38, 1, "#f2c14e")
text("NYC EATS", bx + 16, 39, "#ff8fb1")

# Striped awning.
for x in range(bx + 2, bx + bw - 2):
    c = "#c8102e" if (x // 4) % 2 == 0 else "#f4f6fa"
    rect(x, 48, 1, 4, c)
    if x % 4 == 1:
        put(x, 52, c)
rect(bx + 2, 47, bw - 4, 1, "#7d0a1e")

# Shop window with diners and a door.
rect(bx + 4, 53, 40, 12, "#f6d08a")
rect(bx + 4, 53, 40, 1, "#3b2a22")
for tx_ in (bx + 9, bx + 23, bx + 36):
    rect(tx_ - 2, 61, 7, 1, "#6b3f2a")  # table
    rect(tx_, 62, 1, 3, "#6b3f2a")
    rect(tx_ + 2, 62, 1, 3, "#6b3f2a")
    for side in (-4, 5):  # two diners
        hx = tx_ + side
        rect(hx, 56, 2, 2, "#3b2a22")
        rect(hx - 1, 58, 4, 3, "#4253c9" if side < 0 else "#e07a2e")
    put(tx_ + 1, 60, "#ffffff")  # plate
for x in range(bx + 4, bx + 44, 8):  # string lights
    put(x + 2, 54, "#fff3c4")
rect(bx + 48, 52, 10, 14, "#3b2a22")
rect(bx + 49, 53, 8, 12, "#2a3a6a")
rect(bx + 50, 54, 6, 5, "#f6d08a")
put(bx + 55, 60, "#f2c14e")

# Neighbouring bodega with a green awning.
rect(0, 50, 22, 2, "#1f7a4d")
for x in range(0, 22, 3):
    put(x, 52, "#1f7a4d")
rect(2, 54, 18, 11, "#f2e2b4")
for x in range(3, 19, 3):
    rect(x, 57, 2, 2, ["#e74c3c", "#f39c12", "#27ae60"][x % 3])
rect(24, 30, 34, 36, "#3b4258")
for wy in range(33, 60, 6):
    for wx in range(27, 55, 7):
        rect(wx, wy, 4, 4, "#f6d08a" if rng.random() < 0.5 else "#262d45")

# Sidewalk, curb and street.
rect(0, 66, W, 4, "#8b93a3")
for x in range(0, W, 12):
    rect(x, 66, 1, 4, "#727a8b")
rect(0, 70, W, 1, "#5b6372")
rect(0, 71, W, 9, "#262a35")
for x in range(4, W, 14):
    rect(x, 75, 7, 1, "#f2c14e")

# Street lamp with a glow.
lx = 52
rect(lx, 46, 1, 20, "#141b2d")
rect(lx - 2, 45, 5, 1, "#141b2d")
rect(lx - 1, 46, 3, 2, "#fff3c4")
for gy in range(48, 66):
    for gx in range(lx - 6, lx + 7):
        if (gx + gy) % 3 == 0 and abs(gx - lx) < (gy - 46) // 2:
            if px[gy][gx] in ("#8b93a3",):
                put(gx, gy, "#b9b28f")

# Hydrant.
rect(115, 62, 3, 4, "#c8102e")
rect(114, 63, 5, 1, "#c8102e")
put(116, 61, "#c8102e")

# Hot-dog cart with an umbrella and steam.
cx0 = 160
rect(cx0, 58, 18, 7, "#c9d0dd")
rect(cx0, 58, 18, 1, "#ffffff")
rect(cx0 + 2, 60, 6, 3, "#f2c14e")
rect(cx0 + 10, 60, 6, 3, "#c8102e")
rect(cx0 + 2, 65, 3, 3, "#141b2d")
rect(cx0 + 13, 65, 3, 3, "#141b2d")
rect(cx0 + 8, 48, 1, 10, "#5b6679")
for x in range(cx0 - 2, cx0 + 21):
    top = 47 + abs(x - (cx0 + 8)) // 4
    rect(x, top, 1, 2, "#4253c9" if (x // 3) % 2 else "#f2c14e")
for sx, sy in ((cx0 + 4, 55), (cx0 + 5, 53), (cx0 + 4, 51), (cx0 + 12, 55), (cx0 + 13, 53)):
    put(sx, sy, "#f4f6fa")

# Yellow cab.
tx0, ty = 126, 70
rect(tx0, ty - 4, 30, 5, "#f5c518")
rect(tx0 + 6, ty - 8, 16, 4, "#f5c518")
rect(tx0 + 8, ty - 7, 5, 3, "#a9d6f5")
rect(tx0 + 15, ty - 7, 5, 3, "#a9d6f5")
rect(tx0 + 11, ty - 10, 6, 2, "#ffffff")
put(tx0 + 13, ty - 9, "#141b2d")
for x in range(tx0, tx0 + 30, 2):
    put(x, ty - 2, "#141b2d")
rect(tx0 + 29, ty - 3, 1, 1, "#fff3c4")
rect(tx0, ty - 3, 1, 1, "#ff6b6b")
for wx in (tx0 + 4, tx0 + 22):
    rect(wx, ty + 1, 4, 3, "#141b2d")
    put(wx + 1, ty + 2, "#8b93a3")

# Write the SVG: merge horizontal runs of one colour into one rect.
out = [
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
    f'shape-rendering="crispEdges" preserveAspectRatio="xMidYMid slice" role="img" '
    f'aria-labelledby="cover-title"><title id="cover-title">Pixel-art New York street at dusk: '
    f"a brick restaurant with a striped awning, a yellow cab and a hot-dog cart</title>"
]
for y in range(H):
    x = 0
    while x < W:
        c = px[y][x]
        run = 1
        while x + run < W and px[y][x + run] == c:
            run += 1
        if c:
            out.append(f'<rect x="{x}" y="{y}" width="{run}" height="1" fill="{c}"/>')
        x += run
out.append("</svg>")
open(sys.argv[1], "w").write("".join(out))
print(len(out), "rects")
