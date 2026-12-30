"""clear_sweep effect: sweep pixels off to black from one side to the other."""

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


def _cleared_order(initial, frames):
    order = []
    prev = initial
    for frame in frames:
        changed = [i for i, (before, after) in enumerate(zip(prev, frame)) if before != after]
        assert len(changed) == 1
        idx = changed[0]
        assert frame[idx] == colors.BLACK
        order.append(idx)
        prev = frame
    return order


@pytest.mark.parametrize("direction,expected_reverse", [
    ("right", False),
    ("ltr", False),
    ("out", False),
    ("left", True),
    ("rtl", True),
    ("in", True),
])
def test_clear_sweep_explicit_directions(monkeypatch, direction, expected_reverse):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    initial = [(i * 10 + 10, 60, 200) for i in range(10)]
    strip = CaptureStrip(initial)

    effects.clear_sweep(strip, direction=direction)

    expected = list(range(len(initial) - 1, -1, -1)) if expected_reverse else list(range(len(initial)))
    assert _cleared_order(initial, strip.frames) == expected
    assert sum(sleeps) == pytest.approx(5.0)
    assert strip.frames[-1] == [colors.BLACK] * len(initial)


def test_clear_sweep_random_direction_uses_both_sides(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    initial = [(255, 100, 0)] * 8
    seen = set()
    choices = iter([False, True])
    monkeypatch.setattr(effects.random, "choice", lambda seq: next(choices))

    for _ in range(2):
        strip = CaptureStrip(initial)
        effects.clear_sweep(strip)
        seen.add(tuple(_cleared_order(initial, strip.frames)))

    assert seen == {tuple(range(8)), tuple(range(7, -1, -1))}
    assert sum(sleeps) == pytest.approx(10.0)


def test_clear_sweep_custom_duration_empty_strip_and_invalid_direction(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)

    empty = CaptureStrip([])
    effects.clear_sweep(empty)
    assert empty.frames == []
    assert sleeps == []

    strip = CaptureStrip([(0, 255, 0)] * 5)
    effects.clear_sweep(strip, duration_ms=1000, direction="right")
    assert len(strip.frames) == 5
    assert sum(sleeps) == pytest.approx(1.0)

    sleeps.clear()
    strip2 = CaptureStrip([(0, 0, 255)] * 4)
    effects.clear_sweep(strip2, duration_ms=-100, direction="left")
    assert all(s == 0.0 for s in sleeps)
    assert strip2.frames[-1] == [colors.BLACK] * 4

    with pytest.raises(ValueError):
        effects.clear_sweep(CaptureStrip([(1, 2, 3)] * 3), direction="sideways")


def test_clear_sweep_is_discoverable_with_5s_random_default():
    assert "clear_sweep" in themes.discover_effects()
    assert themes.DEMO_OVERRIDES["clear_sweep"]["kwargs"] == {"duration_ms": 5000, "direction": "random"}
    fields = {f["name"]: f for f in themes.effect_param_schema("clear_sweep")["fields"]}
    assert fields["duration_ms"] == {"name": "duration_ms", "kind": "number", "default": 5000}
    assert fields["direction"] == {"name": "direction", "kind": "text", "default": "random"}
