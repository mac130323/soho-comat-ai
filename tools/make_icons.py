#!/usr/bin/env python3
"""Generate PWA icons for SOHO 혜성 AI 탐색기 (dark #080c16 + LASCO corona orange + comet cyan)."""
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons")
os.makedirs(OUT, exist_ok=True)
S = 1024
BG = (8, 12, 22, 255)
CYAN = (56, 189, 248)
ORANGE = (255, 90, 31)
WHITE = (241, 245, 249)


def radial_glow(size, center, radius, color, strength=1.0):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = img.load()
    cx, cy = center
    for y in range(size):
        for x in range(size):
            d = math.hypot(x - cx, y - cy)
            if d < radius:
                t = (1 - d / radius) ** 2 * strength
                a = int(max(0, min(255, 255 * t)))
                px[x, y] = (color[0], color[1], color[2], a)
    return img


def make_icon():
    random.seed(7)
    base = Image.new("RGBA", (S, S), BG)
    d = ImageDraw.Draw(base)

    # deep-space subtle vertical gradient
    for y in range(S):
        t = y / S
        c = (int(8 + 6 * t), int(12 + 8 * t), int(22 + 16 * t), 255)
        d.line([(0, y), (S, y)], fill=c)

    # stars
    for _ in range(130):
        x = random.randint(30, S - 30)
        y = random.randint(30, S - 30)
        r = random.choice([1, 1, 1, 2, 2, 3])
        b = random.randint(120, 230)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(b, b, min(255, b + 20), 230))

    cx, cy = 500, 560

    # solar corona glow (orange) around the occulter
    corona = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    cp = corona.load()
    for y in range(S):
        for x in range(S):
            dist = math.hypot(x - cx, y - cy)
            if 220 <= dist <= 470:
                t = 1 - (dist - 220) / 250.0
                t = t ** 2.4
                # blend orange -> amber -> faint red outward
                r = 255
                g = int(90 + 110 * t)
                b = int(31 * (1 - t))
                a = int(235 * t)
                cp[x, y] = (r, g, b, a)
    corona = corona.filter(ImageFilter.GaussianBlur(26))
    base.alpha_composite(corona)

    # bright thin chromosphere ring
    ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rd.ellipse([cx - 232, cy - 232, cx + 232, cy + 232], outline=(255, 170, 90, 235), width=10)
    ring = ring.filter(ImageFilter.GaussianBlur(6))
    base.alpha_composite(ring)

    # occulter disk
    occ = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(occ)
    od.ellipse([cx - 226, cy - 226, cx + 226, cy + 226], fill=(4, 6, 12, 255))
    base.alpha_composite(occ)
    # faint inner disc gradient
    inner_glow = radial_glow(S, (cx, cy), 226, (30, 45, 80), 0.35)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([cx - 226, cy - 226, cx + 226, cy + 226], fill=255)
    base.paste(Image.alpha_composite(base.crop((0, 0, S, S)), inner_glow), (0, 0), mask)

    # comet: head at upper right, tail streaming outward (away from the Sun at center)
    head = (700, 310)
    tail_dir = (0.86, -0.51)  # pointing up-right
    tail_len = 470
    tail = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    td = ImageDraw.Draw(tail)
    for i in range(120):
        t = i / 119.0
        x = head[0] + tail_dir[0] * tail_len * t
        y = head[1] + tail_dir[1] * tail_len * t
        width = 26 + 120 * t
        alpha = int(210 * (1 - t) ** 1.4)
        col = (
            int(CYAN[0] * (1 - t) + ORANGE[0] * t),
            int(CYAN[1] * (1 - t) + ORANGE[1] * t),
            int(CYAN[2] * (1 - t) + ORANGE[2] * t),
            alpha,
        )
        # perpendicular vector
        px_, py_ = -tail_dir[1], tail_dir[0]
        poly = [
            (x + px_ * width, y + py_ * width),
            (x - px_ * width, y - py_ * width),
        ]
        td.line(poly, fill=col, width=14)
    tail = tail.filter(ImageFilter.GaussianBlur(18))
    base.alpha_composite(tail)

    # comet head glow + core
    glow = radial_glow(S, head, 120, (120, 220, 255), 0.95)
    base.alpha_composite(glow)
    core_glow = radial_glow(S, head, 46, (255, 255, 255), 1.0)
    base.alpha_composite(core_glow)
    hd = ImageDraw.Draw(base)
    hd.ellipse([head[0] - 26, head[1] - 26, head[0] + 26, head[1] + 26], fill=(255, 255, 255, 255))
    hd.ellipse([head[0] - 16, head[1] - 16, head[0] + 16, head[1] + 16], fill=(224, 247, 255, 255))

    return base


def main():
    icon = make_icon()
    for size, name in [(512, "icon-512.png"), (192, "icon-192.png"), (180, "apple-touch-icon.png"), (32, "favicon-32.png")]:
        icon.resize((size, size), Image.LANCZOS).save(os.path.join(OUT, name), "PNG", optimize=True)
        print("wrote", os.path.join(OUT, name))


if __name__ == "__main__":
    main()
