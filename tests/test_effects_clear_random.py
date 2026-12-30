"""clear_random effect: turn pixels off one at a time in random order."""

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


def test_clear_random_clears_one_pixel_per_frame_in_random_order(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)
    random.seed(42)

    initial = [(i * 10 + 10, 50, 200) for i in range(12)]
    strip = CaptureStrip(initial)

    effects.clear_random(strip)

    assert len(strip.frames) == len(initial)
    assert len(sleeps) == len(initial)
    assert sum(sleeps) == pytest.approx(5.0)
    assert strip.frames[-1] == [colors.BLACK] * len(initial)

    cleared_order = []
    prev = initial
    for frame in strip.frames:
        changed = [i for i, (before, after) in enumerate(zip(prev, frame)) if before != after]
        assert len(changed) == 1
        idx = changed[0]
        assert frame[idx] == colors.BLACK
        cleared_order.append(idx)
        prev = frame

    assert sorted(cleared_order) == list(range(len(initial)))
    assert cleared_order != list(range(len(initial)))


def test_clear_random_custom_duration_and_empty_strip(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    empty = CaptureStrip([])
    effects.clear_random(empty)
    assert empty.frames == []
    assert sleeps == []

    strip = CaptureStrip([(255, 0, 0)] * 5)
    effects.clear_random(strip, duration_ms=1000)
    assert len(strip.frames) == 5
    assert sum(sleeps) == pytest.approx(1.0)
    assert strip.frames[-1] == [colors.BLACK] * 5

    sleeps.clear()
    strip2 = CaptureStrip([(0, 255, 0)] * 4)
    effects.clear_random(strip2, duration_ms=-100)
    assert all(s == 0.0 for s in sleeps)
    assert strip2.frames[-1] == [colors.BLACK] * 4


def test_clear_random_is_discoverable_with_5s_default():
    assert "clear_random" in themes.discover_effects()
    assert themes.DEMO_OVERRIDES["clear_random"]["kwargs"]["duration_ms"] == 5000
    fields = {f["name"]: f for f in themes.effect_param_schema("clear_random")["fields"]}
    assert fields["duration_ms"]["default"] == 5000
    assert fields["duration_ms"]["kind"] == "number"
