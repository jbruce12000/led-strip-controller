"""Tests for clear_fade, clear_center, clear_sparkle_fade, clear_flicker, clear_split_push, and clear_crt."""

import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pixelfx import colors, effects
from scripts.pixelfx_web import themes


class CaptureStrip:
    def __init__(self, initial):
        self.pixels = [tuple(c) for c in initial]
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


def test_clear_fade(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    strip = CaptureStrip([(200, 100, 50), (100, 200, 0)])
    effects.clear_fade(strip, duration_ms=1000, steps=10)

    assert len(strip.frames) == 10
    assert sum(sleeps) == pytest.approx(1.0)
    assert strip.frames[0][0][0] < 200
    assert strip.frames[-1] == [colors.BLACK, colors.BLACK]

    empty = CaptureStrip([])
    effects.clear_fade(empty)
    assert empty.frames == []


@pytest.mark.parametrize("direction,first_cleared", [
    ("out", {2, 3}),
    ("in", {0, 5}),
])
def test_clear_center_directions(monkeypatch, direction, first_cleared):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    strip = CaptureStrip([(255, 0, 0)] * 6)
    effects.clear_center(strip, duration_ms=1200, direction=direction)

    assert len(strip.frames) == 3
    assert sum(sleeps) == pytest.approx(1.2)
    cleared = {i for i, c in enumerate(strip.frames[0]) if c == colors.BLACK}
    assert cleared == first_cleared
    assert strip.frames[-1] == [colors.BLACK] * 6


def test_clear_center_invalid_and_empty(monkeypatch):
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)
    empty = CaptureStrip([])
    effects.clear_center(empty)
    assert empty.frames == []

    with pytest.raises(ValueError):
        effects.clear_center(CaptureStrip([(1, 2, 3)] * 4), direction="sideways")


def test_clear_sparkle_fade(monkeypatch):
    random.seed(42)
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    strip = CaptureStrip([(255, 100, 50)] * 10)
    effects.clear_sparkle_fade(strip, duration_ms=3000)

    assert len(strip.frames) == 40
    assert sum(sleeps) == pytest.approx(3.0)
    assert strip.frames[-1] == [colors.BLACK] * 10

    empty = CaptureStrip([])
    effects.clear_sparkle_fade(empty)
    assert empty.frames == []


def test_clear_flicker(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    strip = CaptureStrip([(200, 200, 200)] * 4)
    effects.clear_flicker(strip, duration_ms=2000, flickers=3)

    assert len(strip.frames) == 7
    assert sum(sleeps) == pytest.approx(2.0)
    assert strip.frames[0] == [colors.BLACK] * 4
    assert strip.frames[1][0][0] > 0
    assert strip.frames[-1] == [colors.BLACK] * 4

    empty = CaptureStrip([])
    effects.clear_flicker(empty)
    assert empty.frames == []


def test_clear_split_push(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    initial = [(10, 0, 0), (20, 0, 0), (0, 30, 0), (0, 40, 0)]
    strip = CaptureStrip(initial)
    effects.clear_split_push(strip, duration_ms=2000)

    assert len(strip.frames) == 2
    assert sum(sleeps) == pytest.approx(2.0)
    assert strip.frames[0] == [(20, 0, 0), colors.BLACK, colors.BLACK, (0, 30, 0)]
    assert strip.frames[-1] == [colors.BLACK] * 4

    empty = CaptureStrip([])
    effects.clear_split_push(empty)
    assert empty.frames == []


def test_clear_crt(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    strip = CaptureStrip([(255, 0, 0)] * 7)
    effects.clear_crt(strip, duration_ms=1500)

    assert sum(sleeps) == pytest.approx(1.5)
    assert strip.frames[0][0] == colors.BLACK
    assert strip.frames[0][-1] == colors.BLACK
    assert strip.frames[-1] == [colors.BLACK] * 7

    empty = CaptureStrip([])
    effects.clear_crt(empty)
    assert empty.frames == []


@pytest.mark.parametrize("name,expected_kwargs", [
    ("clear_fade", {"duration_ms": 2000, "steps": 40}),
    ("clear_center", {"duration_ms": 2000, "direction": "out"}),
    ("clear_sparkle_fade", {"duration_ms": 3000}),
    ("clear_flicker", {"duration_ms": 2000, "flickers": 3}),
    ("clear_split_push", {"duration_ms": 3000}),
    ("clear_crt", {"duration_ms": 1500}),
])
def test_new_clear_effects_discoverable(name, expected_kwargs):
    assert name in themes.discover_effects()
    assert themes.DEMO_OVERRIDES[name]["kwargs"] == expected_kwargs
