#!/usr/bin/env python3
"""Render the README images from the real indicator drawing code in dictate.py.

    ~/.local/share/dictate/venv/bin/python docs/render.py

Writes docs/pill-*.png and docs/demo.gif. The desktop and editor in the demo
are a mock-up; the pill is drawn by Overlay.draw itself.
"""
import importlib.util
import math
import os
import random

import cairo
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("dictate", os.path.join(HERE, "..", "dictate.py"))
dictate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dictate)          # loads no model: that happens in Dictate()
Overlay = dictate.Overlay

W, H = 960, 540
FPS = 12
SCALE = 1.5                               # pill scale in the demo (it's small at 1x)
random.seed(4)


# ---- pill -----------------------------------------------------------------
def pill_surface(state, levels=None, phase=0.0, scale=1.0):
    ov = Overlay.__new__(Overlay)         # skip __init__: no GTK window needed
    ov.state, ov.phase = state, phase
    ov.levels = levels if levels is not None else [0.0] * Overlay.BARS
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32,
                              math.ceil(Overlay.W * scale), math.ceil(Overlay.H * scale))
    cr = cairo.Context(surf)
    cr.scale(scale, scale)
    ov.draw(None, cr)
    return surf


def speech_levels(t, n=Overlay.BARS, step=1 / 30):
    """Fake but plausible mic levels: syllable bursts with pauses."""
    out = []
    for i in range(n):
        tt = t - (n - 1 - i) * step
        if tt < 0:
            out.append(0.0)
            continue
        syll = abs(math.sin(tt * 9)) * 0.55 + abs(math.sin(tt * 3.7 + 1)) * 0.45
        word_gap = 0.12 if (tt % 1.15) > 0.95 else 1.0
        out.append(min(1.0, (0.1 + 0.72 * syll) * word_gap))
    return out


# ---- scene ----------------------------------------------------------------
def rounded(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def text(cr, s, x, y, size, rgba, bold=False):
    cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL,
                        cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size)
    cr.set_source_rgba(*rgba)
    cr.move_to(x, y)
    cr.show_text(s)
    return cr.text_extents(s).x_advance


def frame(f):
    """f: dict describing the frame. Returns a PIL RGB image."""
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    cr = cairo.Context(surf)

    # desktop
    g = cairo.LinearGradient(0, 0, W, H)
    g.add_color_stop_rgb(0, 0.16, 0.22, 0.30)
    g.add_color_stop_rgb(1, 0.10, 0.12, 0.18)
    cr.set_source(g)
    cr.paint()

    # editor window
    wx, wy, ww, wh = 150, 46, 660, 300
    cr.set_source_rgba(0, 0, 0, 0.35)
    rounded(cr, wx + 2, wy + 6, ww, wh, 10)
    cr.fill()
    cr.set_source_rgb(0.98, 0.98, 0.97)
    rounded(cr, wx, wy, ww, wh, 10)
    cr.fill()
    focused = f["focused"]
    cr.set_source_rgb(*((0.90, 0.90, 0.89) if focused else (0.95, 0.95, 0.94)))
    rounded(cr, wx, wy, ww, 34, 10)
    cr.rectangle(wx, wy + 20, ww, 14)
    cr.fill()
    for i, c in enumerate([(0.93, 0.36, 0.33), (0.96, 0.75, 0.25), (0.35, 0.78, 0.38)]):
        cr.set_source_rgba(*c, 1.0 if focused else 0.35)
        cr.arc(wx + 18 + i * 20, wy + 17, 6, 0, 2 * math.pi)
        cr.fill()
    text(cr, "meeting-notes.txt", wx + ww / 2 - 62, wy + 22, 13,
         (0.2, 0.2, 0.2, 1.0 if focused else 0.45))

    lines = ["Agenda for Monday", "", "- Q1 roadmap check-in", "- "]
    tx, ty, lh = wx + 28, wy + 70, 26
    for i, line in enumerate(lines):
        bold = i == 0
        text(cr, line, tx, ty + i * lh, 16, (0.15, 0.15, 0.17, 1), bold=bold)
    cx = tx + text(cr, "- ", tx, ty + 3 * lh, 16, (0, 0, 0, 0))
    typed = f["typed"]
    if typed:
        if f.get("highlight"):
            cr.select_font_face("Sans")
            cr.set_font_size(16)
            ext = cr.text_extents(typed)
            cr.set_source_rgba(0.35, 0.6, 1.0, 0.18 * f["highlight"])
            cr.rectangle(cx - 2, ty + 3 * lh - 17, ext.x_advance + 4, 23)
            cr.fill()
        cx += text(cr, typed, cx, ty + 3 * lh, 16, (0.15, 0.15, 0.17, 1))
    if focused and f["cursor"]:
        cr.set_source_rgb(0.15, 0.15, 0.17)
        cr.rectangle(cx + 1, ty + 3 * lh - 16, 1.6, 21)
        cr.fill()

    # pill (real drawing code), bottom center like on a real screen
    if f.get("pill"):
        ps = pill_surface(f["pill"], f.get("levels"), f.get("phase", 0.0), SCALE)
        px = (W - ps.get_width()) / 2
        py = 372
        cr.set_source_surface(ps, px, py)
        cr.paint()
        if f.get("chirp"):
            a = f["chirp"]
            text(cr, "♪", px + ps.get_width() + 12, py + 26 - 10 * (1 - a), 22, (1, 1, 1, a))

    # Alt keycap
    kx, ky = 40, 440
    down = f["alt"]
    off = 3 if down else 0
    cr.set_source_rgba(0, 0, 0, 0.5)
    rounded(cr, kx, ky + 4, 62, 44, 8)
    cr.fill()
    cr.set_source_rgb(*((0.98, 0.84, 0.42) if down else (0.86, 0.87, 0.90)))
    rounded(cr, kx, ky + off, 62, 44 - off, 8)
    cr.fill()
    text(cr, "Alt", kx + 17, ky + 28 + off / 2, 16, (0.15, 0.15, 0.18, 1), bold=True)
    text(cr, "held" if down else "", kx + 72, ky + 28, 13, (1, 1, 1, 0.6))

    # caption
    cr.set_source_rgba(0, 0, 0, 0.35)
    cr.rectangle(0, H - 44, W, 44)
    cr.fill()
    cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(17)
    ext = cr.text_extents(f["caption"])
    text(cr, f["caption"], (W - ext.x_advance) / 2, H - 16, 17, (1, 1, 1, 0.95))

    return Image.frombuffer("RGBA", (W, H), bytes(surf.get_data()), "raw", "BGRA", 0, 1).convert("RGB")


