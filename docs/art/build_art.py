#!/usr/bin/env python3
"""Render EasyMovie's promotional art: the add-on fanart, the docs banner and
the GitHub social preview.

Run from the repository root:

    python3 docs/art/build_art.py [--posters DIR] [--fonts DIR]

Writes fanart.jpg (1920x1080, the size Kodi's add-on rules ask for),
docs/assets/banner.png (1600x400, the README and forum banner) and
docs/assets/social-preview.png (1280x640; GitHub has no API for it, so upload
it by hand under Settings > General > Social preview).

All three show the same picture: the whole movie library as a dim wall
running off into the distance, and in front of it the handful of movies
EasyMovie picked from it, fanned out like a hand of cards, lit in amber and
labelled with what EasyMovie weighs (runtime, watched status, the next movie
in a set, score). On the left the name is written large, EASY in white and
MOVIE in amber, with the tagline below it; the icon sits small in the top
right corner, because the name inside it is too small to read at these
sizes. The fanart dims the wall furthest, because Kodi draws the add-on's
details over it.

Inputs that are not in the repository:

- Posters (--posters, default _temp/art-posters): movie posters, any JPEG or
  PNG, at least about 400 px wide so the hand stays sharp, named by movieid.
  They come from a Kodi library (VideoLibrary.GetMovies art.poster, fetched
  through Kodi's /image/ endpoint) and are not committed: they are other
  people's artwork.
- Fonts (--fonts, default _temp/icon-assets/fonts): BebasNeue-Regular.ttf and
  BarlowCondensed-Bold.ttf, the icon's fonts, both under the SIL Open Font
  License. The text is rendered into the images, so no font ships.

Needs Pillow. This folder is under docs/, which mkdocs.yml excludes from the
site and the release zip leaves out, so none of it ships with the add-on.
"""
from __future__ import annotations

import argparse
import glob
import os
import random
from collections.abc import Sequence

