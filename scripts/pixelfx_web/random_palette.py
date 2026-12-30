"""Coolors-inspired random palette generation.

Based on Coolors' ``E9.generate`` (assets/js/dist/script.min.js): candidate
colors are built in HSB from a seed color using harmony hue offsets plus
±40 (±50 for MONO) jitter on saturation/brightness, reflected back into
[0, 100]. ``AUTO`` instead samples random colors and keeps those whose
CIEDE2000-based ``compare`` score against a small reference set exceeds 0.7
(i.e. deltaE < 30). Locked slots stay fixed while unlocked slots are filled.
"""

from __future__ import annotations

import colorsys
import math
import random as _random

RANDOM_HARMONIES = (
    "AUTO",
    "MONO",
    "ANALOGOUS",
    "COMPLEMENTARY",
    "SPLIT_COMPLEMENTARY",
    "TRIADIC",
    "TETRADIC",
    "SQUARE",
)

_HARMONY_ALIASES = {
    "SPLIT_COMP": "SPLIT_COMPLEMENTARY",
    "SPLITCOMPLEMENTARY": "SPLIT_COMPLEMENTARY",
    "MONOCHROMATIC": "MONO",
    "AUTOMATIC": "AUTO",
}

# Coolors' hue offsets in degrees. ANALOGOUS uses a random ±40 offset instead.
HARMONY_HUE_OFFSETS: dict[str, tuple[int, ...]] = {
    "MONO": (0,),
    "COMPLEMENTARY": (0, 180),
    "SPLIT_COMPLEMENTARY": (0, 220, 140),
    "TRIADIC": (0, 120, 240),
    "TETRADIC": (0, 60, 180, 240),
    "SQUARE": (0, 90, 180, 270),
}


def _parse_color(value):
    """Parse '#rrggbb', 'r,g,b', or a 3-item sequence to an RGB tuple."""
    if isinstance(value, str):
        raw = value.strip().lstrip("#")
        if len(raw) == 6 and all(c in "0123456789abcdefABCDEF" for c in raw):
            return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
        parts = raw.split(",")
        if len(parts) == 3:
            try:
                return tuple(max(0, min(255, int(p.strip()))) for p in parts)
            except ValueError:
                return None
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return tuple(max(0, min(255, round(float(v)))) for v in value[:3])
        except (TypeError, ValueError):
            return None
    return None


def normalize_harmony(method) -> str:
    """Normalize a harmony name to one of RANDOM_HARMONIES (unknown -> AUTO)."""
    raw = str(method or "AUTO").strip().upper().replace("-", "_").replace(" ", "_")
    raw = _HARMONY_ALIASES.get(raw, raw)
    return raw if raw in RANDOM_HARMONIES else "AUTO"


def _reflect(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    """Reflect a jittered saturation/brightness back into [lo, hi] (as Coolors does)."""
    span = hi - lo
    while value < lo or value > hi:
        if value < lo:
            value = 2 * lo - value
        if value > hi:
            value = 2 * hi - value
    return max(lo, min(hi, value))


def _hsb_to_rgb(h: float, s: float, b: float) -> tuple[int, int, int]:
    r, g, bl = colorsys.hsv_to_rgb((h % 360) / 360.0, s / 100.0, b / 100.0)
    return (round(r * 255), round(g * 255), round(bl * 255))


def _rgb_to_hsb(rgb) -> tuple[float, float, float]:
    h, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in rgb[:3]))
    return (h * 360.0, s * 100.0, v * 100.0)


