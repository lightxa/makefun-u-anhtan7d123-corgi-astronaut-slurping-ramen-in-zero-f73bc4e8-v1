#!/usr/bin/env python3
"""Original vector-style illustration: corgi astronaut slurping ramen in zero gravity.
Python standard library only. Deterministic, no network, no input files.
Renders at 2x and box-downsamples for antialiasing, then writes a hand-encoded PNG.
"""
import math, os, struct, zlib

SS = 2
W = 1024 * SS
H = 1024 * SS
px = bytearray(W * H * 3)
clip = None  # (cx, cy, r) in design coordinates

def C(hexs):
    return tuple(int(hexs[i:i+2], 16) for i in (0, 2, 4))

# palette
INK   = C("1d2a4a"); NAVY = C("16264d"); TEAL = C("1597a5"); DTEAL = C("0d6e7e")
CREAM = C("fff3d6"); WHITE = C("ffffff"); SUIT = C("f4f7fb"); SHADE = C("c9d8ea")
TAN   = C("e8963f"); TAN2 = C("c96f24"); PINK = C("ffb3c2"); RED = C("e23b3b")
DRED  = C("b81f2d"); YEL = C("ffd23f"); NOOD = C("ffcf5c"); BROWN = C("8a5527")
BLUE  = C("2f7fe0"); DBLUE = C("1b4fa8"); GREEN = C("3fbf72"); DGREEN = C("2a9d5c")
GLASS = C("bfeaff"); ORANGE = C("ff8c42")

def span(y, x0, x1, col, a=255):
    if y < 0 or y >= H:
        return
    if clip is not None:
        cx, cy, r = clip
        dy = (y / SS) - cy
        if abs(dy) >= r:
            return
        dx = math.sqrt(r * r - dy * dy)
        x0 = max(x0, int((cx - dx) * SS)); x1 = min(x1, int((cx + dx) * SS))
    x0 = max(0, x0); x1 = min(W - 1, x1)
    if x1 < x0:
        return
    base = (y * W + x0) * 3
    n = x1 - x0 + 1
    if a >= 255:
        px[base:base + n * 3] = bytes(col) * n
    else:
        ia = 255 - a
        r, g, b = col
        for i in range(base, base + n * 3, 3):
            px[i]   = (r * a + px[i] * ia) // 255
            px[i+1] = (g * a + px[i+1] * ia) // 255
            px[i+2] = (b * a + px[i+2] * ia) // 255

def rect(x, y, w, h, col, a=255):
    for yy in range(int(y * SS), int((y + h) * SS)):
        span(yy, int(x * SS), int((x + w) * SS) - 1, col, a)

def ellipse(cx, cy, rx, ry, col, a=255):
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        t = ((yy / SS) - cy) / ry
        if abs(t) >= 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        span(yy, int((cx - dx) * SS), int((cx + dx) * SS), col, a)

def rellipse(cx, cy, rx, ry, ang, col, a=255):
    """Rotated ellipse (ang in radians)."""
    ca, sa = math.cos(ang), math.sin(ang)
    R = max(rx, ry)
    for yy in range(int((cy - R) * SS), int((cy + R) * SS) + 1):
        dy = (yy / SS) - cy
        # solve for x range numerically by scanning candidate span coarsely then refining edges
        xlo = xhi = None
        steps = int(2 * R * SS)
        for i in range(steps + 1):
            dx = -R + (2 * R) * i / steps
            u = dx * ca + dy * sa
            v = -dx * sa + dy * ca
            if (u / rx) ** 2 + (v / ry) ** 2 <= 1:
                if xlo is None:
                    xlo = dx
                xhi = dx
        if xlo is not None:
            span(yy, int((cx + xlo) * SS), int((cx + xhi) * SS), col, a)

def circle(cx, cy, r, col, a=255):
    ellipse(cx, cy, r, r, col, a)

def ring(cx, cy, r, wdt, col, a=255, a0=0.0, a1=2 * math.pi):
    steps = max(24, int(r * 2))
    for i in range(steps + 1):
        t = a0 + (a1 - a0) * i / steps
        circle(cx + r * math.cos(t), cy + r * math.sin(t), wdt / 2, col, a)

