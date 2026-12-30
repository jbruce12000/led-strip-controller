"""Ensure effect-generated colors follow the active theme."""

import colorsys
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pixelfx import colors, effects
from scripts.pixelfx_web import strips, themes

# Saturated colors embedded in effects' unthemed defaults.
LEGACY_COLORS = [
    (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 215, 0), (255, 255, 0),
    (255, 127, 0), (75, 0, 130), (148, 0, 211), (128, 0, 128), (255, 120, 0),
    (0, 180, 255), (255, 0, 255), (255, 200, 0), (255, 140, 0),
    (255, 160, 120), (255, 80, 40), (255, 180, 60),
]


class CaptureStrip:
    def __init__(self, n):
        self.pixels = [(0, 0, 0)] * n
        self.frames = []

    def __len__(self):
        return len(self.pixels)

    def __getitem__(self, index):
        return self.pixels[index]

    def __setitem__(self, index, color):
        self.pixels[index] = tuple(color)

    def fill(self, color):
        self.pixels = [tuple(color)] * len(self.pixels)

    def show(self):
        self.frames.append(list(self.pixels))


def collected_colors(name, theme_name, monkeypatch):
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)
    random.seed(7)
    strip = CaptureStrip(12)
    strips.run_effect(strip, name, theme_name=theme_name)
    return {c[:3] for frame in strip.frames for c in frame}


def theme_colors(theme):
    allowed = set()
    for key in ("palette", "palette_alt", "gradient", "gradient2",
                "primary", "secondary", "tertiary", "accent", "neutral"):
        val = theme[key]
        items = val if (val and isinstance(val[0], (tuple, list))) else [val]
        allowed.update(colors.normalize_color(c)[:3] for c in items)
    return allowed


def test_theme_context_scopes_generated_colors():
    palette = [(10, 20, 30), (200, 100, 50)]
    assert colors.active_palette() is None
    assert colors.wheel(0) == (255, 0, 0)

    with colors.use_theme(palette, neutral=(255, 244, 229)):
        assert colors.active_palette() == palette
        assert colors.active_neutral() == (255, 244, 229)
        assert colors.wheel(0) == palette[0]
        assert colors.wheel(255) == palette[0]  # smooth wrap back to start
        assert colors.random_color() in palette
        with colors.use_theme([(0, 0, 255)]):
            assert colors.active_palette() == [(0, 0, 255)]
            assert colors.random_color() == (0, 0, 255)
        assert colors.active_palette() == palette  # nested scope restored

    assert colors.active_palette() is None
    assert colors.wheel(0) == (255, 0, 0)


@pytest.mark.parametrize("effect_name", [
    "rainbow", "rainbow_cycle", "rainbow_chase", "breathing_rainbow",
    "theater_chase_rainbow", "wave", "twinkle", "color_drops",
    "color_drops_every_n", "firework", "flick", "color_morph", "sunset",
    "lava_lamp", "dual_gradient_sweep", "splat", "bounce", "cylon_multi",
    "candy_cane", "comets_explode", "comets_explode_flashy", "firecrackers",
])
def test_generated_color_effects_follow_theme(effect_name, monkeypatch):
    seen = collected_colors(effect_name, "ocean", monkeypatch)
    forbidden = set(LEGACY_COLORS) - theme_colors(themes.THEMES["ocean"])
    assert not (seen & forbidden), f"off-theme colors: {seen & forbidden}"
    assert any(max(c) > 40 for c in seen)


def _hue(color):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in color))
    return h * 360, s, v


def _hue_distance(a, b):
    diff = abs(a - b) % 360
    return min(diff, 360 - diff)


def allowed_hues(theme):
    """Hues of theme colors and blends/max-blends between them."""
    base = sorted(theme_colors(theme))
    combos = set(base)
    for a in base:
        for b in base:
            combos.add(tuple(max(x, y) for x, y in zip(a, b)))
            combos.add(colors.blend(a, b, 0.5)[:3])
    return [_hue(c)[0] for c in combos if _hue(c)[1] > 0.25 and _hue(c)[2] > 0.15]


@pytest.mark.parametrize("theme_name", list(themes.THEMES))
def test_all_demo_effects_stay_within_theme_hues(theme_name, monkeypatch):
    hues = allowed_hues(themes.THEMES[theme_name])
    for name in themes.discover_effects():
        seen = collected_colors(name, theme_name, monkeypatch)
        off_theme = []
        for color in seen:
            h, s, v = _hue(color)
            if s > 0.6 and v > 0.35:
                if not hues or min(_hue_distance(h, allowed) for allowed in hues) > 45:
                    off_theme.append(color)
        assert not off_theme, f"{name} produced off-theme hues: {off_theme[:5]}"


@pytest.mark.parametrize("effect_name", [
    "firecrackers", "firework", "comets_explode", "comets_explode_flashy",
])
def test_flashes_use_theme_neutral(effect_name, monkeypatch):
    seen = collected_colors(effect_name, "fire", monkeypatch)
    assert colors.WARM_WHITE in seen
    assert colors.WHITE not in seen


def test_mardi_gras_theme_uses_purple_gold_and_green(monkeypatch):
    theme = themes.THEMES["mardi_gras"]
    assert theme["label"] == "Mardi Gras"
    purple, gold, green = theme["primary"], theme["secondary"], theme["tertiary"]
    assert theme["palette"] == [purple, gold, green]
    seen = collected_colors("rainbow", "mardi_gras", monkeypatch)
    assert {purple, gold, green} <= seen
