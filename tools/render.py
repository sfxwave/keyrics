#!/usr/bin/env python3
"""Draw assets/keyrics.gif and assets/logo.png with the real firmware effect. Needs Pillow, a C compiler and gifsicle (optional).
usage: tools/render.py FONT.ttf"""
import ctypes
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "host"))
from keyrics.preview import ROWS  # noqa: E402

FPS, BEAT, BEATS = 20, 0.6, 12
OUT = 800  # width of the pictures
W, H, S = 960, 500, 2  # drawn at 2x, then made smaller
U, KX, KY = 53, 56, 196
BG, CASE, CAP = (13, 12, 20), (27, 25, 38), (38, 36, 52)
WORDS = [(8, .9, "with"), (9, .9, "lyrics"), (10, 1.3, "too")]  # first the bars alone


def firmware():
    lib = Path(tempfile.mkdtemp()) / "fw.so"
    subprocess.run(["cc", "-std=gnu11", "-shared", "-fPIC", "-O2", "-o", str(lib), str(ROOT / "tests/firmware.c")], check=True)
    fw = ctypes.CDLL(str(lib))
    fw.draw.restype = ctypes.POINTER(ctypes.c_uint8 * 384)
    return fw


def layout():
    keys = []
    for r, row in enumerate(ROWS):
        x = 0
        for label, width, _ in row:
            keys.append((x, r, width, label))
            x += width
    return keys


def music(t):
    beat = t / BEAT % 1
    kick, snare = math.exp(-5 * beat), math.exp(-6 * beat) * (int(t / BEAT) % 2)
    out = []
    for b in range(15):
        level = kick * math.exp(-(b / 2.6) ** 2) * .9 + snare * math.exp(-((b - 8) / 3) ** 2) * .7
        level += (.46 + .34 * math.sin(2 * math.pi * (t / (BEAT * 4) * (1 + b % 3) + b * .37))) * (.62 + .38 * math.exp(-3 * (t / BEAT * 2 % 1)))
        out.append(max(0, min(255, int(level * 235))))
    return bytes(out)


def main(font_path):
    fw, keys = firmware(), layout()
    centres = [((x + w / 2 - .5) / 15 * 224, r * 16) for x, r, w, _ in keys]
    fw.board(bytes(v for x, y in centres for v in (max(0, min(224, round(x))), y)), len(keys))
    fw.look(0, 6)
    led = {label.lower(): i for i, (_, _, _, label) in enumerate(keys) if len(label) == 1}

    def font(size, weight=700):
        f = ImageFont.truetype(font_path, size * S)
        try:
            f.set_variation_by_axes([weight])
        except OSError:
            pass
        return f

    big, small, tag = font(92, 800), font(15, 600), font(21, 500)
    word = "keyrics"
    left = (W * S - big.getlength(word)) / 2
    letters = [(left + big.getlength(word[:i]), c) for i, c in enumerate(word)]

    def frame(t):
        pixels = fw.draw(0, 0).contents
        colour = [tuple(pixels[3 * i:3 * i + 3]) for i in range(len(keys))]
        light = Image.new("RGB", (W * S, H * S))
        d = ImageDraw.Draw(light)
        for (x, r, w, _), c in zip(keys, colour):
            a, b = (KX + x * U) * S, (KY + r * U) * S
            d.rounded_rectangle((a, b, a + (w * U - 2) * S, b + (U - 2) * S), 8 * S, fill=c)
        glow = light.resize((W // 2, H // 2)).filter(ImageFilter.GaussianBlur(9)).resize((W * S, H * S))
        im = Image.new("RGB", (W * S, H * S), BG)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle(((KX - 14) * S, (KY - 14) * S, (KX + 16 * U + 12) * S, (KY + 5 * U + 12) * S), 18 * S, fill=CASE)
        im = ImageChops.add(im, glow.point(lambda v: int(v * .75)))
        d = ImageDraw.Draw(im)
        for (x, r, w, label), c in zip(keys, colour):
            a, b = (KX + x * U) * S, (KY + r * U) * S
            face = tuple(int(k + (v - k) * .80 * max(c) / 255) for k, v in zip(CAP, c))
            d.rounded_rectangle((a + 3 * S, b + 2 * S, a + (w * U - 6) * S, b + (U - 8) * S), 7 * S, fill=face)
            shown = label if label.isascii() else ""
            ink = (255, 255, 255) if max(c) > 110 else (122, 118, 146)
            d.text((a + (w * U / 2 - 1) * S, b + (U / 2 - 3) * S), shown, font=small, fill=ink, anchor="mm")
        # the name moves with the bars under it
        text = Image.new("RGB", im.size)
        d = ImageDraw.Draw(text)
        for x, c in letters:
            at = (x + big.getlength(c) / 2) / S
            under = [v for (kx, _, w, _), v in zip(keys, colour) if KX + kx * U <= at < KX + (kx + w) * U]
            on, power = max(under, key=max), sum(max(v) for v in under) / 255 / len(under)
            d.text((x, 30 * S), c, font=big, fill=tuple(int(110 + (v * .7 + 76 - 110) * min(1, power * 1.3)) for v in on))
        im = ImageChops.lighter(im, text)
        halo = text.resize((W // 2, H // 2)).filter(ImageFilter.GaussianBlur(7)).resize(im.size)
        im = ImageChops.add(im, halo.point(lambda v: int(v * .45)))
        ImageDraw.Draw(im).text((W * S / 2, 156 * S), "a music visualiser for your keyboard", font=tag, fill=(170, 166, 196), anchor="mm")
        return im.resize((OUT, OUT * H // W), Image.LANCZOS)

    frames, step = [], 10
    total, said = round(BEAT * BEATS * FPS), set()
    for lap in range(2):  # the first lap warms up, so the loop has no seam
        said.clear()
        for f in range(total):
            for _ in range(1000 // FPS // step):
                fw.draw(0, step)
            t = f / FPS
            fw.levels(music(t))
            for n, (beat, length, text) in enumerate(WORDS):
                if n not in said and t >= beat * BEAT:
                    said.add(n)
                    fw.word(bytes(led[c] for c in text), len(text), int(length * BEAT * 1000))
            if f % round(BEAT * 4 * FPS) == 0:
                fw.ripple(16, 190)
            if lap:
                frames.append(frame(t))
    best = max(frames[:total // 2], key=lambda f: sum(f.convert("L").histogram()[60:]))
    best.save(ROOT / "assets/logo.png", optimize=True)
    # one palette for every frame, or the background shimmers
    w, h = best.size
    sheet = Image.new("RGB", (w, h * 6))
    for i in range(6):
        sheet.paste(frames[i * total // 6 + 3], (0, h * i))
    palette = sheet.quantize(128, method=Image.Quantize.MEDIANCUT)
    small_frames = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    path = ROOT / "assets/keyrics.gif"
    small_frames[0].save(path, save_all=True, append_images=small_frames[1:], duration=1000 // FPS, loop=0, optimize=False, disposal=1)
    if shutil.which("gifsicle"):
        subprocess.run(["gifsicle", "-b", "-O3", "--lossy=40", str(path)], check=True)
    print(path, path.stat().st_size // 1024, "KB,", len(frames), "frames")
    return frames


if __name__ == "__main__":
    main(sys.argv[1])
