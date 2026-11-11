"""Slime penyihir imut yang menjelaskan campuran warna TANPA SUARA (semua kode ada di file ini).

Layout (portrait 1080x1920):
  kiri   : kendi kaca (wadah campuran) berisi sendok kayu
  tengah : slime wizard bertopi + tongkat sihir
  kanan  : rak berisi botol kaca warna bahan
Skenario:
  1. Slime mengajak mewarnai: bola warna hasil (mis. ORANGE) bersinar & berputar di atas kepalanya.
  2. Tiap bahan: tongkat menunjuk botol -> botol melayang ke kendi -> menuang -> kembali ke rak.
  3. Sendok melayang mengaduk, warna berubah perlahan -> reveal -> "warna apa selanjutnya?" + like/subscribe/comment.
Penjelasan lewat teks di layar + efek suara sintetis (numpy) + musik lembut.

Pakai:  python -m src.slime orange out.mp4   (dari folder repo)
"""
import math
import os
import random
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

try:
    import colormix
except ImportError:  # dipanggil sebagai paket
    from . import colormix

FPS = 15
SR = 44100
GYF = 0.78  # tinggi tanah (fraksi tinggi video)
INK = (40, 32, 44)
FONT_B = colormix.FONT_B
PAINT = colormix.PAINT_COL
SLIME_COL = (128, 222, 176)
GOLD = (255, 205, 60)
WOOD = (176, 130, 84)
NAMES = {"red": "RED", "yellow": "YELLOW", "blue": "BLUE", "white": "WHITE", "black": "BLACK"}
CONFETTI = [(255, 99, 99), (255, 205, 60), (80, 160, 255), (90, 210, 120), (255, 130, 200), (170, 110, 255)]

T_INTRO, T_ING, T_STIR, T_REVEAL, T_CTA = 3.4, 5.6, 4.0, 3.0, 3.4
CAU_RIM, CAU_RXO, CAU_RYO = 250, 128, 30  # kuali: tinggi bibir dari tanah, jari-jari mulut (satuan u)
BOTTLE_FULL = 0.92  # isi botol saat penuh