# ---- timeline -------------------------------------------------------------
SENTENCE_1 = "Move the launch review to Thursday and invite design."
SENTENCE_2 = "Remember to send the slides to Priya."


def timeline():
    frames = []

    def add(seconds, **kw):
        n = max(1, round(seconds * FPS))
        start = len(frames)
        for i in range(n):
            t = (len(frames)) / FPS
            frames.append({k: (v(i / n, t) if callable(v) else v) for k, v in kw.items()})
        return start

    base = dict(focused=True, typed="", alt=False, pill=None)
    blink = lambda p, t: (t % 1.0) < 0.55

    add(1.4, **base, cursor=blink, caption="1. Click into any text field")
    talk_t0 = len(frames) / FPS
    add(2.8, **{**base, "alt": True, "pill": "listening"}, cursor=True,
        levels=lambda p, t: speech_levels(t - talk_t0),
        phase=lambda p, t: t, chirp=lambda p, t: max(0.0, 1 - (t - talk_t0) * 2.5),
        caption="2. Hold Alt and talk  ·  chirp + red pill + live mic level")
    add(0.9, **{**base, "pill": "transcribing"}, cursor=True, phase=lambda p, t: t,
        chirp=lambda p, t: max(0.0, 1 - p * 3),
        caption="3. Let go  ·  it transcribes locally, on your CPU")
    add(2.4, **{**base, "typed": SENTENCE_1}, cursor=blink,
        highlight=lambda p, t: max(0.0, 1 - p * 1.5),
        caption="4. The text is pasted right where your cursor was")

    done = {**base, "typed": SENTENCE_1, "focused": False}
    add(1.4, **done, cursor=False, caption="No text field focused? (here: clicked the desktop)")
    talk_t1 = len(frames) / FPS
    add(2.2, **{**done, "alt": True, "pill": "listening"}, cursor=False,
        levels=lambda p, t: speech_levels(t - talk_t1), phase=lambda p, t: t,
        chirp=lambda p, t: max(0.0, 1 - (t - talk_t1) * 2.5),
        caption="Hold Alt and talk, same as before")
    add(0.8, **{**done, "pill": "transcribing"}, cursor=False, phase=lambda p, t: t,
        caption="Let go...")
    add(2.6, **{**done, "pill": "copied"}, cursor=False,
        caption="...nothing took the paste, so it's waiting on your clipboard (Ctrl+V)")
    add(0.8, **done, cursor=False, caption="")
    return frames


def main():
    for state in ("listening", "transcribing", "copied"):
        levels = speech_levels(1.3) if state == "listening" else None
        pill_surface(state, levels, phase=0.26, scale=2).write_to_png(
            os.path.join(HERE, f"pill-{state}.png"))

    imgs = [frame(f) for f in timeline()]
    sample = imgs[::max(1, len(imgs) // 12)]   # palette must cover red, amber and blue pills
    sheet = Image.new("RGB", (W, H * len(sample)))
    for i, im in enumerate(sample):
        sheet.paste(im, (0, H * i))
    swatch = Image.new("RGB", (W, H))          # small but important colors get palette slots
    colors = [(242, 69, 69), (250, 179, 51), (89, 166, 255), (237, 92, 84), (245, 191, 64),
              (89, 199, 97), (250, 214, 107), (255, 255, 255), (20, 20, 26), (38, 38, 43)]
    for i, c in enumerate(colors):
        swatch.paste(c, (i * W // len(colors), 0, (i + 1) * W // len(colors), H))
    sheet.paste(swatch, (0, 0))
    pal = sheet.quantize(colors=200, method=Image.Quantize.MEDIANCUT)
    q = [im.quantize(palette=pal, dither=Image.Dither.NONE) for im in imgs]
    out = os.path.join(HERE, "demo.gif")
    q[0].save(out, save_all=True, append_images=q[1:], duration=int(1000 / FPS),
              loop=0, optimize=True, disposal=1)
    print(f"{len(q)} frames -> {out} ({os.path.getsize(out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
