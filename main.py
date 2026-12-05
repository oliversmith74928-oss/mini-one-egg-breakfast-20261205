#!/usr/bin/env python3
"""One Egg, One Legendary Breakfast.

Draws a 1024x1024 breakfast plate with pure Python standard library
(zlib + struct hand-written PNG encoder) and writes it to
$MAKEFUN_OUTPUT_DIR/entry.png (default: ./output/entry.png).

Deterministic: no clock, no randomness, no network. Two runs produce
byte-identical output.
"""

import math
import os
import struct
import zlib

W = 1024
H = 1024


def clamp(v, lo=0, hi=255):
    return lo if v < lo else hi if v > hi else v


def hash2(x, y):
    """Deterministic integer hash -> float in [0, 1)."""
    h = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * 1274126177) & 0xFFFFFFFF
    h ^= h >> 16
    return (h & 0xFFFFFF) / 16777216.0


class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def set(self, x, y, r, g, b):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i] = r
            self.px[i + 1] = g
            self.px[i + 2] = b

    def blend(self, x, y, r, g, b, a):
        """Blend colour (r,g,b) over pixel (x,y) with alpha a in [0,1]."""
        if a <= 0.0 or not (0 <= x < self.w and 0 <= y < self.h):
            return
        i = (y * self.w + x) * 3
        if a >= 1.0:
            self.px[i] = r
            self.px[i + 1] = g
            self.px[i + 2] = b
            return
        ia = 1.0 - a
        self.px[i] = clamp(int(self.px[i] * ia + r * a))
        self.px[i + 1] = clamp(int(self.px[i + 1] * ia + g * a))
        self.px[i + 2] = clamp(int(self.px[i + 2] * ia + b * a))

    def fill_rect(self, x0, y0, x1, y1, color):
        r, g, b = color
        for y in range(max(0, y0), min(self.h, y1)):
            for x in range(max(0, x0), min(self.w, x1)):
                self.set(x, y, r, g, b)

    def disc(self, cx, cy, rx, ry, color, alpha=1.0):
        """Filled ellipse."""
        r, g, b = color
        x0 = max(0, int(cx - rx) - 1)
        x1 = min(self.w - 1, int(cx + rx) + 1)
        y0 = max(0, int(cy - ry) - 1)
        y1 = min(self.h - 1, int(cy + ry) + 1)
        for y in range(y0, y1 + 1):
            dy = (y - cy) / ry
            dx = math.sqrt(max(0.0, 1.0 - dy * dy))
            xa = int(cx - dx * rx)
            xb = int(cx + dx * rx)
            for x in range(max(x0, xa), min(x1, xb) + 1):
                self.blend(x, y, r, g, b, alpha)

    def disc_gradient(self, cx, cy, rx, ry, c_inner, c_outer, alpha=1.0):
        """Filled ellipse shaded from c_inner (centre) to c_outer (edge)."""
        x0 = max(0, int(cx - rx) - 1)
        x1 = min(self.w - 1, int(cx + rx) + 1)
        y0 = max(0, int(cy - ry) - 1)
        y1 = min(self.h - 1, int(cy + ry) + 1)
        for y in range(y0, y1 + 1):
            dy = (y - cy) / ry
            t2 = dy * dy
            dx = math.sqrt(max(0.0, 1.0 - t2))
            xa = int(cx - dx * rx)
            xb = int(cx + dx * rx)
            for x in range(max(x0, xa), min(x1, xb) + 1):
                ddx = (x - cx) / rx
                t = math.sqrt(min(1.0, ddx * ddx + t2))
                # ease the gradient so the bright centre stays wide
                tt = t * t * (3.0 - 2.0 * t)
                r = int(c_inner[0] + (c_outer[0] - c_inner[0]) * tt)
                g = int(c_inner[1] + (c_outer[1] - c_inner[1]) * tt)
                b = int(c_inner[2] + (c_outer[2] - c_inner[2]) * tt)
                self.blend(x, y, r, g, b, alpha)

    def ring(self, cx, cy, rx, ry, width, color, alpha=1.0):
        """Thin ellipse outline (drawn as many small discs is slow; use
        scanline band between outer and inner ellipse)."""
        r, g, b = color
        x0 = max(0, int(cx - rx) - 1)
        x1 = min(self.w - 1, int(cx + rx) + 1)
        y0 = max(0, int(cy - ry) - 1)
        y1 = min(self.h - 1, int(cy + ry) + 1)
        irx = rx - width
        iry = ry - width
        for y in range(y0, y1 + 1):
            dy = (y - cy) / ry
            dx = math.sqrt(max(0.0, 1.0 - dy * dy))
            xa = int(cx - dx * rx)
            xb = int(cx + dx * rx)
            dyi = (y - cy) / iry if iry > 0 else 2.0
            if abs(dyi) < 1.0:
                dxi = math.sqrt(max(0.0, 1.0 - dyi * dyi))
                ixa = int(cx - dxi * irx)
                ixb = int(cx + dxi * irx)
            else:
                ixa = ixb = -1
            for x in range(max(x0, xa), min(x1, xb) + 1):
                if ixa <= x <= ixb:
                    continue
                self.blend(x, y, r, g, b, alpha)

    def polygon(self, pts, color, alpha=1.0):
        """Scanline-filled polygon."""
        r, g, b = color
        ys = [p[1] for p in pts]
        y0 = max(0, int(min(ys)))
        y1 = min(self.h - 1, int(max(ys)) + 1)
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    t = (y - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                for x in range(max(0, int(xs[k])), min(self.w - 1, int(xs[k + 1])) + 1):
                    self.blend(x, y, r, g, b, alpha)

    def blob(self, cx, cy, base_r, wobble, color, alpha=1.0, squash=1.0):
        """Organic blob: radius varies smoothly with angle."""
        r, g, b = color
        rad = int(base_r * (1.0 + wobble) + 2)
        x0 = max(0, cx - rad)
        x1 = min(self.w - 1, cx + rad)
        y0 = max(0, int(cy - rad * squash))
        y1 = min(self.h - 1, int(cy + rad * squash) + 1)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                dx = (x - cx) / base_r
                dy = (y - cy) / (base_r * squash)
                ang = math.atan2(dy, dx)
                rr = 1.0 + wobble * math.sin(3.0 * ang + 0.7) \
                    + 0.5 * wobble * math.sin(7.0 * ang + 2.1)
                if dx * dx + dy * dy <= rr * rr:
                    self.blend(x, y, r, g, b, alpha)


def rot(px, py, cx, cy, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    dx, dy = px - cx, py - cy
    return (cx + dx * c - dy * s, cy + dx * s + dy * c)


def draw_toast(cv, cx, cy, w, h, deg):
    """A slice of golden toast, rotated."""
    # crust (outer rounded rect approximated by polygon)
    hw, hh = w / 2.0, h / 2.0
    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    pts = [rot(cx + x, cy + y, cx, cy, deg) for x, y in corners]
    cv.polygon(pts, (176, 110, 42))
    # crumb, slightly smaller
    m = 14
    inner = [(-hw + m, -hh + m), (hw - m, -hh + m),
             (hw - m, hh - m), (-hw + m, hh - m)]
    pts2 = [rot(cx + x, cy + y, cx, cy, deg) for x, y in inner]
    cv.polygon(pts2, (232, 190, 118))
    # toast blotches: golden-brown patches
    for (ox, oy, rr) in [(-38, -30, 26), (30, 18, 30), (8, -48, 18),
                         (-14, 42, 22), (48, -38, 14)]:
        bx, by = rot(cx + ox, cy + oy, cx, cy, deg)
        cv.disc(int(bx), int(by), rr, int(rr * 0.8), (205, 148, 66), 0.55)


def draw_leaf(cv, cx, cy, length, deg, color=(74, 138, 62)):
    """A simple pointed leaf (two arcs via discs + a vein)."""
    # leaf body: stretched ellipse rotated
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    rx, ry = length / 2.0, length / 4.6
    x0 = max(0, int(cx - length / 2) - 2)
    x1 = min(cv.w - 1, int(cx + length / 2) + 2)
    y0 = max(0, int(cy - length / 2) - 2)
    y1 = min(cv.h - 1, int(cy + length / 2) + 2)
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            dx = (x - cx) * ca + (y - cy) * sa
            dy = -(x - cx) * sa + (y - cy) * ca
            if (dx / rx) ** 2 + (dy / ry) ** 2 <= 1.0:
                shade = 0.92 + 0.16 * hash2(x // 3, y // 3)
                cv.blend(x, y, clamp(int(color[0] * shade)),
                         clamp(int(color[1] * shade)),
                         clamp(int(color[2] * shade)), 0.95)
    # vein
    for t in range(0, int(length * 0.8), 2):
        vx = cx + (t - length * 0.4) * ca
        vy = cy + (t - length * 0.4) * sa
        cv.blend(int(vx), int(vy), 52, 96, 44, 0.8)


def draw_tomato(cv, cx, cy, r):
    """Cherry tomato half, cut side up."""
    cv.disc(cx, cy, r, r, (196, 38, 28))
    cv.disc(cx, cy, int(r * 0.82), int(r * 0.82), (226, 74, 48))
    # flesh segments
    cv.disc(cx - int(r * 0.3), cy, int(r * 0.34), int(r * 0.5), (240, 120, 88), 0.9)
    cv.disc(cx + int(r * 0.3), cy, int(r * 0.34), int(r * 0.5), (240, 120, 88), 0.9)
    # seeds
    for (sx, sy) in [(-8, -6), (10, 4), (-2, 12)]:
        cv.disc(cx + sx, cy + sy, 5, 4, (250, 200, 150), 0.95)
    # gloss highlight
    cv.disc(cx - int(r * 0.35), cy - int(r * 0.4), int(r * 0.28), int(r * 0.18),
            (255, 220, 200), 0.75)


def draw_fork(cv, x, y_top, y_bot):
    """Simple four-tine fork, vertical, on the table right of the plate."""
    metal = (196, 198, 202)
    dark = (150, 152, 158)
    # handle
    cv.fill_rect(x - 9, y_top + 130, x + 10, y_bot, metal)
    cv.fill_rect(x - 9, y_top + 130, x - 5, y_bot, dark)
    # neck widens
    cv.polygon([(x - 9, y_top + 100), (x + 10, y_top + 100),
                (x + 26, y_top + 140), (x - 25, y_top + 140)], metal)
    # head
    cv.fill_rect(x - 25, y_top + 62, x + 26, y_top + 102, metal)
    # tines
    for tx in (-19, -7, 5, 17):
        cv.fill_rect(x + tx - 4, y_top, x + tx + 5, y_top + 66, metal)
    # tine gaps (table colour back over) handled by drawing thin table gaps
    for tx in (-13, -1, 11):
        cv.fill_rect(x + tx - 2, y_top, x + tx + 3, y_top + 60, (168, 122, 80))


def draw_steam(cv, cx, cy, height):
    """Soft rising steam wisps above the hot egg: translucent white
    sine curves, fading with height."""
    for lane, phase in [(-46, 0.0), (0, 1.9), (48, 3.6)]:
        for t in range(0, height, 2):
            yy = cy - t
            xx = cx + lane + int(14 * math.sin(t * 0.045 + phase))
            fade = max(0.0, 0.55 * (1.0 - t / height))
            width = 5 + t // 26
            for dx in range(-width, width + 1):
                a = fade * (1.0 - abs(dx) / (width + 1))
                cv.blend(xx + dx, yy, 255, 255, 255, a)


def draw_juice_glass(cv, cx, cy, w, h):
    """Glass of orange juice, top-right of the table."""
    # glass body (slightly tapered)
    cv.polygon([(cx - w // 2, cy - h // 2), (cx + w // 2, cy - h // 2),
                (cx + w // 2 - 6, cy + h // 2), (cx - w // 2 + 6, cy + h // 2)],
               (235, 238, 240), 0.55)
    # juice
    jw = w // 2 - 8
    cv.polygon([(cx - jw, cy - h // 2 + 26), (cx + jw, cy - h // 2 + 26),
                (cx + jw - 4, cy + h // 2 - 8), (cx - jw + 4, cy + h // 2 - 8)],
               (246, 158, 32))
    # juice surface
    cv.disc(cx, cy - h // 2 + 26, jw, 7, (252, 186, 66))
    # highlight stripe
    cv.polygon([(cx - w // 2 + 10, cy - h // 2 + 8), (cx - w // 2 + 22, cy - h // 2 + 8),
                (cx - w // 2 + 14, cy + h // 2 - 10), (cx - w // 2 + 4, cy + h // 2 - 10)],
               (255, 255, 255), 0.5)
    # rim
    cv.fill_rect(cx - w // 2, cy - h // 2, cx + w // 2 + 1, cy - h // 2 + 4,
                 (225, 228, 232))
    # pulp specks
    for (ox, oy) in [(-14, 30), (18, 55), (-6, 70), (24, 20)]:
        cv.disc(cx + ox, cy + oy, 3, 3, (232, 132, 16), 0.8)


def build():
    cv = Canvas(W, H)

    # ---- wooden table, warm morning light from upper left ----
    for y in range(H):
        plank = y // 128
        for x in range(W):
            grain = math.sin((y + plank * 7) * 0.045 + 1.8 * math.sin(x * 0.011 + plank)) * 9
            n = (hash2(x // 5, y // 5) - 0.5) * 14
            base = 172 + grain + n
            # warm gradient: brighter top-left
            light = 26 * (1.0 - x / W) * 0.55 + 20 * (1.0 - y / H) * 0.45
            r = clamp(int(base + light + 8))
            g = clamp(int(base * 0.72 + light * 0.8))
            b = clamp(int(base * 0.47 + light * 0.5))
            cv.set(x, y, r, g, b)
        # plank seam
        if y % 128 == 127:
            for x in range(W):
                cv.blend(x, y, 96, 62, 34, 0.55)
    # vignette: darken corners gently
    for y in range(H):
        for x in range(W):
            dx = (x - W / 2) / (W / 2)
            dy = (y - H / 2) / (H / 2)
            d = dx * dx + dy * dy
            if d > 0.75:
                cv.blend(x, y, 40, 24, 12, min(0.30, (d - 0.75) * 0.45))

    # ---- soft shadow under the plate ----
    cv.disc(512, 596, 372, 330, (60, 36, 18), 0.28)
    cv.disc(512, 590, 356, 316, (60, 36, 18), 0.18)

    # ---- white plate, centred, slightly below middle ----
    cv.disc(512, 560, 352, 318, (238, 234, 226))
    cv.disc_gradient(512, 560, 340, 306, (255, 255, 253), (232, 228, 220))
    cv.ring(512, 560, 340, 306, 10, (214, 210, 202), 0.9)
    cv.ring(512, 560, 296, 264, 4, (226, 222, 214), 0.7)

    # ---- toast slices on the plate, lower left ----
    draw_toast(cv, 300, 700, 210, 190, -16)
    draw_toast(cv, 386, 742, 200, 180, 14)

    # ---- fried egg: crispy golden edge, white, glossy yolk ----
    # golden crispy fringe
    cv.blob(520, 520, 168, 0.10, (206, 138, 44), 0.95, squash=0.92)
    cv.blob(520, 520, 158, 0.10, (232, 172, 74), 0.9, squash=0.92)
    # egg white, organic shape
    cv.blob(520, 520, 150, 0.09, (252, 250, 244), 1.0, squash=0.92)
    # white shading: soft grey-blue at the rim, bright near yolk
    cv.blob(520, 520, 148, 0.09, (240, 238, 232), 0.35, squash=0.92)
    # browned crispy spots on the white edge
    for (ox, oy, rr) in [(-128, -38, 16), (128, 52, 18), (96, -96, 13),
                         (-96, 96, 15), (40, 132, 12)]:
        cv.disc(520 + ox, 520 + oy, rr, int(rr * 0.8), (214, 150, 58), 0.6)
    # yolk: plump dome, deep orange, glossy highlight
    cv.disc_gradient(524, 512, 84, 78, (255, 190, 40), (224, 110, 8))
    cv.disc(524, 512, 70, 64, (248, 166, 30), 0.35)
    cv.disc(498, 486, 26, 15, (255, 226, 140), 0.85)
    cv.disc(492, 480, 12, 7, (255, 244, 200), 0.9)

    # ---- garnish: tomato halves, leaves, pepper ----
    draw_tomato(cv, 700, 668, 46)
    draw_tomato(cv, 356, 636, 40)
    draw_leaf(cv, 690, 430, 92, -28)
    draw_leaf(cv, 730, 470, 80, 12, color=(92, 156, 70))
    draw_leaf(cv, 340, 440, 84, 205, color=(64, 122, 56))
    # black pepper flakes over the egg
    for (ox, oy) in [(-60, -60), (30, -78), (84, 10), (-20, 66), (58, 60),
                     (-92, 20), (6, -20), (110, -30), (-40, 96)]:
        cv.disc(520 + ox, 520 + oy, 3, 3, (52, 38, 26), 0.9)
    # chive bits
    for (ox, oy, deg) in [(140, 330, 30), (660, 350, -40), (430, 800, 70)]:
        a = math.radians(deg)
        x2 = ox + int(22 * math.cos(a))
        y2 = oy + int(22 * math.sin(a))
        for t in range(0, 22, 2):
            cv.blend(ox + int(t * math.cos(a)), oy + int(t * math.sin(a)),
                     58, 128, 48, 0.95)

    # paprika dust over the egg white
    for (ox, oy) in [(-100, -70), (96, -66), (120, 84), (-70, 110), (20, 118)]:
        cv.disc(520 + ox, 520 + oy, 4, 3, (196, 84, 32), 0.75)

    # melting butter pat on the front toast slice
    bx, by = rot(386, 712, 386, 742, 14)
    cv.polygon([(bx - 26, by - 16), (bx + 26, by - 16),
                (bx + 26, by + 16), (bx - 26, by + 16)], (250, 214, 110))
    cv.polygon([(bx - 26, by - 16), (bx + 26, by - 16),
                (bx + 20, by - 8), (bx - 20, by - 8)], (255, 232, 150))

    # gentle steam rising off the just-fried egg
    draw_steam(cv, 520, 430, 150)

    # ---- fork right of the plate, juice glass top right ----
    draw_fork(cv, 906, 380, 760)
    draw_juice_glass(cv, 836, 218, 118, 168)

    return cv


def write_png(cv, path):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)  # filter: none
        raw += cv.px[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        c += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return c

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    cv = build()
    size = write_png(cv, path)
    print(f"wrote {path}: {W}x{H}, {size} bytes")


if __name__ == "__main__":
    main()