from PIL import (
    Image,
    ImageChops,
    ImageDraw,
    ImageEnhance,
    ImageFilter,
    ImageFont,
    ImageStat,
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ASSETS = os.path.join(ROOT, "docs", "assets")
ICON = os.path.join(ROOT, "icon.png")

AMBER = (245, 166, 35)
INK = (20, 14, 4)
BACKDROP = (10, 10, 13)
WHITE = (246, 246, 248)
GREY = (150, 150, 158)
TAGLINE = ("NO SCROLLING.", "NO DECIDING.", "JUST MOVIE NIGHT.")
SUBLINE = "A FEW QUESTIONS, A HANDFUL OF MOVIES, READY TO PLAY"

# Left to right across the hand: a poster file stem from --posters (the
# movieid in the library they were fetched from) and its label. The middle
# card is the pick in front; the social preview deals only the middle three.
# A stem that is missing is replaced by the brightest poster not yet dealt.
HAND = (("370", "1H 48M"), ("428", "UNWATCHED"), ("327", "TONIGHT"),
        ("391", "NEXT IN SET"), ("407", "SCORE 7+"))
SMALL_HAND = HAND[1:4]


class Fonts:
    def __init__(self, folder: str) -> None:
        self.display = os.path.join(folder, "BebasNeue-Regular.ttf")
        self.condensed = os.path.join(folder, "BarlowCondensed-Bold.ttf")
        for path in (self.display, self.condensed):
            if not os.path.isfile(path):
                raise SystemExit(f"font not found: {path}")

    def big(self, size: int) -> ImageFont.FreeTypeFont:
        return ImageFont.truetype(self.display, size)

    def small(self, size: int) -> ImageFont.FreeTypeFont:
        return ImageFont.truetype(self.condensed, size)


def _solve(rows: list[list[float]], rhs: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting; Pillow's perspective
    transform needs the eight coefficients and numpy is not a dependency."""
    n = len(rhs)
    m = [row[:] + [rhs[i]] for i, row in enumerate(rows)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [a - f * b for a, b in zip(m[r], m[col])]
    return [m[i][n] / m[i][i] for i in range(n)]


def _perspective(src: Sequence[tuple[float, float]], dst: Sequence[tuple[float, float]]) -> list[float]:
    """Coefficients mapping output points (dst) back to input points (src)."""
    rows: list[list[float]] = []
    rhs: list[float] = []
    for (x, y), (u, v) in zip(dst, src):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rhs.append(u)
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        rhs.append(v)
    return _solve(rows, rhs)


def _glow(image: Image.Image, radius: float) -> Image.Image:
    """Bright areas bloom: everything above mid grey, blurred, added back."""
    lift = [max(0, v - 120) * 2 for v in range(256)] * 3
    return ImageChops.add(image, image.point(lift).filter(ImageFilter.GaussianBlur(radius)))


def _wall(posters: list[str], cols: int, rows: int, width: int, dim: float) -> Image.Image:
    """The library: a grid of posters, desaturated and dimmed."""
    height = int(width * 1.5)
    gap = max(4, width // 14)
    wall = Image.new("RGB", (cols * (width + gap), rows * (height + gap)), BACKDROP)
    order = posters[:]
    random.Random(3).shuffle(order)
    for r in range(rows):
        for c in range(cols):
            poster = Image.open(order[(r * cols + c) % len(order)]).convert("RGB")
            poster = poster.resize((width, height), Image.Resampling.LANCZOS)
            poster = ImageEnhance.Color(poster).enhance(0.55)
            wall.paste(ImageEnhance.Brightness(poster).enhance(dim), (c * (width + gap), r * (height + gap)))
    return wall


def _scene(size: tuple[int, int], wall: Image.Image, quad: list[tuple[float, float]],
           fade: tuple[float, float]) -> Image.Image:
    """The wall in perspective (quad gives its corners as fractions of size),
    faded out to the left where the text goes and at the top and bottom."""
    w, h = size
    src = [(0, 0), (wall.width, 0), (wall.width, wall.height), (0, wall.height)]
    dst = [(x * w, y * h) for x, y in quad]
    scene = wall.transform(size, Image.Transform.PERSPECTIVE, _perspective(src, dst),
                           Image.Resampling.BICUBIC, fillcolor=BACKDROP)
    scene = _glow(scene, w / 60)
    ramp = Image.new("L", (w, 1))
    for x in range(w):
        t = max(0.0, min(1.0, (x / w - fade[0]) / fade[1]))
        ramp.putpixel((x, 0), int(255 * t ** 1.4))
    plain = Image.new("RGB", size, BACKDROP)
    scene = Image.composite(scene, plain, ramp.resize(size))
    edges = Image.new("L", size, 0)
    ImageDraw.Draw(edges).rectangle([0, int(h * 0.06), w, int(h * 0.94)], fill=255)
    return Image.composite(scene, plain, edges.filter(ImageFilter.GaussianBlur(h / 12)))


def _deal(posters: list[str], hand: tuple[tuple[str, str], ...]) -> list[tuple[str, str]]:
    by_stem = {os.path.splitext(os.path.basename(p))[0]: p for p in posters}

    def brightness(path: str) -> float:
        stat = ImageStat.Stat(Image.open(path).convert("HSV").resize((8, 12)))
        return stat.mean[1] + stat.mean[2]

    spare = iter(sorted(posters, key=brightness, reverse=True))
    dealt: list[tuple[str, str]] = []
    for stem, text in hand:
        path = by_stem.get(stem)
        while path is None or any(path == d for d, _ in dealt):
            path = next(spare)
        dealt.append((path, text))
    return dealt


def _card(path: str, fonts: Fonts, width: int, text: str, side: int) -> Image.Image:
    """A lit poster with an amber frame and an amber label bar along its foot,
    on a transparent margin that leaves room for the frame and the rotation.
    The card in front covers the inner edge of its neighbours, so a side card
    (side -1 or 1) moves its label towards its outer edge."""
    height = int(width * 1.5)
    pad = 8
    card = Image.new("RGBA", (width + 2 * pad, height + 2 * pad), (0, 0, 0, 0))
    poster = Image.open(path).convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    card.paste(poster, (pad, pad))
    draw = ImageDraw.Draw(card)
    bar = int(int(width * 0.2) * 1.25)
    font = fonts.small(int(width * 0.2))
    while font.getlength(text) > width * (0.88 if side == 0 else 0.8):
        font = fonts.small(int(font.size) - 1)
    draw.rectangle([pad - 3, pad - 3, pad + width + 2, pad + height + 2], outline=AMBER, width=5)
    draw.rectangle([pad, pad + height - bar, pad + width, pad + height], fill=AMBER)
    draw.text((pad + width // 2 + side * width // 14, pad + height - bar // 2), text, font=font, fill=INK, anchor="mm")
    return card


def _hand(posters: list[str], fonts: Fonts, hand: tuple[tuple[str, str], ...], width: int,
          spread: float, tilt: float) -> Image.Image:
    """The picks fanned out, the middle one largest and in front, each with a
    soft shadow on the cards behind it."""
    count = len(hand)
    mid = (count - 1) / 2
    cards: list[tuple[Image.Image, float, float]] = []
    for i, (path, text) in enumerate(_deal(posters, hand)):
        offset = i - mid
        card = _card(path, fonts, int(width * (1.0 - 0.1 * abs(offset))), text, (offset > 0) - (offset < 0))
        card = card.rotate(-offset * tilt, resample=Image.Resampling.BICUBIC, expand=True)
        cards.append((card, offset * spread * width, abs(offset) ** 1.6 * width * 0.12))
    size = (int(width * (spread * (count - 1) + 2.4)), int(width * 2.4))
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    for i in sorted(range(count), key=lambda i: -abs(i - mid)):
        card, dx, dy = cards[i]
        x = int(size[0] / 2 + dx - card.width / 2)
        y = int(size[1] / 2 + dy - card.height / 2)
        shadow = Image.new("RGBA", card.size, (0, 0, 0, 0))
        shadow.putalpha(card.getchannel("A").point(lambda a: int(a * 0.8)))
        layer.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(width / 10)), (x + width // 25, y + width // 14))
        layer.alpha_composite(card, (x, y))
    return layer


def _compose(size: tuple[int, int], posters: list[str], fonts: Fonts, grid: tuple[int, int, int],
             dim: float, quad: list[tuple[float, float]], fade: tuple[float, float],
             hand: tuple[tuple[str, str], ...], card: int, at: tuple[float, float]) -> Image.Image:
    """The dim library wall in perspective, an amber haze where the picks
    rise from it, and the hand of picks on top, glowing."""
    cols, rows, cell = grid
    canvas = _scene(size, _wall(posters, cols, rows, cell, dim), quad, fade)
    fan = _hand(posters, fonts, hand, card, spread=0.96, tilt=5.0)
    origin = (int(size[0] * at[0]) - fan.width // 2, int(size[1] * at[1]) - fan.height // 2)
    cx, cy = origin[0] + fan.width // 2, origin[1] + fan.height // 2
    haze = Image.new("L", size, 0)
    rx, ry = fan.width * 0.42, fan.height * 0.36
    ImageDraw.Draw(haze).ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=70)
    canvas = Image.composite(Image.new("RGB", size, AMBER), canvas, haze.filter(ImageFilter.GaussianBlur(card * 0.6)))
    alone = Image.new("RGB", size, BACKDROP)
    alone.paste(fan, origin, fan)
    canvas = ImageChops.add(canvas, ImageChops.subtract(_glow(alone, card / 8), alone))
    canvas.paste(fan, origin, fan)
    return canvas


def _icon(canvas: Image.Image, size: int, x: int, y: int) -> None:
    """The icon in a corner over the poster wall. A soft dark patch first
    hides the posters behind it; lighten then keeps the icon's glow and drops
    its black background into the patch."""
    pad = size // 4
    patch = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(patch).rounded_rectangle([x - pad // 2, y - pad // 2, x + size + pad // 2, y + size + pad // 2],
                                            radius=pad, fill=235)
    canvas.paste(Image.composite(Image.new("RGB", canvas.size, BACKDROP), canvas,
                                 patch.filter(ImageFilter.GaussianBlur(pad / 1.5))))
    icon = Image.open(ICON).convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
    canvas.paste(ImageChops.lighter(canvas.crop((x, y, x + size, y + size)), icon), (x, y))


def _wordmark(draw: ImageDraw.ImageDraw, fonts: Fonts, x: int, y: int, size: int) -> int:
    """EASYMOVIE in the icon's display font, MOVIE in amber; returns its height."""
    font = fonts.big(size)
    draw.text((x, y), "EASY", font=font, fill=WHITE, anchor="lt")
    draw.text((x + int(font.getlength("EASY")), y), "MOVIE", font=font, fill=AMBER, anchor="lt")
    return int(draw.textbbox((x, y), "EASYMOVIE", font=font, anchor="lt")[3]) - y


def _text_block(canvas: Image.Image, fonts: Fonts, x: int, y: int, name: int,
                lines: tuple[str, ...], size: int, subline: int) -> None:
    """The name large, the tagline below it in as many lines as given, and
    the sub line in grey when subline is not 0."""
    draw = ImageDraw.Draw(canvas)
    y += _wordmark(draw, fonts, x, y, name) + int(name * 0.22)
    font = fonts.big(size)
    for line in lines:
        draw.text((x + 2, y), line, font=font, fill=WHITE, anchor="lt")
        y += int(size * 0.98)
    if subline:
        draw.text((x + 4, y + int(size * 0.2)), SUBLINE, font=fonts.small(subline), fill=GREY, anchor="lt")


def fanart(posters: list[str], fonts: Fonts) -> None:
    canvas = _compose((1920, 1080), posters, fonts, (16, 6, 150), 0.2,
                      [(0.34, 0.04), (1.15, -0.25), (1.15, 0.80), (0.34, 0.70)], (0.26, 0.38),
                      HAND, 168, (0.77, 0.67))
    _icon(canvas, 150, 1920 - 60 - 150, 50)
    _text_block(canvas, fonts, 120, 300, 250, (" ".join(TAGLINE[:2]), TAGLINE[2]), 86, 34)
    canvas.save(os.path.join(ROOT, "fanart.jpg"), "JPEG", quality=88, optimize=True)


def social_preview(posters: list[str], fonts: Fonts) -> None:
    canvas = _compose((1280, 640), posters, fonts, (14, 5, 110), 0.24,
                      [(0.42, 0.02), (1.18, -0.28), (1.18, 0.78), (0.42, 0.68)], (0.38, 0.30),
                      SMALL_HAND, 150, (0.78, 0.6))
    _icon(canvas, 110, 1280 - 40 - 110, 30)
    _text_block(canvas, fonts, 70, 175, 170, (" ".join(TAGLINE[:2]), TAGLINE[2]), 60, 0)
    canvas.save(os.path.join(ASSETS, "social-preview.png"), optimize=True)


def banner(posters: list[str], fonts: Fonts) -> None:
    canvas = _compose((1600, 400), posters, fonts, (18, 4, 92), 0.3,
                      [(0.55, -0.05), (1.10, -0.42), (1.10, 1.42), (0.55, 1.05)], (0.55, 0.22),
                      HAND, 92, (0.835, 0.52))
    _icon(canvas, 96, 1600 - 20 - 96, 16)
    _text_block(canvas, fonts, 70, 106, 150, (" ".join(TAGLINE),), 54, 0)
    canvas.save(os.path.join(ASSETS, "banner.png"), optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render EasyMovie's fanart, docs banner and social preview.")
    parser.add_argument("--posters", default=os.path.join(ROOT, "_temp", "art-posters"))
    parser.add_argument("--fonts", default=os.path.join(ROOT, "_temp", "icon-assets", "fonts"))
    args = parser.parse_args()
    posters = sorted(glob.glob(os.path.join(args.posters, "*.jpg")) + glob.glob(os.path.join(args.posters, "*.png")))
    if len(posters) < 40:
        raise SystemExit(f"need at least 40 posters in {args.posters}, found {len(posters)}")
    fonts = Fonts(args.fonts)
    fanart(posters, fonts)
    banner(posters, fonts)
    social_preview(posters, fonts)


if __name__ == "__main__":
    main()
