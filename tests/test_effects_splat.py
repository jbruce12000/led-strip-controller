"""Brightness gradient behavior for the splat effect."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pixelfx import effects


class FakeStrip:
    def __init__(self, n):
        self.pixels = [(0, 0, 0)] * n
        self.shows = 0

    def __len__(self):
        return len(self.pixels)

    def __getitem__(self, index):
        return self.pixels[index]

    def __setitem__(self, index, color):
        self.pixels[index] = tuple(color)

    def show(self):
        self.shows += 1


def test_splat_is_bright_at_center_and_dark_at_edges(monkeypatch):
    strip = FakeStrip(25)
    monkeypatch.setattr(effects.random, "choice", lambda palette: palette[0])
    monkeypatch.setattr(effects.random, "randrange", lambda n: 12)
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)

    color = (255, 0, 0)
    effects.splat(strip, width=20, colors=[color], count=1, gap_ms=0, steps=20)

    center = strip[12]
    mid = strip[7]
    edge = strip[2]
    assert center == color
    assert sum(center) > sum(mid) > sum(edge)
    assert sum(center) >= 8 * sum(edge)  # strong light/dark contrast
    assert strip[22] == edge  # symmetric falloff on the other side
    assert strip[0] == (0, 0, 0)  # pixels outside the splat are untouched
    assert strip.shows == 21

    brightness = [sum(strip[i]) for i in range(12, 23)]
    assert brightness == sorted(brightness, reverse=True)


def test_splat_gradient_applies_across_the_strip(monkeypatch):
    strip = FakeStrip(21)
    monkeypatch.setattr(effects.random, "choice", lambda palette: palette[0])
    monkeypatch.setattr(effects.random, "randrange", lambda n: 0)
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)

    color = (255, 215, 0)
    effects.splat(strip, width=10, colors=[color], count=1, gap_ms=0, steps=5)

    assert strip[0] == color
    assert sum(strip[5]) <= sum(color) // 4
    assert sum(strip[6]) == 0  # splat doesn't wrap past the edge of the strip