def _srgb_to_lab(rgb) -> tuple[float, float, float]:
    def linear(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in rgb[:3])
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    def f(t):
        return t ** (1.0 / 3.0) if t > (6.0 / 29.0) ** 3 else t / (3.0 * (6.0 / 29.0) ** 2) + 4.0 / 29.0

    fx, fy, fz = f(x), f(y), f(z)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def color_distance(a, b) -> float:
    """Coolors' ``compare`` score: ``1 - CIEDE2000/100`` (higher = more harmonious).

    Coolors' AUTO generator accepts a candidate when this value is > 0.7,
    i.e. when the CIEDE2000 difference is below 30.
    """
    l1, a1, b1 = _srgb_to_lab(a)
    l2, a2, b2 = _srgb_to_lab(b)
    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    c_bar = (c1 + c2) / 2.0
    g = 0.5 * (1.0 - math.sqrt(c_bar ** 7 / (c_bar ** 7 + 25.0 ** 7)))
    a1p, a2p = (1.0 + g) * a1, (1.0 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360.0 if c1p else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360.0 if c2p else 0.0

    dlp = l2 - l1
    dcp = c2p - c1p
    if c1p * c2p == 0:
        dhp = 0.0
    elif abs(h2p - h1p) <= 180:
        dhp = h2p - h1p
    elif h2p - h1p > 180:
        dhp = h2p - h1p - 360
    else:
        dhp = h2p - h1p + 360
    dhp = 2.0 * math.sqrt(c1p * c2p) * math.sin(math.radians(dhp / 2.0))

    l_bar_p = (l1 + l2) / 2.0
    c_bar_p = (c1p + c2p) / 2.0
    if c1p * c2p == 0:
        h_bar_p = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        h_bar_p = (h1p + h2p) / 2.0
    elif h1p + h2p < 360:
        h_bar_p = (h1p + h2p + 360) / 2.0
    else:
        h_bar_p = (h1p + h2p - 360) / 2.0

    t = (1.0 - 0.17 * math.cos(math.radians(h_bar_p - 30))
         + 0.24 * math.cos(math.radians(2 * h_bar_p))
         + 0.32 * math.cos(math.radians(3 * h_bar_p + 6))
         - 0.20 * math.cos(math.radians(4 * h_bar_p - 63)))
    d_theta = 30.0 * math.exp(-(((h_bar_p - 275.0) / 25.0) ** 2))
    r_c = 2.0 * math.sqrt(c_bar_p ** 7 / (c_bar_p ** 7 + 25.0 ** 7))
    s_l = 1.0 + (0.015 * (l_bar_p - 50.0) ** 2) / math.sqrt(20.0 + (l_bar_p - 50.0) ** 2)
    s_c = 1.0 + 0.045 * c_bar_p
    s_h = 1.0 + 0.015 * c_bar_p * t
    r_t = -math.sin(math.radians(2 * d_theta)) * r_c

    delta_e = math.sqrt(
        (dlp / s_l) ** 2 + (dcp / s_c) ** 2 + (dhp / s_h) ** 2
        + r_t * (dcp / s_c) * (dhp / s_h)
    )
    return 1.0 - delta_e / 100.0


def _random_hsb_color(rng) -> tuple[int, int, int]:
    return _hsb_to_rgb(rng.uniform(0, 360), rng.uniform(40, 100), rng.uniform(45, 100))


def _parse_locked_slots(locked, count: int) -> list[tuple[int, int, int] | None]:
    raw = list(locked or [])
    if len(raw) == count:
        return [None if c in (None, "", False) else _parse_color(c) for c in raw]
    parsed = [_parse_color(c) for c in raw[:count]]
    colors = [c for c in parsed if c is not None]
    return colors + [None] * (count - len(colors))


def _generate_auto(needed: int, locked: list, rng) -> list[tuple[int, int, int]]:
    references = list(locked[:3]) or [_random_hsb_color(rng)]
    generated: list[tuple[int, int, int]] = []
    for _ in range(400):
        if len(generated) >= needed:
            break
        batch = [_random_hsb_color(rng) for _ in range(5)]
        for candidate in batch:
            if any(color_distance(candidate, ref) > 0.7 for ref in references):
                generated.append(candidate)
                if len(generated) >= needed:
                    break
        if generated:
            references = (references + generated)[:3]
    while len(generated) < needed:
        generated.append(_random_hsb_color(rng))
    return generated[:needed]


def _generate_harmony(needed: int, method: str, locked: list, rng) -> list[tuple[int, int, int]]:
    seeds = list(locked) or [_random_hsb_color(rng)]
    jitter = 50 if method == "MONO" else 40
    offsets = HARMONY_HUE_OFFSETS.get(method, (0,))
    generated = []
    for _ in range(needed):
        h, s, b = _rgb_to_hsb(rng.choice(seeds))
        new_s = _reflect(s + rng.randint(-jitter, jitter))
        new_b = _reflect(b + rng.randint(-jitter, jitter))
        if method == "ANALOGOUS":
            new_h = (h + rng.randint(-40, 40)) % 360
        else:
            new_h = (h + rng.choice(offsets)) % 360
        generated.append(_hsb_to_rgb(new_h, new_s, new_b))
    return generated


def random_palette(count: int = 5, method: str = "auto", locked=None, rng=None) -> list[tuple[int, int, int]]:
    """Generate ``count`` RGB colors using a Coolors harmony method.

    ``locked`` may be a slot array of length ``count`` with ``None`` for
    unlocked slots, or a compact list of colors to lock in order. Locked
    colors are preserved verbatim at their positions.
    """
    try:
        count = max(1, min(12, int(count)))
    except (TypeError, ValueError):
        count = 5
    method = normalize_harmony(method)
    rng = rng if rng is not None else _random
    slots = _parse_locked_slots(locked, count)
    locked_colors = [c for c in slots if c is not None]
    needed = count - len(locked_colors)
    generated = (_generate_auto(needed, locked_colors, rng) if method == "AUTO"
                 else _generate_harmony(needed, method, locked_colors, rng))
    it = iter(generated)
    return [slot if slot is not None else next(it) for slot in slots]


def random_theme_config(method: str = "auto", count: int = 5, locked=None,
                        label: str | None = None, rng=None) -> dict:
    """Build a complete normalized theme config from a generated palette."""
    from . import themes

    method = normalize_harmony(method)
    palette = random_palette(count=count, method=method, locked=locked, rng=rng)
    primary, secondary, tertiary = (palette + [palette[0]] * 3)[:3]
    accent = palette[3] if len(palette) > 3 else palette[-1]
    neutral = tuple(min(255, round(c + (255 - c) * 0.95)) for c in primary)
    hex_tag = "#" + "".join(f"{c:02X}" for c in primary)
    pretty = method.title().replace("_", "-")
    cfg = {
        "label": str(label).strip() if label else f"Random {pretty} {hex_tag}",
        "primary": primary,
        "secondary": secondary,
        "tertiary": tertiary,
        "accent": accent,
        "neutral": neutral,
        "palette": list(palette),
    }
    return themes.normalize_theme(cfg)