def poly(pts, col, a=255):
    ys = [p[1] for p in pts]
    for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
        y = yy / SS
        xs = []
        for i in range(len(pts)):
            x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % len(pts)]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            span(yy, int(xs[i] * SS), int(xs[i + 1] * SS), col, a)

def line(x1, y1, x2, y2, wdt, col, a=255):
    d = math.hypot(x2 - x1, y2 - y1)
    steps = max(2, int(d / max(2.0, wdt * 0.35)))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, wdt / 2, col, a)

def bez(p0, p1, p2, p3, wdt, col, a=255):
    prev = p0
    for i in range(1, 41):
        t = i / 40; mt = 1 - t
        x = mt**3*p0[0] + 3*mt*mt*t*p1[0] + 3*mt*t*t*p2[0] + t**3*p3[0]
        y = mt**3*p0[1] + 3*mt*mt*t*p1[1] + 3*mt*t*t*p2[1] + t**3*p3[1]
        line(prev[0], prev[1], x, y, wdt, col, a)
        prev = (x, y)

def wave(x1, y1, x2, y2, amp, waves, wdt, col, a=255, phase=0.0):
    d = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / d, (y2 - y1) / d
    prev = None
    for i in range(61):
        t = i / 60
        off = amp * math.sin(phase + t * waves * 2 * math.pi) * math.sin(math.pi * min(1, t * 1.15))
        x = x1 + (x2 - x1) * t - uy * off
        y = y1 + (y2 - y1) * t + ux * off
        if prev:
            line(prev[0], prev[1], x, y, wdt, col, a)
        prev = (x, y)

def rrect(x, y, w, h, r, col, a=255):
    rect(x + r, y, w - 2 * r, h, col, a)
    rect(x, y + r, w, h - 2 * r, col, a)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r), (x + r, y + h - r), (x + w - r, y + h - r)):
        circle(cx, cy, r, col, a)

def outlined_ellipse(cx, cy, rx, ry, col, ow=7):
    ellipse(cx, cy, rx + ow, ry + ow, INK)
    ellipse(cx, cy, rx, ry, col)

