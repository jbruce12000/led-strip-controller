"""clear_push effect: push currently displayed pixels off the strip to black."""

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


@pytest.mark.parametrize("direction,expected_reverse", [
    ("right", False),
    ("ltr", False),
    ("out", False),
    ("left", True),
    ("rtl", True),
    ("in", True),
])
def test_clear_push_shifts_pixels_off_strip(monkeypatch, direction, expected_reverse):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    initial = [(i * 40 + 10, i * 20, 255 - i * 30) for i in range(6)]
    strip = CaptureStrip(initial)

    effects.clear_push(strip, direction=direction)

    assert len(strip.frames) == len(initial)
    assert sum(sleeps) == pytest.approx(5.0)

    expected = list(initial)
    for frame in strip.frames:
        expected = (expected[1:] + [colors.BLACK]) if expected_reverse else ([colors.BLACK] + expected[:-1])
        assert frame == expected
    assert strip.frames[-1] == [colors.BLACK] * len(initial)


def test_clear_push_random_direction_uses_both_sides(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    initial = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    choices = iter([False, True])
    monkeypatch.setattr(effects.random, "choice", lambda _seq: next(choices))

    first_frames = []
    for _ in range(2):
        strip = CaptureStrip(initial)
        effects.clear_push(strip)
        first_frames.append(strip.frames[0])
        assert strip.frames[-1] == [colors.BLACK] * 4

    assert first_frames == [
        [colors.BLACK, (255, 0, 0), (0, 255, 0), (0, 0, 255)],
        [(0, 255, 0), (0, 0, 255), (255, 255, 0), colors.BLACK],
    ]
    assert sum(sleeps) == pytest.approx(10.0)


def test_clear_push_custom_duration_empty_strip_and_invalid_direction(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    empty = CaptureStrip([])
    effects.clear_push(empty)
    assert empty.frames == []
    assert sleeps == []

    strip = CaptureStrip([(10, 20, 30)] * 5)
    effects.clear_push(strip, duration_ms=1000, direction="right")
    assert len(strip.frames) == 5
    assert sum(sleeps) == pytest.approx(1.0)

    sleeps.clear()
    strip2 = CaptureStrip([(40, 50, 60)] * 4)
    effects.clear_push(strip2, duration_ms=-100, direction="left")
    assert all(s == 0.0 for s in sleeps)
    assert strip2.frames[-1] == [colors.BLACK] * 4

    with pytest.raises(ValueError):
        effects.clear_push(CaptureStrip([(1, 2, 3)] * 3), direction="up")


def test_clear_push_is_discoverable_with_defaults():
    assert "clear_push" in themes.discover_effects()
    assert themes.DEMO_OVERRIDES["clear_push"]["kwargs"] == {"duration_ms": 5000, "direction": "random"}
    fields = {f["name"]: f for f in themes.effect_param_schema("clear_push")["fields"]}
    assert fields["duration_ms"] == {"name": "duration_ms", "kind": "number", "default": 5000}
    assert fields["direction"] == {"name": "direction", "kind": "text", "default": "random"}
