"""Repeated runs of any effect rotate through the theme's palette colors."""

import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pixelfx import colors, effects
from scripts.pixelfx_web import strips, themes


class CaptureStrip:
    def __init__(self, n=12):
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


def run_frames(name, theme_name, params=None):
    random.seed(7)
    strip = CaptureStrip()
    strips.run_effect(strip, name, theme_name=theme_name, params=params)
    return strip.frames


@pytest.mark.parametrize("theme_name", list(themes.THEMES))
def test_every_effect_changes_colors_on_repeat_runs(theme_name, monkeypatch):
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)
    for name in themes.discover_effects():
        if name in {
            "clear", "clear_random", "clear_sweep", "clear_accordian", "clear_push",
            "clear_fade", "clear_center", "clear_sparkle_fade", "clear_flicker",
            "clear_split_push", "clear_crt",
        }:
            continue
        first = run_frames(name, theme_name)
        second = run_frames(name, theme_name)
        assert first and second, f"{name} produced no frames"
        assert first != second, f"{name} ({theme_name}) repeated the same colors"


def test_rotation_stays_within_theme_and_keeps_neutral(monkeypatch):
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)
    for theme_name, theme in themes.THEMES.items():
        allowed = set()
        for key in ("primary", "secondary", "tertiary", "accent",
                    "palette", "palette_alt", "gradient", "gradient2", "neutral"):
            val = theme[key]
            items = val if (val and isinstance(val[0], (tuple, list))) else [val]
            allowed.update(colors.normalize_color(c)[:3] for c in items)
        previous = None
        for step in range(1, 12):
            view = strips._rotated_theme(theme, step)
            assert view["neutral"] == theme["neutral"]
            for key in ("primary", "secondary", "tertiary", "accent",
                        "palette", "palette_alt", "gradient", "gradient2"):
                val = view[key]
                items = val if (val and isinstance(val[0], (tuple, list))) else [val]
                for c in items:
                    assert tuple(c) in allowed, f"{theme_name} {key} left the theme"
            if previous is not None:
                assert view["primary"] != previous["primary"], theme_name
                assert view["gradient"] != previous["gradient"], theme_name
                assert view["palette"][0] != previous["palette"][0], theme_name
            previous = view


def test_explicit_color_override_is_not_rotated(monkeypatch):
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)
    params = {"color": (17, 34, 51), "times": 1, "on_time": 0.01, "off_time": 0.01}
    first = run_frames("blink", "ocean", params=params)
    second = run_frames("blink", "ocean", params=params)
    assert first == second
    assert (17, 34, 51) in {c for frame in first for c in frame}


def test_rotation_is_independent_per_effect_and_theme(monkeypatch):
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)
    params = {"times": 1, "on_time": 0.01, "off_time": 0.01}
    a1 = run_frames("blink", "ocean", params=params)
    run_frames("strobe", "ocean", params={"flashes": 1, "on_time": 0.01, "off_time": 0.01})
    run_frames("blink", "fire", params=params)
    a2 = run_frames("blink", "ocean", params=params)
    assert a1 != a2
