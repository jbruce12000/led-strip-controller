"""Color utilities for NeoPixel projects."""

from __future__ import annotations

import random


# Common named colors (R, G, B)
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
RED = (255, 0, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)
YELLOW = (255, 255, 0)
CYAN = (0, 255, 255)
MAGENTA = (255, 0, 255)
ORANGE = (255, 165, 0)
PURPLE = (128, 0, 128)
PINK = (255, 105, 180)
LIME = (0, 255, 0)
TEAL = (0, 128, 128)
INDIGO = (75, 0, 130)
VIOLET = (238, 130, 238)
GOLD = (255, 215, 0)
WARM_WHITE = (255, 244, 229)
COOL_WHITE = (229, 241, 255)
AMBER = (255, 191, 0)
TURQUOISE = (64, 224, 208)


def clamp(value: int, lo: int = 0, hi: int = 255) -> int:
    """Clamp an integer to the 0-255 range (or a custom range)."""
    return max(lo, min(hi, int(value)))


def normalize_color(color) -> tuple:
    """
    Normalize a color to an (R, G, B) or (R, G, B, W) tuple.

    Accepts:
      - an int like 0xRRGGBB
      - a tuple/list of 3 or 4 ints
    """
    if isinstance(color, int):
        return hex_to_rgb(color)
    if isinstance(color, (tuple, list)):
        return tuple(clamp(c) for c in color)
    raise TypeError(f"Unsupported color type: {type(color)!r}")


def rgb_to_hex(color) -> int:
    """Convert an (R, G, B) tuple to a 24-bit integer (0xRRGGBB)."""
    r, g, b = color[:3]
    return (clamp(r) << 16) | (clamp(g) << 8) | clamp(b)


def hex_to_rgb(value: int) -> tuple:
    """Convert a 24-bit integer (0xRRGGBB) to an (R, G, B) tuple."""
    value = int(value) & 0xFFFFFF
    return ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF)


def scale_color(color, factor: float) -> tuple:
    """
    Scale a color's brightness by a factor (0.0 - 1.0+).

    Values are clamped to 0-255.
    """
    if factor < 0:
        factor = 0
    return tuple(clamp(c * factor) for c in normalize_color(color))


def blend(color1, color2, t: float = 0.5) -> tuple:
    """
    Blend two colors.

    t=0.0 returns color1, t=1.0 returns color2.
    """
    t = max(0.0, min(1.0, float(t)))
    c1 = normalize_color(color1)
    c2 = normalize_color(color2)
    length = max(len(c1), len(c2))
    # Pad to same length
    if len(c1) < length:
        c1 = c1 + (0,) * (length - len(c1))
    if len(c2) < length:
        c2 = c2 + (0,) * (length - len(c2))
    return tuple(clamp(a + (b - a) * t) for a, b in zip(c1, c2))


def wheel(pos: int) -> tuple:
    """
    Generate a rainbow color from a position 0-255.

    This is the classic NeoPixel color wheel:
      0-84   : red -> green
      85-169 : green -> blue
      170-255: blue -> red
    """
    pos = int(pos) % 256
    if pos < 85:
        return (255 - pos * 3, pos * 3, 0)
    if pos < 170:
        pos -= 85
        return (0, 255 - pos * 3, pos * 3)
    pos -= 170
    return (pos * 3, 0, 255 - pos * 3)


def random_color(brightness: float = 1.0) -> tuple:
    """Return a random RGB color, optionally scaled by brightness."""
    color = (random.randint(0, 255), random.randint(0, 255), random.randint(0, 255))
    if brightness >= 1.0:
        return color
    return scale_color(color, brightness)


def gamma_correct(color, gamma: float = 2.2, max_in: int = 255, max_out: int = 255) -> tuple:
    """
    Apply gamma correction to a color for more perceptually linear brightness.

    Useful when colors look too harsh or dim on LEDs.
    """
    c = normalize_color(color)
    out = []
    for value in c:
        normalized = max(0.0, min(1.0, value / float(max_in)))
        out.append(clamp(round((normalized ** gamma) * max_out)))
    return tuple(out)


def invert(color) -> tuple:
    """Invert an RGB color."""
    c = normalize_color(color)
    return tuple(255 - clamp(v) for v in c[:3]) + c[3:]


def to_rgbw(color, white: int | None = None) -> tuple:
    """
    Convert an RGB color to an (R, G, B, W) tuple.

    If white is None, a simple "white extraction" is used (the minimum RGB
    component becomes W and is subtracted from RGB).
    """
    r, g, b = normalize_color(color)[:3]
    if white is None:
        white = min(r, g, b)
        r -= white
        g -= white
        b -= white
    return (clamp(r), clamp(g), clamp(b), clamp(white))


def hsv_to_rgb(h: float, s: float, v: float) -> tuple:
    """
    Convert HSV to RGB.

    h: hue in degrees [0, 360) (values wrap)
    s: saturation [0.0, 1.0]
    v: value/brightness [0.0, 1.0]
    """
    h = float(h) % 360.0
    s = max(0.0, min(1.0, float(s)))
    v = max(0.0, min(1.0, float(v)))

    c = v * s
    x = c * (1 - abs(((h / 60.0) % 2) - 1))
    m = v - c

    if h < 60:
        rp, gp, bp = c, x, 0
    elif h < 120:
        rp, gp, bp = x, c, 0
    elif h < 180:
        rp, gp, bp = 0, c, x
    elif h < 240:
        rp, gp, bp = 0, x, c
    elif h < 300:
        rp, gp, bp = x, 0, c
    else:
        rp, gp, bp = c, 0, x

    return (clamp(round((rp + m) * 255)),
            clamp(round((gp + m) * 255)),
            clamp(round((bp + m) * 255)))