# ------------------------------------------------------------------ util
def _font(sz):
    return ImageFont.truetype(FONT_B, max(8, int(sz)))


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out_back(x):
    x = clamp(x)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def ease_io(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def lerp(a, b, k):
    return a + (b - a) * k


def mixc(a, b, k):
    return tuple(int(round(lerp(a[i], b[i], k))) for i in range(3))


def lum(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def rot(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def stext(d, xy, s, size, fill=(255, 255, 255), stroke=0, anchor="mm"):
    d.text(xy, s, font=_font(size), fill=fill, anchor=anchor, stroke_width=int(stroke), stroke_fill=INK)


def chip(d, cx, cy, text, col, u, size=44):
    f = _font(size * u)
    tw = f.getlength(text)
    pw, ph = tw + 46 * u, 74 * u
    d.rounded_rectangle((cx - pw / 2, cy - ph / 2 + 5 * u, cx + pw / 2, cy + ph / 2 + 5 * u), radius=int(ph / 2), fill=INK)
    d.rounded_rectangle((cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2), radius=int(ph / 2), fill=col)
    d.text((cx, cy), text, font=f, fill=(255, 255, 255) if lum(col) < 170 else INK, anchor="mm")


def star(d, cx, cy, r, fill, rot_=0.0):
    pts = []
    for i in range(8):
        a = rot_ + i * math.pi / 4
        rr = r if i % 2 == 0 else r * 0.36
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    d.polygon(pts, fill=fill)


def draw_heart(d, cx, cy, r, fill):
    d.ellipse((cx - r, cy - r * .9, cx, cy + r * .1), fill=fill)
    d.ellipse((cx, cy - r * .9, cx + r, cy + r * .1), fill=fill)
    d.polygon([(cx - r * .98, cy - r * .22), (cx + r * .98, cy - r * .22), (cx, cy + r * 1.0)], fill=fill)


def draw_bell(d, cx, cy, r, fill):
    d.pieslice((cx - r * .8, cy - r * .9, cx + r * .8, cy + r * .7), 180, 360, fill=fill)
    d.polygon([(cx - r * .8, cy - r * .1), (cx + r * .8, cy - r * .1), (cx + r * 1.0, cy + r * .6), (cx - r * 1.0, cy + r * .6)],
              fill=fill)
    d.ellipse((cx - r * .22, cy + r * .5, cx + r * .22, cy + r * .95), fill=fill)


def draw_bubble(d, cx, cy, r, fill):
    d.rounded_rectangle((cx - r, cy - r * .8, cx + r, cy + r * .5), radius=int(r * .35), fill=fill)
    d.polygon([(cx - r * .5, cy + r * .4), (cx - r * .8, cy + r * .95), (cx - r * .1, cy + r * .4)], fill=fill)
    for k in (-1, 0, 1):
        d.ellipse((cx + k * r * .42 - r * .1, cy - r * .3, cx + k * r * .42 + r * .1, cy - r * .1), fill=(255, 255, 255))


HORIZON = 0.60  # garis pertemuan dinding & lantai (fraksi tinggi)


def make_bg(c, w, h, gyf=GYF):
    """Ruang pseudo-3D: dinding di atas, lantai papan kayu berperspektif (titik hilang di tengah)."""
    u = w / 1080
    yh = int(h * HORIZON)
    wall_t, wall_b = mixc((255, 244, 226), c["rgb"], .10), mixc((250, 226, 196), c["rgb"], .20)
    bg = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(bg)
    for y in range(0, yh, 4):
        px.rectangle((0, y, w, y + 4), fill=mixc(wall_t, wall_b, y / yh))
    # panel dinding (wainscot) + garis papan lis
    px.rectangle((0, yh - 150 * u, w, yh), fill=mixc((233, 208, 178), c["rgb"], .12))
    px.line((0, yh - 150 * u, w, yh - 150 * u), fill=mixc(INK, (233, 208, 178), .55), width=max(2, int(4 * u)))
    for k in range(1, 8):
        xx = k * w / 8
        px.line((xx, yh - 150 * u, xx, yh), fill=mixc((233, 208, 178), INK, .12), width=max(2, int(3 * u)))
    # lantai kayu berperspektif
    f1, f2 = mixc((238, 214, 172), c["rgb"], .08), mixc((226, 198, 152), c["rgb"], .08)
    vp = (w / 2, yh - 60 * u)
    px.rectangle((0, yh, w, h), fill=f1)
    n = 16
    for i in range(-n, n):
        xa, xb = w / 2 + i * w * 0.2, w / 2 + (i + 1) * w * 0.2
        if i % 2 == 0:
            px.polygon([(w / 2 + (xa - w / 2) * 0.02, yh), (w / 2 + (xb - w / 2) * 0.02, yh), (xb, h), (xa, h)], fill=f2)
    for i in range(-n, n + 1):
        xb = w / 2 + i * w * 0.2
        px.line((w / 2 + (xb - w / 2) * 0.02, yh, xb, h), fill=mixc(f2, INK, .28), width=max(2, int(3 * u)))
    for k in range(1, 14):
        yy = yh + (h - yh) * (k / 14) ** 1.7
        px.line((0, yy, w, yy), fill=mixc(f2, INK, .14), width=max(2, int(2 * u)))
    px.line((0, yh, w, yh), fill=INK, width=max(3, int(6 * u)))
    # vinyet halus
    vg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(vg).rectangle((0, 0, w, h), fill=(40, 20, 60, 70))
    ImageDraw.Draw(vg).ellipse((-w * .15, -h * .1, w * 1.15, h * 1.05), fill=(0, 0, 0, 0))
    vg = vg.filter(ImageFilter.GaussianBlur(120 * u))
    bg.paste(vg, (0, 0), vg)
    rnd = random.Random(7)
    px = ImageDraw.Draw(bg)
    for _ in range(26):  # bintik sihir di dinding
        x, y, r = rnd.randint(0, w), rnd.randint(int(h * .27), yh - 160), rnd.randint(int(6 * u), int(20 * u))
        px.ellipse((x - r, y - r, x + r, y + r), fill=mixc(CONFETTI[rnd.randint(0, 5)], wall_b, .78))
    decor(bg, w, h)
    return bg


def _ring(px, cx, cy, r, fill, outline, wd):
    px.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill, outline=outline, width=wd)


def deco_window(bg, px, cx, cy, r, u):
    """Jendela bulat dengan langit malam, bulan sabit & bintang."""
    sky = Image.new("RGB", (int(2 * r), int(2 * r)))
    sd = ImageDraw.Draw(sky)
    for y in range(int(2 * r)):
        sd.line((0, y, 2 * r, y), fill=mixc((44, 40, 110), (110, 70, 170), y / (2 * r)))
    for i, (x_, y_, rr) in enumerate(((.3, .28, 5), (.7, .22, 4), (.55, .6, 5), (.25, .65, 4), (.78, .52, 3), (.42, .42, 3))):
        star(sd, x_ * 2 * r, y_ * 2 * r, rr * u * 1.6, (255, 240, 170), i)
    sd.ellipse((r * .95, r * .22, r * 1.65, r * .92), fill=(255, 236, 160))
    sd.ellipse((r * 1.12, r * .12, r * 1.85, r * .82), fill=mixc((44, 40, 110), (110, 70, 170), .3))
    mask = Image.new("L", sky.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 2 * r, 2 * r), fill=255)
    _ring(px, cx, cy, r + 12 * u, (176, 130, 84), INK, max(3, int(7 * u)))
    bg.paste(sky, (int(cx - r), int(cy - r)), mask)
    px.line((cx - r, cy, cx + r, cy), fill=(176, 130, 84), width=max(3, int(8 * u)))
    px.line((cx, cy - r, cx, cy + r), fill=(176, 130, 84), width=max(3, int(8 * u)))
    px.ellipse((cx - r, cy - r, cx + r, cy + r), outline=INK, width=max(3, int(6 * u)))
    px.rounded_rectangle((cx - r - 26 * u, cy + r + 10 * u, cx + r + 26 * u, cy + r + 32 * u), radius=int(6 * u), fill=(176, 130, 84),
                         outline=INK, width=max(3, int(6 * u)))
    # pot tanaman kecil di ambang jendela
    px.polygon([(cx - r * .62, cy + r + 10 * u), (cx - r * .34, cy + r + 10 * u), (cx - r * .38, cy + r - 26 * u),
                (cx - r * .58, cy + r - 26 * u)], fill=(214, 108, 80), outline=INK)
    for a_ in (-30, 0, 30):
        ex = cx - r * .48 + math.sin(math.radians(a_)) * 30 * u
        ey = cy + r - 26 * u - math.cos(math.radians(a_)) * 34 * u
        px.line((cx - r * .48, cy + r - 26 * u, ex, ey), fill=(70, 150, 90), width=max(3, int(6 * u)))
        px.ellipse((ex - 11 * u, ey - 11 * u, ex + 11 * u, ey + 11 * u), fill=(110, 200, 120), outline=INK, width=max(2, int(3 * u)))


def deco_herbs(px, cx, y0, u):
    """Rangkaian ramuan kering & bawang putih tergantung di paku dinding."""
    px.line((cx - 80 * u, y0, cx + 80 * u, y0), fill=(150, 108, 70), width=max(3, int(8 * u)))
    for k, (dx, ln, kind) in enumerate(((-62, 70, "herb"), (0, 105, "garlic"), (62, 80, "herb"))):
        x = cx + dx * u
        y1 = y0 + ln * u
        px.line((x, y0, x, y1), fill=INK, width=max(2, int(4 * u)))
        if kind == "herb":
            for a_ in (-40, -15, 15, 40, 0):
                ex = x + math.sin(math.radians(a_)) * 34 * u
                ey = y1 + math.cos(math.radians(a_)) * 52 * u
                px.line((x, y1, ex, ey), fill=INK, width=max(2, int(5 * u)))
                px.ellipse((ex - 11 * u, ey - 15 * u, ex + 11 * u, ey + 15 * u), fill=(110, 190, 110), outline=INK, width=max(2, int(3 * u)))
        else:
            for i in range(3):
                gy_ = y1 + i * 44 * u
                px.ellipse((x - 26 * u, gy_, x + 26 * u, gy_ + 46 * u), fill=(250, 244, 226), outline=INK, width=max(2, int(4 * u)))
                px.polygon([(x - 7 * u, gy_ + 2 * u), (x + 7 * u, gy_ + 2 * u), (x, gy_ - 14 * u)], fill=(250, 244, 226), outline=INK)
        px.ellipse((x - 9 * u, y1 - 6 * u, x + 9 * u, y1 + 8 * u), fill=(226, 70, 90), outline=INK, width=max(2, int(3 * u)))


def deco_bat(px, cx, cy, u, s=1.0):
    """Kelelawar imut bergantung terbalik (statis)."""
    k = u * s
    px.line((cx, cy - 70 * k, cx, cy - 18 * k), fill=INK, width=max(2, int(4 * k)))
    col = (84, 64, 128)
    for sg in (-1, 1):  # sayap terlipat
        px.polygon([(cx, cy - 10 * k), (cx + sg * 64 * k, cy - 34 * k), (cx + sg * 50 * k, cy + 10 * k),
                    (cx + sg * 34 * k, cy + 2 * k), (cx + sg * 22 * k, cy + 30 * k)], fill=col, outline=INK)
    px.ellipse((cx - 28 * k, cy - 22 * k, cx + 28 * k, cy + 36 * k), fill=(108, 84, 156), outline=INK, width=max(2, int(4 * k)))
    for sg in (-1, 1):
        px.polygon([(cx + sg * 8 * k, cy + 28 * k), (cx + sg * 24 * k, cy + 34 * k), (cx + sg * 20 * k, cy + 52 * k)], fill=col, outline=INK)
        px.ellipse((cx + sg * 12 * k - 8 * k, cy + 4 * k - 8 * k, cx + sg * 12 * k + 8 * k, cy + 4 * k + 8 * k), fill=(255, 255, 255), outline=INK)
        px.ellipse((cx + sg * 12 * k - 3 * k, cy + 4 * k - 3 * k, cx + sg * 12 * k + 3 * k, cy + 4 * k + 5 * k), fill=INK)
    px.polygon([(cx - 6 * k, cy + 18 * k), (cx - 2 * k, cy + 18 * k), (cx - 4 * k, cy + 25 * k)], fill=(255, 255, 255))
    px.polygon([(cx + 2 * k, cy + 18 * k), (cx + 6 * k, cy + 18 * k), (cx + 4 * k, cy + 25 * k)], fill=(255, 255, 255))


def deco_books(bg, px, cx, gy, u):
    """Tumpukan buku mantra + lilin menyala."""
    cols = ((150, 60, 110), (60, 100, 160), (90, 140, 90))
    y = gy
    for i, (cc, wd, off) in enumerate(zip(cols, (190, 165, 140), (0, 14, -10))):
        h_ = 44 * u
        x0, x1 = cx - wd * u / 2 + off * u, cx + wd * u / 2 + off * u
        px.rounded_rectangle((x0, y - h_, x1, y), radius=int(8 * u), fill=cc, outline=INK, width=max(3, int(5 * u)))
        px.rectangle((x0 + 12 * u, y - h_ + 4 * u, x0 + 20 * u, y - 4 * u), fill=GOLD)
        px.line((x0 + 36 * u, y - h_ / 2, x1 - 14 * u, y - h_ / 2), fill=mixc(cc, (255, 255, 255), .55), width=max(2, int(4 * u)))
        y -= h_
    # lilin
    cxx = cx + 6 * u
    px.rounded_rectangle((cxx - 20 * u, y - 70 * u, cxx + 20 * u, y), radius=int(8 * u), fill=(255, 246, 220), outline=INK, width=max(3, int(5 * u)))
    px.polygon([(cxx - 12 * u, y - 70 * u), (cxx - 4 * u, y - 70 * u), (cxx - 8 * u, y - 46 * u)], fill=(250, 232, 190))
    S = int(220 * u)
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((S * .25, S * .2, S * .75, S * .7), fill=(255, 190, 70, 120))
    glow = glow.filter(ImageFilter.GaussianBlur(26 * u))
    bg.paste(glow, (int(cxx - S / 2), int(y - 118 * u - S / 2 + 40 * u)), glow)
    px.line((cxx, y - 70 * u, cxx, y - 80 * u), fill=INK, width=max(2, int(4 * u)))
    px.polygon([(cxx, y - 118 * u), (cxx + 15 * u, y - 90 * u), (cxx, y - 76 * u), (cxx - 15 * u, y - 90 * u)], fill=(255, 150, 40), outline=INK)
    px.polygon([(cxx, y - 104 * u), (cxx + 7 * u, y - 88 * u), (cxx, y - 80 * u), (cxx - 7 * u, y - 88 * u)], fill=(255, 230, 120))


def deco_cat(px, cx, gy, u):
    """Kucing hitam imut duduk dengan lonceng di kalung."""
    blk, blk2 = (52, 46, 66), (74, 66, 92)
    px.arc((cx + 38 * u, gy - 120 * u, cx + 130 * u, gy - 10 * u), 280, 120, fill=INK, width=max(6, int(24 * u)))  # ekor
    px.arc((cx + 38 * u, gy - 120 * u, cx + 130 * u, gy - 10 * u), 280, 120, fill=blk, width=max(3, int(15 * u)))
    px.ellipse((cx - 64 * u, gy - 120 * u, cx + 64 * u, gy), fill=blk, outline=INK, width=max(3, int(6 * u)))
    px.ellipse((cx - 28 * u, gy - 70 * u, cx + 28 * u, gy - 6 * u), fill=blk2)
    for sg in (-1, 1):
        px.ellipse((cx + sg * 30 * u - 20 * u, gy - 22 * u, cx + sg * 30 * u + 20 * u, gy + 2 * u), fill=blk, outline=INK, width=max(2, int(4 * u)))
    hy = gy - 150 * u
    for sg in (-1, 1):  # telinga
        px.polygon([(cx + sg * 22 * u, hy - 46 * u), (cx + sg * 58 * u, hy - 96 * u), (cx + sg * 62 * u, hy - 22 * u)], fill=blk, outline=INK)
        px.polygon([(cx + sg * 32 * u, hy - 48 * u), (cx + sg * 52 * u, hy - 80 * u), (cx + sg * 54 * u, hy - 36 * u)], fill=(214, 120, 150))
    px.ellipse((cx - 66 * u, hy - 58 * u, cx + 66 * u, hy + 52 * u), fill=blk, outline=INK, width=max(3, int(6 * u)))
    for sg in (-1, 1):
        ex = cx + sg * 26 * u
        px.ellipse((ex - 17 * u, hy - 20 * u, ex + 17 * u, hy + 18 * u), fill=(255, 226, 90), outline=INK, width=max(2, int(3 * u)))
        px.ellipse((ex - 5 * u, hy - 16 * u, ex + 5 * u, hy + 14 * u), fill=INK)
        px.ellipse((ex - 11 * u, hy - 14 * u, ex - 4 * u, hy - 6 * u), fill=(255, 255, 255))
        for k in (-1, 1):
            px.line((cx + sg * 44 * u, hy + 18 * u + k * 6 * u, cx + sg * 96 * u, hy + 12 * u + k * 16 * u), fill=INK, width=max(2, int(3 * u)))
    px.polygon([(cx - 6 * u, hy + 18 * u), (cx + 6 * u, hy + 18 * u), (cx, hy + 27 * u)], fill=(240, 130, 160))
    px.arc((cx - 14 * u, hy + 22 * u, cx, hy + 40 * u), 20, 170, fill=INK, width=max(2, int(3 * u)))
    px.arc((cx, hy + 22 * u, cx + 14 * u, hy + 40 * u), 10, 160, fill=INK, width=max(2, int(3 * u)))
    px.rounded_rectangle((cx - 44 * u, hy + 48 * u, cx + 44 * u, hy + 62 * u), radius=int(6 * u), fill=(226, 70, 90), outline=INK, width=max(2, int(3 * u)))
    px.ellipse((cx - 10 * u, hy + 56 * u, cx + 10 * u, hy + 78 * u), fill=GOLD, outline=INK, width=max(2, int(3 * u)))


def deco_mushrooms(px, cx, gy, u):
    for dx, sz in ((-46, 0.8), (0, 1.1), (48, 0.7)):
        x, k = cx + dx * u, u * sz
        px.rounded_rectangle((x - 17 * k, gy - 60 * k, x + 17 * k, gy), radius=int(8 * k), fill=(250, 240, 220), outline=INK, width=max(2, int(4 * k)))
        px.pieslice((x - 52 * k, gy - 118 * k, x + 52 * k, gy - 6 * k), 180, 360, fill=(226, 70, 90), outline=INK, width=max(2, int(4 * k)))
        for ddx, ddy, rr in ((-24, -70, 8), (10, -88, 9), (26, -62, 7)):
            px.ellipse((x + ddx * k - rr * k, gy + ddy * k - rr * k, x + ddx * k + rr * k, gy + ddy * k + rr * k), fill=(255, 255, 255))
        for sg in (-1, 1):
            px.ellipse((x + sg * 7 * k - 3 * k, gy - 36 * k - 3 * k, x + sg * 7 * k + 3 * k, gy - 36 * k + 4 * k), fill=INK)
        px.arc((x - 5 * k, gy - 34 * k, x + 5 * k, gy - 24 * k), 20, 160, fill=INK, width=max(2, int(2 * k)))


def deco_pumpkin(px, cx, gy, u):
    px.ellipse((cx - 70 * u, gy - 96 * u, cx + 70 * u, gy), fill=(246, 140, 40), outline=INK, width=max(3, int(6 * u)))
    for dx in (-34, 0, 34):
        px.arc((cx + dx * u - 22 * u, gy - 94 * u, cx + dx * u + 22 * u, gy - 2 * u), 100 if dx else 90, 260 if dx else 270,
               fill=(214, 108, 20), width=max(2, int(4 * u)))
    px.rounded_rectangle((cx - 9 * u, gy - 118 * u, cx + 11 * u, gy - 90 * u), radius=int(5 * u), fill=(90, 140, 70), outline=INK, width=max(2, int(4 * u)))
    for sg in (-1, 1):
        px.polygon([(cx + sg * 30 * u, gy - 62 * u), (cx + sg * 12 * u, gy - 62 * u), (cx + sg * 21 * u, gy - 80 * u)], fill=(255, 226, 120), outline=INK)
    px.pieslice((cx - 28 * u, gy - 62 * u, cx + 28 * u, gy - 14 * u), 0, 180, fill=(255, 226, 120), outline=INK, width=max(2, int(3 * u)))


def decor(bg, w, h):
    """Isi ruang lab penyihir (semua statis, digambar di latar)."""
    u = w / 1080
    px = ImageDraw.Draw(bg)
    yh = int(h * HORIZON)
    deco_window(bg, px, w * 0.15, h * 0.425, 84 * u, u)
    px = ImageDraw.Draw(bg)
    deco_herbs(px, w * 0.335, h * 0.348, u)
    deco_bat(px, w * 0.905, h * 0.292, u, 1.0)
    deco_bat(px, w * 0.775, h * 0.318, u, 0.72)
    # foreground (lebih dekat kamera: lebih besar)
    deco_books(bg, px, w * 0.12, h * 0.895, u * 1.0)
    deco_mushrooms(px, w * 0.30, h * 0.895, u * 1.0)
    deco_pumpkin(px, w * 0.67, h * 0.895, u * 1.0)
    deco_cat(px, w * 0.88, h * 0.90, u * 1.0)


def add_shadow(img, cx, cy, rx, ry, alpha=90):
    """Bayangan kontak lembut di lantai."""
    S = (int(rx * 2.6), int(ry * 4.0))
    layer = Image.new("RGBA", S, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse((S[0] / 2 - rx, S[1] / 2 - ry, S[0] / 2 + rx, S[1] / 2 + ry), fill=(40, 20, 50, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(max(2, ry * 0.45)))
    img.paste(layer, (int(cx - S[0] / 2), int(cy - S[1] / 2)), layer)


def volume(img, pts, hi=70, lo=80, light=(-0.45, -0.55)):
    """Pencahayaan volume: sorot terang di sisi cahaya, gelap di sisi sebaliknya (dipotong bentuk objek)."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y0, x1, y1 = int(min(xs)) - 2, int(min(ys)) - 2, int(max(xs)) + 2, int(max(ys)) + 2
    w_, h_ = x1 - x0, y1 - y0
    if w_ < 8 or h_ < 8:
        return
    mask = Image.new("L", (w_, h_), 0)
    ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in pts], fill=255)
    cx, cy = w_ / 2 + light[0] * w_ * 0.55, h_ / 2 + light[1] * h_ * 0.55
    dark = Image.new("L", (w_, h_), lo)
    ImageDraw.Draw(dark).ellipse((cx - w_ * .75, cy - h_ * .75, cx + w_ * .75, cy + h_ * .75), fill=0)
    dark = dark.filter(ImageFilter.GaussianBlur(max(4, min(w_, h_) * 0.18)))
    light_l = Image.new("L", (w_, h_), 0)
    ImageDraw.Draw(light_l).ellipse((cx - w_ * .28, cy - h_ * .22, cx + w_ * .12, cy + h_ * .08), fill=hi)
    light_l = light_l.filter(ImageFilter.GaussianBlur(max(4, min(w_, h_) * 0.12)))
    dk = Image.new("RGBA", (w_, h_), (30, 14, 60, 255))
    dk.putalpha(ImageChops.multiply(dark, mask))
    lt_ = Image.new("RGBA", (w_, h_), (255, 255, 255, 255))
    lt_.putalpha(ImageChops.multiply(light_l, mask))
    img.paste(dk, (x0, y0), dk)
    img.paste(lt_, (x0, y0), lt_)


# ------------------------------------------------------------------ slime
def slime_body(d, cx, gy, u, q, mood, t, hat_col, look=0.0, img=None):
    """Slime bayi-penyihir: tubuh bulat lonjong berlendir, mata besar berkilau, pipi merona, topi kecil miring."""
    Wb = 268 * u * (1 + q)
    Hb = 205 * u * (1 - q * 0.9)
    cyb = gy - Hb * 0.5
    pts = []
    for k in range(84):
        a = k / 84 * 2 * math.pi
        ca, sa = math.cos(a), math.sin(a)
        x = cx + Wb / 2 * math.copysign(abs(ca) ** (2 / 2.5), ca)
        if sa < 0:
            y = cyb - Hb * 0.5 * (abs(sa) ** 0.9)
        else:  # dasar rata dengan tepi lendir yang bergelombang
            y = cyb + Hb * 0.5 * (abs(sa) ** (2 / 6)) + 5 * u * (abs(sa) ** 3) * math.sin(ca * 8 + 0.6)
        pts.append((x, y))
    d.polygon(pts, fill=SLIME_COL)
    belly = mixc(SLIME_COL, (255, 255, 255), .30)
    d.ellipse((cx - Wb * 0.30, cyb - Hb * 0.02, cx + Wb * 0.30, cyb + Hb * 0.44), fill=belly)
    if img is not None:
        volume(img, pts, hi=95, lo=95)
    for bx_, by_, br in ((-.30, .22, .05), (.34, .12, .035), (.22, .34, .03)):  # gelembung di dalam lendir
        d.ellipse((cx + bx_ * Wb - br * Wb, cyb + by_ * Hb - br * Wb, cx + bx_ * Wb + br * Wb, cyb + by_ * Hb + br * Wb),
                  outline=mixc(SLIME_COL, (255, 255, 255), .75), width=max(2, int(4 * u)))
    d.line(pts + [pts[0]], fill=INK, width=max(3, int(8 * u)), joint="curve")
    d.ellipse((cx - Wb * 0.36, cyb - Hb * 0.40, cx - Wb * 0.18, cyb - Hb * 0.24), fill=(235, 255, 246))
    d.ellipse((cx - Wb * 0.14, cyb - Hb * 0.42, cx - Wb * 0.09, cyb - Hb * 0.37), fill=(235, 255, 246))
    top = cyb - Hb * 0.5
    # topi penyihir kecil, miring & lemas (imut)
    hb_y = top + 38 * u
    hcx = cx - 14 * u
    hw = Wb * 0.37
    sway = math.sin(t * 2.4) * 7 * u
    mid = (hcx + 6 * u, hb_y - 100 * u * (1 - q * .4))
    tip = (hcx + 78 * u + sway, hb_y - 148 * u * (1 - q * .3))
    hat = [(hcx - hw * 0.8, hb_y), (mid[0] - hw * 0.30, mid[1]), tip, (mid[0] + hw * 0.34, mid[1] + 12 * u), (hcx + hw * 0.8, hb_y)]
    d.polygon(hat, fill=(124, 88, 204))
    d.polygon([tip, (mid[0] + hw * 0.34, mid[1] + 12 * u), (hcx + hw * 0.8, hb_y), (hcx + hw * 0.05, hb_y)], fill=(96, 66, 172))
    d.line(hat, fill=INK, width=max(3, int(7 * u)), joint="curve")
    d.polygon([(hcx - hw * 0.8, hb_y), (hcx + hw * 0.8, hb_y), (hcx + hw * 0.72, hb_y - 26 * u), (hcx - hw * 0.72, hb_y - 26 * u)],
              fill=hat_col)
    d.line([(hcx - hw * 0.72, hb_y - 26 * u), (hcx + hw * 0.72, hb_y - 26 * u)], fill=INK, width=max(2, int(4 * u)))
    star(d, hcx + 2 * u, hb_y - 74 * u, 19 * u, GOLD, 0.3)
    d.ellipse((hcx - hw * 1.15, hb_y - 15 * u, hcx + hw * 1.15, hb_y + 21 * u), fill=(124, 88, 204), outline=INK,
              width=max(3, int(7 * u)))
    d.ellipse((tip[0] - 12 * u, tip[1] - 12 * u, tip[0] + 12 * u, tip[1] + 12 * u), fill=GOLD, outline=INK,
              width=max(2, int(4 * u)))
    # wajah bayi: mata besar berkilau di bawah, pipi merona, mulut mungil
    ey = cyb + Hb * 0.08
    for s_ in (-1, 1):
        ex = cx + s_ * Wb * 0.19 + look * 9 * u
        if (t % 3.3) < 0.12 or mood == "happy":
            d.arc((ex - 24 * u, ey - 16 * u, ex + 24 * u, ey + 24 * u), 200, 340, fill=INK, width=max(3, int(6 * u)))
        else:
            rw = 25 * u * (1.12 if mood == "o" else 1)
            rh = 31 * u * (1.12 if mood == "o" else 1)
            d.ellipse((ex - rw, ey - rh, ex + rw, ey + rh), fill=INK)
            d.ellipse((ex - rw * .05, ey - rh * .78, ex + rw * .70, ey - rh * .08), fill=(255, 255, 255))
            d.ellipse((ex - rw * .62, ey + rh * .22, ex - rw * .22, ey + rh * .58), fill=(255, 255, 255))
            star(d, ex + rw * .45, ey + rh * .38, rw * .22, (255, 255, 255), 0.0)
        d.ellipse((ex - s_ * 34 * u - 21 * u, ey + 24 * u, ex - s_ * 34 * u + 21 * u, ey + 48 * u), fill=(255, 140, 165))
    my, mx = ey + 30 * u, cx + look * 9 * u
    if mood in ("grin", "happy"):
        d.pieslice((mx - 22 * u, my - 12 * u, mx + 22 * u, my + 30 * u), 0, 180, fill=INK)
        d.pieslice((mx - 11 * u, my + 6 * u, mx + 11 * u, my + 30 * u), 0, 180, fill=(235, 90, 110))
    elif mood == "o":
        d.ellipse((mx - 9 * u, my - 2 * u, mx + 9 * u, my + 18 * u), fill=INK)
    elif mood == "focus":
        d.line((mx - 12 * u, my + 4 * u, mx + 12 * u, my + 4 * u), fill=INK, width=max(3, int(5 * u)))
    else:  # senyum kecil bentuk "w"
        d.arc((mx - 19 * u, my - 8 * u, mx, my + 12 * u), 20, 170, fill=INK, width=max(3, int(5 * u)))
        d.arc((mx, my - 8 * u, mx + 19 * u, my + 12 * u), 10, 160, fill=INK, width=max(3, int(5 * u)))
    return cyb, top, Wb


def draw_wand(d, base, target, u, t, glow):
    ang = math.atan2(target[1] - base[1], target[0] - base[0])
    L = 150 * u
    tip = (base[0] + math.cos(ang) * L, base[1] + math.sin(ang) * L)
    d.line([base, tip], fill=INK, width=max(4, int(14 * u)))
    d.line([base, tip], fill=(150, 110, 70), width=max(2, int(8 * u)))
    r = 16 * u
    d.ellipse((base[0] - r * 1.3, base[1] - r * 1.3, base[0] + r * 1.3, base[1] + r * 1.3), fill=SLIME_COL, outline=INK,
              width=max(3, int(6 * u)))
    star(d, tip[0], tip[1], (26 + 12 * glow * (0.6 + 0.4 * math.sin(t * 12))) * u, GOLD, t * 2)
    d.ellipse((tip[0] - 8 * u, tip[1] - 8 * u, tip[0] + 8 * u, tip[1] + 8 * u), fill=(255, 255, 255))
    return tip


def beam(d, a, b, t, u, n=8):
    cols = ((255, 214, 80), (255, 140, 210), (140, 220, 255))
    for i in range(n):
        p = (i / n + t * 1.3) % 1.0
        x = lerp(a[0], b[0], p) + math.sin(p * 9 + t * 5) * 16 * u
        y = lerp(a[1], b[1], p) + math.cos(p * 7 + t * 4) * 16 * u
        star(d, x, y, (7 + 9 * math.sin(math.pi * p)) * u, cols[i % 3], p * 6)


def draw_orb(img, cx, cy, r, col, t, strength=1.0):
    """Bola warna bersinar yang berputar (cincin bintang mengorbit)."""
    if r < 4:
        return
    S = int(r * 5)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for k in range(6, 0, -1):
        rr = r * (1.0 + k * 0.2)
        ld.ellipse((S / 2 - rr, S / 2 - rr, S / 2 + rr, S / 2 + rr), fill=col + (int(46 * strength),))
    layer = layer.filter(ImageFilter.GaussianBlur(max(2, r * 0.3)))
    img.paste(layer, (int(cx - S / 2), int(cy - S / 2)), layer)
    d = ImageDraw.Draw(img)
    # cincin belakang
    for i in range(10):
        a = t * 2.6 + i * 0.628
        if math.sin(a) < 0:
            star(d, cx + math.cos(a) * r * 1.75, cy + math.sin(a) * r * 0.5, r * 0.13, GOLD, a)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col, outline=INK, width=max(3, int(r * 0.07)))
    d.ellipse((cx - r * 0.62, cy - r * 0.7, cx - r * 0.18, cy - r * 0.38), fill=mixc(col, (255, 255, 255), .65))
    for i in range(3):  # pusaran putih yang berputar di bola
        a0 = math.degrees(t * 3 + i * 2.1)
        d.arc((cx - r * .65, cy - r * .65, cx + r * .65, cy + r * .65), a0, a0 + 55, fill=mixc(col, (255, 255, 255), .55),
              width=max(2, int(r * .07)))
    for i in range(10):  # cincin depan
        a = t * 2.6 + i * 0.628
        if math.sin(a) >= 0:
            star(d, cx + math.cos(a) * r * 1.75, cy + math.sin(a) * r * 0.5, r * 0.15, GOLD, a)
    for i in range(5):  # percikan
        a = t * 1.5 + i * 1.256
        star(d, cx + math.cos(a) * r * 1.3, cy - r * 1.1 + math.sin(a * 2) * r * .3, r * .1 * (0.6 + 0.4 * math.sin(t * 6 + i)),
              (255, 255, 255), a)


# ------------------------------------------------------------------ botol kaca, rak, kendi
BOTTLE_H = 178  # tinggi botol (satuan lokal)


def _bpts(pts, anchor, theta, s):
    out = []
    for x, y in pts:
        rx, ry = rot(x * s, y * s, theta)
        out.append((anchor[0] + rx, anchor[1] + ry))
    return out


def bottle_lip(anchor, theta, s):
    rx, ry = rot(0, -108 * s, theta)
    return anchor[0] + rx, anchor[1] + ry


def draw_bottle(d, anchor, theta, s, col, fill):
    """Botol kaca. anchor = pusat badan. fill 0..1 isi cairan."""
    body = [(-38, 52), (38, 52), (38, -52), (15, -76), (15, -100), (-15, -100), (-15, -76), (-38, -52)]
    glass = _bpts(body, anchor, theta, s)
    d.polygon(glass, fill=(232, 244, 250))
    if fill > 0.02:
        top = 52 - fill * 104
        liq = [(-38, 52), (38, 52), (38, top), (-38, top)]
        d.polygon(_bpts(liq, anchor, theta, s), fill=col)
        d.polygon(_bpts([(-38, top), (38, top), (38, top + 7), (-38, top + 7)], anchor, theta, s), fill=mixc(col, (255, 255, 255), .3))
    d.line(glass + [glass[0]], fill=INK, width=max(3, int(6 * s)), joint="curve")
    hl = _bpts([(-27, 38), (-27, -40)], anchor, theta, s)
    d.line(hl, fill=(255, 255, 255), width=max(3, int(7 * s)))
    lab = _bpts([(-38, 6), (38, 6), (38, 30), (-38, 30)], anchor, theta, s)
    d.polygon(lab, fill=(255, 251, 240))
    d.line(lab + [lab[0]], fill=INK, width=max(2, int(3 * s)))
    lip = _bpts([(-19, -100), (19, -100), (19, -108), (-19, -108)], anchor, theta, s)
    d.polygon(lip, fill=(232, 244, 250), outline=INK)


def draw_cork(d, center, ang, s):
    """Tutup botol gabus (bisa melayang & miring)."""
    pts = []
    for x, y in ((-15, -10), (15, -10), (13, 10), (-13, 10)):
        rx, ry = rot(x * s, y * s, ang)
        pts.append((center[0] + rx, center[1] + ry))
    d.polygon(pts, fill=(190, 140, 90), outline=INK)
    d.line([pts[0], pts[1]], fill=(222, 178, 126), width=max(2, int(4 * s)))


SHELF_DX, SHELF_DY = -34, -18  # kedalaman rak (sisi belakang bergeser ke arah titik hilang)


def draw_shelf(d, x0, x1, ys, gy, u, tiers_names):
    """Rak kayu 3D: tampak sisi kiri + permukaan atas + papan berkedalaman. ys = y papan (atas ke bawah)."""
    top = ys[0] - 215 * u
    dx, dy = SHELF_DX * u, SHELF_DY * u
    wd, wd2, wd3 = (214, 172, 120), (170, 126, 82), (236, 200, 150)
    lw = max(3, int(6 * u))
    # panel belakang + sisi kiri + atas
    d.rectangle((x0 + dx, top + dy, x1 + dx, gy + dy), fill=(188, 142, 96), outline=INK, width=lw)
    d.polygon([(x0, top), (x0 + dx, top + dy), (x0 + dx, gy + dy), (x0, gy)], fill=wd2, outline=INK)
    d.polygon([(x0, top), (x0 + dx, top + dy), (x1 + dx, top + dy), (x1, top)], fill=wd3, outline=INK)
    d.line([(x0, top), (x0 + dx, top + dy), (x0 + dx, gy + dy), (x0, gy)], fill=INK, width=lw)
    # papan: permukaan atas (berkedalaman) + tepi depan
    for y in ys:
        d.polygon([(x0, y), (x0 + dx, y + dy), (x1 + dx, y + dy), (x1, y)], fill=(224, 186, 134), outline=INK)
        d.rounded_rectangle((x0 - 6 * u, y, x1 + 6 * u, y + 24 * u), radius=int(6 * u), fill=(176, 130, 84), outline=INK, width=lw)
    # rangka depan (tiang kiri-kanan + balok atas)
    for xa, xb in ((x0 - 6 * u, x0 + 14 * u), (x1 - 14 * u, x1 + 6 * u)):
        d.rectangle((xa, top, xb, gy), fill=wd, outline=INK, width=lw)
    d.rectangle((x0 - 6 * u, top, x1 + 6 * u, top + 16 * u), fill=wd, outline=INK, width=lw)


def cauldron_surface(level, u):
    """Offset vertikal permukaan cairan (makin penuh makin naik ke bibir kuali)."""
    lv = min(level, 0.9) / 0.9
    return (1 - lv) * 22 * u


def draw_cauldron(d, img, jx, gy, u, liquid, level, stick, t, swirl):
    """Kuali penyihir (tanpa gagang): badan besi bulat, 3 kaki, cairan bergelembung, sendok kayu bersandar."""
    rim_y = gy - CAU_RIM * u
    rxo, ryo = CAU_RXO * u, CAU_RYO * u
    iron, iron_hi = (62, 64, 88), (112, 116, 148)
    # aura sihir di atas kuali
    if level > 0.02:
        S = int(520 * u)
        layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(layer).ellipse((S * .18, S * .32, S * .82, S * .78), fill=liquid + (int(110 * min(1, level / 0.5)),))
        layer = layer.filter(ImageFilter.GaussianBlur(40 * u))
        img.paste(layer, (int(jx - S / 2), int(rim_y - S * .52)), layer)
        d = ImageDraw.Draw(img)
    # kaki
    for dx in (-100, 100):
        d.rounded_rectangle((jx + dx * u - 20 * u, gy - 55 * u, jx + dx * u + 20 * u, gy), radius=int(10 * u), fill=iron,
                            outline=INK, width=max(3, int(6 * u)))
    # badan
    pts_l, pts_r = [], []
    y0, y1 = rim_y, gy - 30 * u
    for k in range(21):
        sq = k / 20
        hw = ((1 - sq) ** 2 * 140 + 2 * sq * (1 - sq) * 215 + sq ** 2 * 100) * u
        y = y0 + sq * (y1 - y0)
        pts_l.append((jx - hw, y))
        pts_r.append((jx + hw, y))
    body = pts_l + pts_r[::-1]
    d.polygon(body, fill=iron)
    volume(img, body, hi=85, lo=100)
    d = ImageDraw.Draw(img)
    d.ellipse((jx - 100 * u, y1 - 22 * u, jx + 100 * u, y1 + 22 * u), fill=iron)
    d.line(pts_l + [(jx - 100 * u, y1 + 8 * u), (jx + 100 * u, y1 + 8 * u)] + pts_r[::-1], fill=INK, width=max(4, int(9 * u)),
           joint="curve")
    hl = [(jx - 0.7 * ((1 - sq) ** 2 * 140 + 2 * sq * (1 - sq) * 215 + sq ** 2 * 100) * u, y0 + 40 * u + sq * 150 * u)
          for sq in (0.0, 0.25, 0.5, 0.75, 1.0)]
    d.line(hl, fill=iron_hi, width=max(4, int(12 * u)), joint="curve")
    for rx_, ry_ in ((-95, -140), (0, -118), (95, -140)):  # paku keling
        d.ellipse((jx + rx_ * u - 7 * u, gy + ry_ * u - 7 * u, jx + rx_ * u + 7 * u, gy + ry_ * u + 7 * u), fill=iron_hi,
                  outline=INK, width=max(2, int(3 * u)))
    # bibir + mulut
    d.ellipse((jx - 150 * u, rim_y - 36 * u, jx + 150 * u, rim_y + 36 * u), fill=(86, 88, 116), outline=INK, width=max(4, int(8 * u)))
    d.ellipse((jx - rxo, rim_y - ryo, jx + rxo, rim_y + ryo), fill=(26, 22, 38), outline=INK, width=max(3, int(5 * u)))
    oy = cauldron_surface(level, u)
    if level > 0.01:
        bw, bh = int(2 * rxo) + 4, int(2 * ryo) + 4
        layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.ellipse((2, 2 + oy, bw - 2, bh - 2 + oy), fill=liquid + (255,))
        ld.ellipse((bw * .22, 2 + oy + bh * .18, bw * .78, 2 + oy + bh * .5), fill=mixc(liquid, (255, 255, 255), .25) + (255,))
        mask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(mask).ellipse((2, 2, bw - 2, bh - 2), fill=255)
        layer.putalpha(ImageChops.multiply(layer.split()[3], mask))
        img.paste(layer, (int(jx - rxo - 2), int(rim_y - ryo - 2)), layer)
        d = ImageDraw.Draw(img)
        if swirl > 0.05:
            for i in range(3):
                a0 = math.degrees(t * 7 + i * 2.1)
                d.arc((jx - rxo * .8, rim_y - ryo * .6 + oy, jx + rxo * .8, rim_y + ryo * .6 + oy), a0, a0 + 70,
                      fill=mixc(liquid, (255, 255, 255), .6), width=max(2, int(5 * u)))
        for i in range(7):  # gelembung naik
            p = (t * 0.55 + i * 0.143) % 1.0
            bx_ = jx + (((i * 37) % 100) - 50) / 50 * rxo * 0.7
            by_ = rim_y + oy - p * 85 * u
            br = (6 + 7 * (1 - p)) * u
            d.ellipse((bx_ - br, by_ - br, bx_ + br, by_ + br), outline=mixc(liquid, (255, 255, 255), .55), width=max(2, int(3 * u)))
    # sendok kayu: bagian kering di udara, bagian basah menembus permukaan & hilang di dalam cairan
    if stick:
        T, B = stick
        ys_ = rim_y + oy
        wet = B[1] > ys_ + 1 and T[1] < ys_
        if wet:
            sf = (ys_ - T[1]) / (B[1] - T[1])
            E = (T[0] + (B[0] - T[0]) * sf, ys_)
        else:
            E = B
        d.line([T, E], fill=INK, width=max(4, int(17 * u)))
        d.line([T, E], fill=WOOD, width=max(2, int(11 * u)))
        if wet:
            bw, bh = int(2 * rxo) + 4, int(2 * ryo) + 4
            ox, oy0 = jx - rxo - 2, rim_y - ryo - 2
            layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            wc = mixc(WOOD, liquid, .55)
            ImageDraw.Draw(layer).line([(E[0] - ox, E[1] - oy0), (B[0] - ox, B[1] - oy0)], fill=wc + (255,), width=max(4, int(15 * u)))
            mask = Image.new("L", (bw, bh), 0)
            ImageDraw.Draw(mask).ellipse((2, 2, bw - 2, bh - 2), fill=255)
            layer.putalpha(ImageChops.multiply(layer.split()[3], mask))
            img.paste(layer, (int(ox), int(oy0)), layer)
            d = ImageDraw.Draw(img)
            rr = (30 + 8 * math.sin(t * 6)) * u
            for k_, a_ in ((1.0, .8), (1.7, .45)):
                d.ellipse((E[0] - rr * k_, E[1] - rr * k_ * .26, E[0] + rr * k_, E[1] + rr * k_ * .26),
                          outline=mixc(liquid, (255, 255, 255), a_), width=max(2, int(3 * u)))
        else:
            d.ellipse((E[0] - 17 * u, E[1] - 12 * u, E[0] + 17 * u, E[1] + 12 * u), fill=WOOD, outline=INK, width=max(2, int(4 * u)))
    # bibir depan menutupi ujung sendok
    d.arc((jx - 150 * u, rim_y - 36 * u, jx + 150 * u, rim_y + 36 * u), 5, 175, fill=(86, 88, 116), width=max(6, int(16 * u)))
    d.arc((jx - 150 * u, rim_y - 36 * u, jx + 150 * u, rim_y + 36 * u), 5, 175, fill=INK, width=max(3, int(5 * u)))
    return rim_y + oy


# ------------------------------------------------------------------ timeline
def timeline(c):
    segs, t = [("intro", None, 0.0, T_INTRO)], T_INTRO
    for k in c["paint_keys"]:
        segs.append(("ing", k, t, T_ING))
        t += T_ING
    for nm, d_ in (("stir", T_STIR), ("reveal", T_REVEAL), ("cta", T_CTA)):
        segs.append((nm, None, t, d_))
        t += d_
    return segs, t


# ------------------------------------------------------------------ frame
def frame(t, c, segs, total, bg, w, h):
    u = w / 1080
    us = u * 1.25          # skala slime
    sb = u * 0.94 * (1.2 if len(c['paint_keys']) <= 4 else 0.95)  # skala botol (di rak)
    gy = int(h * GYF)
    gy_s, u_s = gy - 70 * u, u * 0.94      # rak: agak di belakang (lebih jauh)
    gy_c, u_c = gy + 16 * u, u * 1.0      # kuali: agak di depan (lebih dekat)
    img = bg.copy()
    d = ImageDraw.Draw(img)
    final = tuple(c["rgb"])
    keys = list(c["paint_keys"])
    n_k = len(keys)

    cx_s = w * 0.5          # slime di tengah
    jx = w * 0.19           # kendi di kiri
    sh0, sh1 = w * 0.70, w * 0.985  # rak di kanan
    board = [gy_s - 570 * u_s, gy_s - 300 * u_s]  # y papan atas, bawah
    per = math.ceil(n_k / 2)

    def slot(j):
        tier = 0 if j < per else 1
        idx = j if tier == 0 else j - per
        cnt = per if tier == 0 else n_k - per
        span = sh1 - sh0 - 60 * u
        gap = min(112 * u, span / max(cnt, 1))
        x = (sh0 + sh1) / 2 + (idx - (cnt - 1) / 2) * gap
        return (x, board[tier] - 52 * sb - 8 * u_s), board[tier]

    cur = segs[-1]
    for s_ in segs:
        if s_[2] <= t < s_[2] + s_[3]:
            cur = s_
            break
    kind, key, t0, dur = cur
    lt = t - t0

    # posisi kuali + sendok kayu (bersandar di dalam kuali)
    rim_y = gy_c - CAU_RIM * u_c
    bot_rest = (jx + 26 * u_c, rim_y + 70 * u_c)
    top_rest = (jx - 115 * u_c, rim_y - 280 * u_c)
    stick = (top_rest, bot_rest)
    stir_amt = 0.0

    def bfill(kk):  # isi botol: penuh, lalu berkurang sebanding jumlah yang dituang
        for s_ in segs:
            if s_[0] == "ing" and s_[1] == kk:
                after = BOTTLE_FULL * (1 - 0.85 * c["paint"][kk] / 100)
                return lerp(BOTTLE_FULL, after, clamp((t - (s_[2] + 2.4)) / 1.3))
        return BOTTLE_FULL

    # isi kuali
    acc_w, acc_col, level, pouring = 0.0, [0.0, 0.0, 0.0], 0.0, None
    for s_ in segs:
        if s_[0] != "ing":
            continue
        share = c["paint"][s_[1]]
        prog = clamp((t - (s_[2] + 2.4)) / 1.3)
        if prog > 0:
            acc_w += share * prog
            for i in range(3):
                acc_col[i] += PAINT[s_[1]][i] * share * prog
            level += share / 100 * 0.85 * prog
            if 0 < prog < 1:
                pouring = (s_[1], prog)
    liquid = tuple(int(v / acc_w) for v in acc_col) if acc_w > 0 else (240, 240, 240)
    stirred = 0.0
    if kind == "stir":
        stirred = ease_io((lt - 0.8) / 2.2)
    elif kind in ("reveal", "cta"):
        stirred = 1.0
    liquid = mixc(liquid, final, stirred)

    # ------------------------------------------------------------ pose slime / sihir
    q = 0.05 * math.sin(t * 4)
    mood, jump, scale_in = "smile", 0.0, 1.0
    target, glow = None, 0.0
    bottle = None       # (anchor, theta, key, fill)
    held = None
    orb = None          # (cx, cy, r, col, strength)
    orb_y = gy - 800 * u

    if kind == "intro":
        scale_in = ease_out_back((t - 0.1) / 0.7)
        mood = "grin" if t > 0.8 else "smile"
        so = ease_out_back((t - 0.9) / 0.7)
        fade = 1 - ease_io((t - 2.8) / 0.5)
        r_ = 78 * u * clamp(so, 0, 1.15) * (0.4 + 0.6 * fade)
        orb = (cx_s, orb_y - 30 * u * (1 - fade), r_, final, fade)
        if t > 1.5:
            target = (cx_s, orb_y)
            glow = fade
        else:
            target = (cx_s + 200 * u, gy - 560 * u)
    elif kind == "ing":
        i = keys.index(key)
        H, _ = slot(i)
        lip_t = (jx - 6 * u, rim_y - 75 * u)
        lo = rot(0, -108 * sb, -105)
        P = (lip_t[0] - lo[0], lip_t[1] - lo[1])
        theta = 0.0
        arc = 300 * u

        def fly(k, a_, b_):
            return (lerp(a_[0], b_[0], k), lerp(a_[1], b_[1], k) - math.sin(math.pi * k) * arc)

        Hl = (H[0], H[1] - 34 * u)
        if lt < 0.7:
            k = ease_io(lt / 0.7)
            pos, glow, mood = (H[0], lerp(H[1], Hl[1], k)), k, "grin"
        elif lt < 1.9:
            k = ease_io((lt - 0.7) / 1.2)
            pos, theta, glow = fly(k, Hl, P), -10 * math.sin(math.pi * k), 1.0
        elif lt < 2.4:
            k = ease_io((lt - 1.9) / 0.5)
            pos, theta, glow = P, -105 * k, 1.0
        elif lt < 3.7:
            pos, theta, glow, mood = P, -105, 1.0, "o"
        elif lt < 4.1:
            k = ease_io((lt - 3.7) / 0.4)
            pos, theta, glow = P, -105 * (1 - k), 1.0
        elif lt < 5.3:
            k = ease_io((lt - 4.1) / 1.2)
            pos, theta, glow = fly(k, P, Hl), -10 * math.sin(math.pi * k), 1.0
        else:
            k = ease_io((lt - 5.3) / 0.3)
            pos, glow = (H[0], lerp(Hl[1], H[1], k)), 1 - k
        pos = (pos[0], pos[1] + math.sin(t * 5) * 4 * u)
        # tutup botol: terbuka & melayang selama botol dipakai, lalu kembali menutup di rak
        cl_c = (pos[0] + rot(0, -118 * sb, theta)[0], pos[1] + rot(0, -118 * sb, theta)[1])
        lp = bottle_lip(pos, theta, sb)
        fl_c = (lp[0] + 14 * sb, lp[1] - 100 * sb + math.sin(t * 4) * 6 * u)
        fl_a = math.sin(t * 3) * 20
        if lt < 0.9:
            cork = (cl_c, theta)
        elif lt < 1.3:
            k = ease_io((lt - 0.9) / 0.4)
            cork = ((lerp(cl_c[0], fl_c[0], k), lerp(cl_c[1], fl_c[1], k)), lerp(theta, fl_a, k))
        elif lt < 5.2:
            cork = (fl_c, fl_a)
        else:
            k = ease_io((lt - 5.2) / 0.4)
            cork = ((lerp(fl_c[0], cl_c[0], k), lerp(fl_c[1], cl_c[1], k)), lerp(fl_a, theta, k))
        bottle = (pos, theta, key, bfill(key), cork)
        held = key
        target = (pos[0], pos[1] - 20 * sb)
        if 0.7 <= lt < 1.9 or 4.1 <= lt < 5.3:
            q += 0.04 * math.sin(lt * 9)
    elif kind == "stir":
        lift = ease_io(lt / 0.8) * (1 - ease_io((lt - 3.2) / 0.6))
        ang = lt * 9.5
        k_in = ease_io((lt - 0.8) / 0.4) * (1 - ease_io((lt - 3.0) / 0.4))
        bot_st = (jx + math.cos(ang) * 62 * u_c, rim_y + 70 * u_c + math.sin(ang) * 18 * u_c)
        bot = (lerp(bot_rest[0], bot_st[0], k_in), lerp(bot_rest[1], bot_st[1], k_in) - 130 * u_c * lift * (1 - k_in))
        stick = ((top_rest[0] - (bot[0] - bot_rest[0]) * 2.2, top_rest[1] - (bot[1] - bot_rest[1]) * 2.2), bot)
        stir_amt = k_in
        target = (lerp(stick[0][0], stick[1][0], 0.2), lerp(stick[0][1], stick[1][1], 0.2))
        glow, mood = clamp(lift), "focus"
    elif kind == "reveal":
        jump = abs(math.sin(lt * 6.5)) * 150 * u * (1 if lt > 0.3 else lt / 0.3)
        q += 0.1 * (1 - abs(math.sin(lt * 6.5)))
        mood, glow = "happy", 1.0
        so = ease_out_back(lt / 0.8)
        orb = (cx_s, orb_y, 84 * u * clamp(so, 0, 1.15), final, 1.0)
        target = (cx_s, orb_y)
    elif kind == "cta":
        jump = abs(math.sin(lt * 5)) * 30 * u
        mood = "grin"
        target = (cx_s + 200 * u, gy - 560 * u + math.sin(lt * 8) * 30 * u)

    # ------------------------------------------------------------ bintang langit, judul, rumus
    rnd_s = random.Random(21)
    for i in range(16):
        x_, y_ = rnd_s.random() * w, h * (0.33 + 0.12 * rnd_s.random())
        r_ = (8 + 8 * rnd_s.random()) * u * (0.6 + 0.4 * math.sin(t * 3 + i))
        star(d, x_, y_, r_, mixc(GOLD, (255, 247, 230), 0.45), i)

    title = f"How to Make {c['label'].upper()}" if kind != "cta" else "Did you like it?"
    ts = ease_out_back((t - 0.2) / 0.5)
    stext(d, (w / 2, h * 0.075), title, 70 * u * clamp(ts, 0, 1.1), stroke=7 * u)
    stext(d, (w / 2, h * 0.118), "magic color mixing", 38 * u, fill=(120, 96, 110))
    items = []
    for s_ in segs:
        if s_[0] == "ing" and t >= s_[2] + 0.7:
            items.append((s_[1], clamp((t - s_[2] - 0.7) / 0.35)))
    if items:
        f = _font(44 * u)
        widths = [f.getlength(f"{c['paint'][k]}% {NAMES[k]}") + 46 * u for k, _ in items]
        plus = 54 * u
        tot = sum(widths) + plus * (len(items) - 1)
        x = w / 2 - tot / 2
        yy = h * 0.19
        for idx, ((k, a), wd) in enumerate(zip(items, widths)):
            chip(d, x + wd / 2, yy + (1 - ease_out_back(a)) * 40 * u, f"{c['paint'][k]}% {NAMES[k]}", PAINT[k], u)
            x += wd
            if idx < len(items) - 1:
                stext(d, (x + plus / 2, yy), "+", 56 * u, fill=INK)
                x += plus
    if kind in ("reveal", "cta"):
        a = ease_out_back(lt / 0.5) if kind == "reveal" else 1.0
        stext(d, (w / 2, h * 0.265), f"= {c['label'].upper()}", 78 * u * clamp(a, 0, 1.15), fill=final if lum(final) < 215 else INK)
        if kind == "reveal":
            stext(d, (w / 2, h * 0.305), c["hex"], 40 * u, fill=(120, 96, 110))

    # ------------------------------------------------------------ rak + botol (kanan)
    add_shadow(img, (sh0 + sh1) / 2 - 10 * u, gy_s + 6 * u, (sh1 - sh0) / 2 + 40 * u, 30 * u, 95)
    d = ImageDraw.Draw(img)
    draw_shelf(d, sh0, sh1, board, gy_s, u_s, None)
    for j, kk in enumerate(keys):
        a_, by = slot(j)
        if held != kk:
            draw_bottle(d, a_, 0.0, sb, PAINT[kk], bfill(kk))
            draw_cork(d, (a_[0], a_[1] - 118 * sb), 0.0, sb)
        stext(d, (a_[0], by + 12 * u_s), NAMES[kk], 21 * u_s, fill=INK)

    # ------------------------------------------------------------ kendi (kiri)
    add_shadow(img, jx + 10 * u, gy_c + 8 * u, 175 * u_c, 34 * u_c, 105)
    d = ImageDraw.Draw(img)
    draw_cauldron(d, img, jx, gy_c, u_c, liquid, level, stick, t, stir_amt)
    d = ImageDraw.Draw(img)

    # ------------------------------------------------------------ slime (tengah)
    sc = clamp(scale_in, 0, 1.15)
    gys = gy - jump
    side = 1 if (target is None or target[0] >= cx_s) else -1
    add_shadow(img, cx_s, gy + 10 * u, 150 * us * sc * (1 - jump / (900 * u)), 28 * us * sc, 105 - int(40 * jump / (150 * u)))
    d = ImageDraw.Draw(img)
    cyb, top, Wb = slime_body(d, cx_s, gys, us * sc, q, mood, t, final, look=0.6 * side, img=img)
    d = ImageDraw.Draw(img)
    wand_base = (cx_s + side * Wb * 0.42, gys - 215 * us * sc * 0.42)
    tip = None
    if sc > 0.3:
        tip = draw_wand(d, wand_base, target or (cx_s + 200 * u, gys - 400 * u), us * sc, t, glow)
    if tip and target and glow > 0.05 and kind in ("ing", "stir", "intro"):
        beam(d, tip, target, t, u, n=8)
    if kind == "intro" and t < 1.4:  # asap sihir saat muncul
        rnd = random.Random(5)
        for i in range(14):
            a = rnd.random() * 6.28
            r_ = (60 + 220 * ease_io(t / 1.1)) * u * (0.5 + rnd.random())
            star(d, cx_s + math.cos(a) * r_, gy - 150 * us + math.sin(a) * r_ * .7, 10 * u * clamp(1 - t / 1.3), CONFETTI[i % 6], a)
    if orb and orb[2] > 3:
        draw_orb(img, orb[0], orb[1], orb[2], orb[3], t, orb[4])
        d = ImageDraw.Draw(img)

    # ------------------------------------------------------------ botol yang melayang
    if bottle:
        a_, theta, kk, fill_, cork_ = bottle
        if glow > 0.05:
            for rr in (130, 98):
                d.ellipse((a_[0] - rr * u * glow, a_[1] - rr * u * glow, a_[0] + rr * u * glow, a_[1] + rr * u * glow),
                          outline=mixc((255, 247, 230), GOLD, 0.55), width=max(2, int(4 * u)))
        draw_bottle(d, a_, theta, sb, PAINT[kk], fill_)
        draw_cork(d, cork_[0], cork_[1], sb)
        if 0.9 <= lt < 5.2 and (cork_[1] != theta):
            star(d, cork_[0][0] + 22 * sb, cork_[0][1] - 20 * sb, (9 + 4 * math.sin(t * 9)) * u, (255, 214, 80), t * 2)
        if pouring and theta < -80:
            lx, ly = bottle_lip(a_, theta, sb)
            ys = rim_y + cauldron_surface(level, u_c)
            d.line((lx, ly, lx, ys), fill=PAINT[kk], width=int(15 * u))
            rnd = random.Random(int(t * 15))
            for _ in range(5):
                px, py = lx + rnd.uniform(-20, 20) * u, ys - rnd.uniform(0, 28) * u
                rr = rnd.uniform(3, 8) * u
                d.ellipse((px - rr, py - rr, px + rr, py + rr), fill=PAINT[kk])

    # ------------------------------------------------------------ confetti, CTA, caption
    if kind == "reveal" or (kind == "cta" and lt < 1.2):
        tt = (t - segs[-2][2]) if kind == "reveal" else (T_REVEAL + lt)
        rnd = random.Random(3)
        for i in range(70):
            x0 = rnd.random() * w
            sp_ = (260 + rnd.random() * 380) * u
            y = (-200 * u + sp_ * tt + rnd.random() * 300 * u) % (h * 1.05)
            sz = (10 + rnd.random() * 14) * u
            xx = x0 + math.sin(tt * 3 + i) * 30 * u
            if i % 2:
                d.rectangle((xx, y, xx + sz, y + sz * .6), fill=CONFETTI[i % 6])
            else:
                d.ellipse((xx, y, xx + sz, y + sz), fill=CONFETTI[i % 6])
    if kind == "cta":
        row_y = h * 0.36
        for i, (lab, fn, colr) in enumerate((("LIKE", draw_heart, (240, 70, 90)), ("SUBSCRIBE", draw_bell, (255, 170, 30)),
                                              ("COMMENT", draw_bubble, (70, 140, 250)))):
            cx_ = w * (0.2 + 0.3 * i)
            pulse = 1 + 0.16 * max(0.0, math.sin((lt - i * 0.7) * 5)) if lt > i * 0.7 else 1
            ap = clamp(ease_out_back((lt - i * 0.25) / 0.4), 0, 1.2)
            R = 88 * u * clamp(ap, 0, 1)
            d.ellipse((cx_ - R, row_y - R + 6 * u, cx_ + R, row_y + R + 6 * u), fill=INK)
            d.ellipse((cx_ - R, row_y - R, cx_ + R, row_y + R), fill=(255, 255, 255))
            fn(d, cx_, row_y, 62 * u * pulse * ap * .85, colr)
            stext(d, (cx_, row_y + 118 * u), lab, 38 * u * clamp(ap, 0, 1), fill=INK)
    if kind == "ing":
        cap = f"Summon the {key} potion!" if lt < 1.9 else f"Add {c['paint'][key]}% {key} paint"
    else:
        cap = {"intro": f"Let's make {c['label']} together!", "stir": "Stir, stir, stir...",
               "reveal": f"Ta-da! {c['label']}!", "cta": "Which color next? Comment!"}[kind]
    stext(d, (w / 2, h * 0.925), cap, 56 * u, stroke=7 * u)
    return img


# ------------------------------------------------------------------ audio (sintetis)
def _env(n, a=0.005, r=0.05):
    e = np.ones(n)
    na, nr = max(1, int(a * SR)), max(1, int(r * SR))
    e[:na] = np.linspace(0, 1, na)
    e[-nr:] *= np.linspace(1, 0, nr)
    return e


def _lp(x, k):
    return np.convolve(x, np.ones(k) / k, mode="same")


def sfx_pop(rng):
    n = int(.14 * SR)
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * np.cumsum(500 + 900 * (t / .14)) / SR) * np.exp(-t * 28) * .9


def sfx_whoosh(rng, dur=.5):
    n = int(dur * SR)
    t = np.linspace(0, 1, n)
    return _lp(rng.standard_normal(n), 40) * 6 * np.sin(np.pi * t) ** 2 * .5


def sfx_glug(rng, dur):
    n = int(dur * SR)
    out = np.zeros(n)
    step = 0.17
    for k in range(int(dur / step)):
        s0, m = int(k * step * SR), int(.13 * SR)
        tt = np.arange(m) / SR
        f = 190 + 70 * rng.random() + 220 * (tt / .13)
        seg = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 14) * .55
        seg = seg[:max(0, min(m, n - s0))]
        out[s0:s0 + len(seg)] += seg
    out += _lp(rng.standard_normal(n), 25) * 2.2 * _env(n, .1, .15) * .35
    return out * _env(n, .05, .1)


def sfx_swish(rng, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return _lp(rng.standard_normal(n), 30) * 5 * (.5 + .5 * np.sin(2 * np.pi * 1.6 * t)) * _env(n, .1, .2) * .5


def sfx_chime(notes, gap=.09):
    n = int((1.0 + gap * len(notes)) * SR)
    out = np.zeros(n)
    for i, f in enumerate(notes):
        s0 = int(i * gap * SR)
        tt = np.arange(n - s0) / SR
        out[s0:] += (np.sin(2 * np.pi * f * tt) + .3 * np.sin(2 * np.pi * 2 * f * tt)) * np.exp(-tt * 3.2) * .35
    return out


def sfx_sparkle(rng, dur=.5):
    n = int(dur * SR)
    out = np.zeros(n)
    for _ in range(6):
        s0 = int(rng.random() * max(1, n - 4000))
        f = rng.choice([1318.5, 1568.0, 1760.0, 2093.0, 2637.0])
        tt = np.arange(min(4000, n - s0)) / SR
        out[s0:s0 + len(tt)] += np.sin(2 * np.pi * f * tt) * np.exp(-tt * 18) * .3
    return out


def sfx_boing(dur=.35):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 220 + 260 * np.sin(np.pi * t / dur) ** 0.7
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 6) * .5


def music(total, rng):
    n = int(total * SR)
    out = np.zeros(n)
    beat = 60 / 108
    scale = [261.63, 293.66, 329.63, 392.0, 440.0, 523.25]
    pattern = [0, 2, 4, 2, 3, 5, 4, 2]
    i = 0
    while i * beat / 2 < total:
        f = scale[pattern[i % len(pattern)]] * (0.5 if i % 4 == 0 else 1)
        s0 = int(i * beat / 2 * SR)
        m = min(int(.35 * SR), n - s0)
        if m <= 0:
            break
        tt = np.arange(m) / SR
        out[s0:s0 + m] += (2 * np.abs(2 * ((f * tt) % 1) - 1) - 1) * np.exp(-tt * 7) * .5
        i += 1
    return out * .22


def build_audio(c, segs, total, path):
    rng = np.random.default_rng(11)
    n = int((total + .3) * SR)
    mix = np.zeros(n)
    m = music(total, rng)
    mix[:min(n, m.size)] += m[:n]

    def put(x, at):
        s0 = int(at * SR)
        if s0 < n:
            x = x[:n - s0]
            mix[s0:s0 + len(x)] += x

    put(sfx_pop(rng), .15)
    put(sfx_sparkle(rng, .9), .2)
    put(sfx_boing(), 1.0)
    put(sfx_chime([784.0, 988.0, 1175.0]), 1.0)
    for kind, key, t0, dur in segs:
        if kind == "ing":
            put(sfx_sparkle(rng, .7), t0)
            put(sfx_whoosh(rng, 1.1), t0 + .8)
            put(sfx_glug(rng, 1.3), t0 + 2.4)
            put(sfx_whoosh(rng, 1.1), t0 + 4.2)
            put(sfx_pop(rng) * .6, t0 + 5.35)
        elif kind == "stir":
            put(sfx_sparkle(rng, .7), t0)
            put(sfx_swish(rng, 2.2), t0 + .9)
        elif kind == "reveal":
            put(sfx_chime([523.25, 659.25, 783.99, 1046.5]), t0 + .05)
            for k in range(3):
                put(sfx_boing(), t0 + k * .97)
        elif kind == "cta":
            for i in range(3):
                put(sfx_pop(rng) * .8, t0 + .25 * i)
    pk = np.max(np.abs(mix)) or 1
    pcm = (mix / pk * .8 * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ------------------------------------------------------------------ render
def render(c, out_path, w=1080, h=1920, sound=True):
    segs, total = timeline(c)
    bg = make_bg(c, w, h)
    n = int(total * FPS)
    tmp = out_path + ".wav"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
           "-framerate", str(FPS), "-i", "-"]
    if sound:
        build_audio(c, segs, total, tmp)
        cmd += ["-i", tmp]
    cmd += ["-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    if sound:
        cmd += ["-c:a", "aac", "-b:a", "128k", "-shortest"]
    cmd += ["-movflags", "+faststart", out_path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n):
            p.stdin.write(frame(i / FPS, c, segs, total, bg, w, h).tobytes())
    finally:
        p.stdin.close()
        p.wait()
    if sound and os.path.exists(tmp):
        os.remove(tmp)
    return total


def sample_frames(c, outdir, times, w=540, h=960):
    os.makedirs(outdir, exist_ok=True)
    segs, total = timeline(c)
    bg = make_bg(c, w, h)
    for t in times:
        frame(t, c, segs, total, bg, w, h).save(os.path.join(outdir, f"s_{t:05.2f}.png"))


if __name__ == "__main__":
    label, spoken, rgb = colormix.parse_color(sys.argv[1] if len(sys.argv) > 1 else "orange")
    comp = colormix.composition(label, spoken, rgb)
    print("durasi", render(comp, sys.argv[2] if len(sys.argv) > 2 else "slime_sample.mp4"))