# tiny 5x7 font for the letters we need
FONT = {
 'R': ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
 'A': [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
 'M': ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
 'E': ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
 'N': ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
 'O': [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
 'S': [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
 'P': ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
 'C': [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
 ' ': ["....."] * 7,
}
def text(s, cx, cy, scale, col):
    w = len(s) * 6 * scale - scale
    x = cx - w / 2
    for ch in s:
        glyph = FONT.get(ch, FONT[' '])
        for row, line_s in enumerate(glyph):
            for col_i, bit in enumerate(line_s):
                if bit == '#':
                    rect(x + col_i * scale, cy - 3.5 * scale + row * scale, scale, scale, col)
        x += 6 * scale

def star(cx, cy, r, col=YEL):
    poly([(cx, cy - r), (cx + r * .28, cy - r * .28), (cx + r, cy), (cx + r * .28, cy + r * .28),
          (cx, cy + r), (cx - r * .28, cy + r * .28), (cx - r, cy), (cx - r * .28, cy - r * .28)], col)

def droplet(cx, cy, r):
    circle(cx, cy, r, C("7fd4ff"), 200)
    circle(cx - r * .35, cy - r * .35, r * .32, WHITE, 230)

# ---------------------------------------------------------------- scene
def draw():
    global clip
    # cabin wall: warm teal gradient
    for yy in range(H):
        t = yy / H
        col = tuple(int(C("1b4a63")[i] + (C("0e2c47")[i] - C("1b4a63")[i]) * t) for i in range(3))
        span(yy, 0, W - 1, col)
    # wall panels + rivets
    for x in (70, 950):
        line(x, 0, x, 1024, 5, C("0a2238"), 160)
    line(0, 905, 1024, 905, 6, C("0a2238"), 160)
    for x in range(40, 1024, 120):
        circle(x, 940, 7, C("2c6b85")); circle(x - 2, 938, 2.5, C("9fd8e8"))
    for x, y in ((45, 60), (45, 480), (985, 640), (985, 850)):
        circle(x, y, 8, C("2c6b85")); circle(x - 2, y - 2, 3, C("9fd8e8"))
    # soft light pool behind corgi
    ellipse(400, 560, 420, 430, C("2a7d96"), 70)
    ellipse(400, 560, 300, 320, C("3fa3b5"), 55)

    # ---- big round window with Earth (right) ----
    wx, wy, wr = 712, 330, 292
    circle(wx, wy, wr + 34, INK)
    circle(wx, wy, wr + 26, C("d7e6f2"))
    circle(wx, wy, wr + 12, C("8fb6cc"))
    clip = (wx, wy, wr)
    circle(wx, wy, wr, C("071633"))
    # stars
    for sx, sy, sr in [(500,150,7),(560,90,5),(880,90,8),(950,210,6),(470,300,5),(960,430,5),
                       (540,470,6),(640,80,5),(820,560,6),(470,540,5),(920,540,7),(600,600,5)]:
        star(sx, sy, sr, C("ffe9a3"))
    for sx, sy in [(520,220),(900,150),(480,420),(940,330),(700,70),(580,560)]:
        circle(sx, sy, 3.5, WHITE)
    # Earth, low in the window so its curve reads at a glance
    ex, ey, er = 740, 505, 258
    circle(ex, ey, er + 14, C("6fd3ff"), 120)          # atmosphere glow
    circle(ex, ey, er, BLUE)
    ellipse(ex - 70, ey - 90, 190, 150, C("4a9bf0"), 160)  # sunlit side
    # continents (chunky blobs)
    for cx, cy, rx, ry, col in [(640,360,95,62,GREEN),(585,430,62,80,DGREEN),(700,300,70,44,GREEN),
                                 (830,395,88,66,DGREEN),(880,480,66,88,GREEN),(735,520,80,52,DGREEN),
                                 (640,585,70,40,GREEN)]:
        ellipse(cx, cy, rx, ry, col)
    for cx, cy, r in [(600,345,34),(700,425,30),(855,330,28),(790,560,32),(660,505,26)]:
        circle(cx, cy, r, GREEN)
    # clouds: soft broken streaks, kept narrow so the blue ocean reads
    for cx, cy, rx in [(620,320,58),(800,350,66),(680,470,72),(870,530,54),(740,600,62),(590,545,44)]:
        ellipse(cx, cy, rx, 13, WHITE, 205)
        ellipse(cx - rx * .45, cy - 12, rx * .5, 10, WHITE, 185)
        ellipse(cx + rx * .55, cy + 10, rx * .42, 9, WHITE, 170)
    # polar cap
    ellipse(ex + 30, ey - er + 26, 120, 34, WHITE, 235)
    ring(ex, ey, er - 4, 7, C("aee6ff"), 200, math.pi * 0.95, math.pi * 1.75)
    clip = None
    # window frame bolts + glass shine
    for i in range(12):
        t = i * math.pi / 6
        bx, by = wx + (wr + 19) * math.cos(t), wy + (wr + 19) * math.sin(t)
        circle(bx, by, 9, C("5b7d94")); circle(bx - 3, by - 3, 3.5, WHITE)
    ring(wx, wy, wr - 26, 16, WHITE, 55, math.pi * 1.05, math.pi * 1.45)
    ring(wx, wy, wr - 58, 9, WHITE, 40, math.pi * 1.08, math.pi * 1.32)

    # small wall details: mission patch plaque + blinking lights (left)
    rrect(38, 120, 118, 74, 16, C("0d3550"))
    ring(97, 157, 26, 6, YEL)
    star(97, 157, 15, YEL)
    for i, col in enumerate((RED, YEL, GREEN)):
        circle(58 + i * 34, 232, 10, col); circle(55 + i * 34, 229, 3.5, WHITE)

    # ---- escaping noodle strand, top left (comedy) ----
    wave(78, 348, 218, 262, 26, 2.2, 13, INK)
    wave(78, 348, 218, 262, 26, 2.2, 8, NOOD)
    circle(70, 356, 17, INK); circle(70, 356, 13, NOOD)   # noodle knot head
    droplet(238, 244, 13); droplet(118, 282, 10); droplet(66, 414, 9)
    # floating narutomaki + egg, drifting right of cup
    circle(905, 735, 34, INK); circle(905, 735, 29, WHITE)
    ring(905, 735, 15, 9, PINK); circle(905, 735, 6, PINK)
    rellipse(838, 842, 40, 30, -0.5, INK); rellipse(838, 842, 35, 25, -0.5, WHITE)
    circle(838, 842, 15, ORANGE); circle(833, 837, 5, YEL)
    droplet(930, 640, 11); droplet(872, 668, 8)

    # ---- corgi astronaut ----
    # backpack behind body
    rrect(150, 470, 120, 250, 34, INK)
    rrect(158, 478, 104, 234, 28, TEAL)
    rrect(178, 500, 26, 150, 13, C("bfeaff")); rrect(216, 500, 26, 150, 13, C("bfeaff"))
    circle(191, 492, 12, RED); circle(229, 492, 12, YEL)
    # legs kicking in zero-g (behind torso bottom)
    line(340, 760, 268, 862, 86, INK); line(340, 760, 268, 862, 72, SUIT)
    line(470, 772, 548, 858, 86, INK); line(470, 772, 548, 858, 72, SUIT)
    # boots
    rellipse(252, 880, 58, 34, 0.65, INK); rellipse(252, 880, 51, 28, 0.65, RED)
    rellipse(566, 876, 58, 34, -0.55, INK); rellipse(566, 876, 51, 28, -0.55, RED)
    line(228, 858, 276, 900, 12, WHITE, 200); line(540, 900, 592, 852, 12, WHITE, 200)
    # stubby tail poking out of the suit, wagging
    rellipse(238, 700, 52, 34, -0.7, INK); rellipse(238, 700, 45, 28, -0.7, TAN)
    ellipse(214, 682, 24, 17, CREAM)
    # torso: plump suit
    outlined_ellipse(405, 645, 185, 175, SUIT, 8)
    ellipse(405, 690, 128, 118, WHITE)                       # belly
    ellipse(330, 590, 90, 110, SHADE, 90)                    # soft shading
    # belt + chest control panel
    bez((245, 745), (340, 795), (470, 795), (565, 745), 30, TEAL)
    rrect(345, 585, 122, 92, 18, INK); rrect(352, 592, 108, 78, 13, DTEAL)
    circle(378, 618, 13, RED); circle(412, 618, 13, YEL); circle(446, 618, 13, GREEN)
    for i in range(3):
        rrect(368 + i * 34, 644, 24, 10, 5, C("bfeaff"))
    # mission patch on chest
    circle(505, 565, 30, INK); circle(505, 565, 25, NAVY)
    circle(505, 572, 13, BLUE); ellipse(498, 566, 8, 6, GREEN); star(520, 550, 7, YEL)
    # air hose backpack -> chest
    bez((255, 540), (300, 640), (320, 640), (352, 625), 22, INK)
    bez((255, 540), (300, 640), (320, 640), (352, 625), 14, ORANGE)

    # left arm reaching up after the escaping noodle
    line(285, 575, 205, 430, 80, INK); line(285, 575, 205, 430, 66, SUIT)
    circle(196, 412, 44, INK); circle(196, 412, 38, TAN)     # paw glove
    for dx, dy in ((-24, -26), (0, -34), (24, -26)):
        circle(196 + dx, 412 + dy, 15, INK); circle(196 + dx, 412 + dy, 11, TAN)
    ellipse(196, 420, 19, 15, PINK)                          # paw pad
    for dx, dy in ((-24, -26), (0, -34), (24, -26)):
        circle(196 + dx, 412 + dy, 5.5, PINK)

    # ---- head inside helmet ----
    hx, hy = 400, 372
    # ears (big corgi triangles, inside the bubble)
    poly([(hx-128, hy-58), (hx-146, hy-178), (hx-38, hy-128)], INK)
    poly([(hx-122, hy-66), (hx-135, hy-163), (hx-48, hy-124)], TAN)
    poly([(hx-112, hy-84), (hx-119, hy-142), (hx-66, hy-118)], PINK)
    poly([(hx+128, hy-58), (hx+146, hy-178), (hx+38, hy-128)], INK)
    poly([(hx+122, hy-66), (hx+135, hy-163), (hx+48, hy-124)], TAN)
    poly([(hx+112, hy-84), (hx+119, hy-142), (hx+66, hy-118)], PINK)
    # face
    outlined_ellipse(hx, hy, 138, 122, TAN, 8)
    ellipse(hx, hy + 52, 104, 78, CREAM)                     # muzzle / cheeks
    poly([(hx-34, hy-118), (hx+34, hy-118), (hx+16, hy-18), (hx-16, hy-18)], CREAM)  # blaze
    ellipse(hx - 108, hy + 34, 30, 20, PINK, 170)            # blush
    ellipse(hx + 108, hy + 34, 30, 20, PINK, 170)
    # raised happy brows
    bez((hx-92, hy-62), (hx-70, hy-82), (hx-44, hy-82), (hx-28, hy-64), 11, TAN2)
    bez((hx+28, hy-64), (hx+44, hy-82), (hx+70, hy-82), (hx+92, hy-62), 11, TAN2)
    # eyes glancing down-right at the noodles
    for exx in (hx - 58, hx + 58):
        ellipse(exx, hy - 28, 21, 27, INK)
        circle(exx + 8, hy - 16, 8, WHITE)
        circle(exx - 6, hy - 40, 4.5, WHITE)
    # nose
    ellipse(hx, hy + 22, 30, 21, INK)
    ellipse(hx - 10, hy + 14, 10, 6, WHITE, 220)
    # open slurping mouth, tongue out
    ellipse(hx + 14, hy + 74, 44, 34, INK)
    ellipse(hx + 14, hy + 74, 38, 28, C("7a1f2b"))
    rellipse(hx + 30, hy + 98, 26, 15, 0.5, PINK)
    line(hx + 14, hy + 44, hx + 14, hy + 56, 7, TAN2)
    # helmet glass + rim over everything head-ish
    circle(hx, hy - 6, 196, GLASS, 42)
    ring(hx, hy - 6, 196, 20, INK)
    ring(hx, hy - 6, 196, 12, C("d7e6f2"))
    ring(hx, hy - 6, 168, 15, WHITE, 110, math.pi * 1.02, math.pi * 1.42)
    circle(hx - 128, hy - 128, 13, WHITE, 160)
    # helmet base collar
    bez((hx-150, hy+168), (hx-60, hy+205), (hx+60, hy+205), (hx+150, hy+168), 34, INK)
    bez((hx-150, hy+168), (hx-60, hy+205), (hx+60, hy+205), (hx+150, hy+168), 24, TEAL)

    # right arm raised, lifting the noodles high out of the cup
    line(545, 600, 628, 508, 80, INK); line(545, 600, 628, 508, 66, SUIT)
    circle(640, 498, 42, INK); circle(640, 498, 36, TAN)
    ellipse(640, 506, 18, 14, PINK)

    # ---- ramen cup, floating front and centre-right ----
    cx, cy = 700, 715
    # long noodle strands from cup up to the chopsticks, and one to the mouth
    for i, off in enumerate((-46, -22, 0, 24, 48)):
        wave(cx + off, cy - 88, 676 + off * 0.4, 482, 13, 2.2, 12, INK, phase=i * 1.3)
        wave(cx + off, cy - 88, 676 + off * 0.4, 482, 13, 2.2, 7.5, NOOD, phase=i * 1.3)
    wave(648, 478, hx + 34, hy + 78, 18, 2.0, 12, INK)
    wave(648, 478, hx + 34, hy + 78, 18, 2.0, 7.5, NOOD)
    # chopsticks gripped by the paw, tips pinching the noodle bundle
    line(578, 424, 692, 500, 17, INK); line(578, 424, 692, 500, 11, BROWN)
    line(598, 402, 710, 484, 17, INK); line(598, 402, 710, 484, 11, C("a96f35"))
    circle(640, 498, 30, TAN)  # paw fingers over sticks
    ellipse(640, 506, 16, 12, PINK)
    for dx, dy in ((-20, -18), (2, -24), (22, -16)):
        circle(640 + dx, 498 + dy, 12, INK); circle(640 + dx, 498 + dy, 9, TAN)
    # cup body
    poly([(cx-128, cy-78), (cx+128, cy-78), (cx+96, cy+128), (cx-96, cy+128)], INK)
    poly([(cx-120, cy-72), (cx+120, cy-72), (cx+90, cy+120), (cx-90, cy+120)], RED)
    poly([(cx-120, cy-72), (cx-52, cy-72), (cx-40, cy+120), (cx-90, cy+120)], DRED, 130)
    # label: wide oval so the word fits inside it
    ellipse(cx, cy + 30, 84, 62, INK); ellipse(cx, cy + 30, 78, 56, CREAM)
    text("RAMEN", cx, cy + 14, 4.4, DRED)
    wave(cx - 34, cy + 50, cx + 34, cy + 50, 7, 2.0, 7, ORANGE)
    star(cx - 60, cy + 30, 9, YEL); star(cx + 60, cy + 30, 9, YEL)
    # rim + noodle surface
    ellipse(cx, cy - 78, 132, 40, INK)
    ellipse(cx, cy - 80, 124, 34, C("ffe9b8"))
    for i, (ox, oy) in enumerate([(-70,-86),(-30,-96),(16,-90),(58,-84),(-48,-72),(34,-70),(78,-94)]):
        wave(cx + ox - 26, cy + oy, cx + ox + 26, cy + oy, 6, 1.6, 8, NOOD, phase=i * 1.7)
    # toppings: egg + narutomaki + spring onion on the surface
    circle(cx - 66, cy - 92, 24, WHITE); circle(cx - 66, cy - 92, 12, ORANGE)
    circle(cx + 72, cy - 88, 20, WHITE); ring(cx + 72, cy - 88, 9, 6, PINK)
    for ox, oy in ((-12, -100), (30, -102), (-34, -70), (52, -68)):
        ring(cx + ox, cy + oy, 7, 5, GREEN)
    # broth droplets flying off the cup
    droplet(cx - 158, cy - 40, 12); droplet(cx + 152, cy - 96, 10)
    droplet(cx + 138, cy + 60, 9); droplet(cx - 140, cy + 96, 8)

    # foreground sparkles of joy
    star(150, 620, 16, YEL); star(905, 880, 14, YEL); star(120, 800, 11, C("ffe9a3"))
    # gentle vignette corners
    for cxv, cyv in ((0, 0), (1024, 0), (0, 1024), (1024, 1024)):
        circle(cxv, cyv, 300, C("06182b"), 46)

def downsample():
    out = bytearray(1024 * 1024 * 3)
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x; i1 = r1 + 6 * x; j = o + 3 * x
            out[j]   = (px[i0] + px[i0+3] + px[i1] + px[i1+3]) // 4
            out[j+1] = (px[i0+1] + px[i0+4] + px[i1+1] + px[i1+4]) // 4
            out[j+2] = (px[i0+2] + px[i0+5] + px[i1+2] + px[i1+5]) // 4
    return out

def write_png(path, rgb):
    raw = bytearray()
    stride = 1024 * 3
    for y in range(1024):
        raw.append(1)  # Sub filter
        row = rgb[y * stride:(y + 1) * stride]
        prev = bytearray(3)
        enc = bytearray(stride)
        for i, v in enumerate(row):
            enc[i] = (v - prev[i % 3]) & 0xFF
            prev[i % 3] = v
        raw += enc
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)

def main():
    draw()
    rgb = downsample()
    try:
        os.makedirs("/output", exist_ok=True)
        write_png("/output/entry.png", rgb)
    except OSError:
        os.makedirs("output", exist_ok=True)
        write_png(os.path.join("output", "entry.png"), rgb)

if __name__ == "__main__":
    main()
