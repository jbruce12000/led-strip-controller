"""clear_accordian effect: clear each N-pixel section from outside in to center."""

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


def _changed_indices(prev, curr):
    return [i for i, (a, b) in enumerate(zip(prev, curr)) if a != b]


def test_clear_accordian_default_19px_sections_over_2s(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    initial = [(255, 50, 100)] * 38
    strip = CaptureStrip(initial)

    effects.clear_accordian(strip)

    assert len(strip.frames) == 10
    assert len(sleeps) == 10
    assert sum(sleeps) == pytest.approx(2.0)
    assert strip.frames[-1] == [colors.BLACK] * 38

    prev = initial
    for step, frame in enumerate(strip.frames):
        expected = sorted({step, 18 - step, 19 + step, 37 - step})
        assert _changed_indices(prev, frame) == expected
        assert all(frame[i] == colors.BLACK for i in expected)
        prev = frame


def test_clear_accordian_partial_and_odd_sections(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    initial = [(10, 200, 30)] * 25
    strip = CaptureStrip(initial)

    effects.clear_accordian(strip, width=20, duration_ms=2000)

    assert len(strip.frames) == 10
    assert sum(sleeps) == pytest.approx(2.0)

    # First step clears edges of both sections: [0, 19] and [20, 24]
    assert _changed_indices(initial, strip.frames[0]) == [0, 19, 20, 24]
    # Second step: [1, 18] and [21, 23]
    assert _changed_indices(strip.frames[0], strip.frames[1]) == [1, 18, 21, 23]
    # Third step: [2, 17] and center pixel [22] of the odd trailing section
    assert _changed_indices(strip.frames[1], strip.frames[2]) == [2, 17, 22]
    # Fourth step: only the first section continues
    assert _changed_indices(strip.frames[2], strip.frames[3]) == [3, 16]
    assert strip.frames[-1] == [colors.BLACK] * 25


def test_clear_accordian_edge_cases(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    empty = CaptureStrip([])
    effects.clear_accordian(empty)
    assert empty.frames == []
    assert sleeps == []

    # Strip narrower than default width=20 clears from both ends to the center.
    narrow_init = [(255, 255, 255)] * 12
    narrow = CaptureStrip(narrow_init)
    effects.clear_accordian(narrow, width=20, duration_ms=1200)
    assert len(narrow.frames) == 6
    assert sum(sleeps) == pytest.approx(1.2)
    assert _changed_indices(narrow_init, narrow.frames[0]) == [0, 11]
    assert _changed_indices(narrow.frames[4], narrow.frames[5]) == [5, 6]

    # width <= 0 clamps to 1, clearing all pixels in a single frame.
    sleeps.clear()
    tiny_w = CaptureStrip([(255, 0, 0)] * 5)
    effects.clear_accordian(tiny_w, width=0, duration_ms=-50)
    assert len(tiny_w.frames) == 1
    assert tiny_w.frames[0] == [colors.BLACK] * 5
    assert sleeps == [0.0]


def test_clear_accordian_is_discoverable_with_defaults():
    assert "clear_accordian" in themes.discover_effects()
    assert themes.DEMO_OVERRIDES["clear_accordian"]["kwargs"] == {"width": 19, "duration_ms": 2000}
    fields = {f["name"]: f for f in themes.effect_param_schema("clear_accordian")["fields"]}
    assert fields["width"] == {"name": "width", "kind": "number", "default": 19}
    assert fields["duration_ms"] == {"name": "duration_ms", "kind": "number", "default": 2000}
