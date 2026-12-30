"""Slinky effect: coiling spring bands with a traveling compression wave."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pixelfx import colors, effects
from scripts.pixelfx_web import themes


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


def _bright_runs(frame, threshold=25):
    runs = []
    start = None
    for i, color in enumerate(frame):
        lit = sum(color[:3]) > threshold
        if lit and start is None:
            start = i
        elif not lit and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(frame) - 1))
    return runs


def test_slinky_draws_distinct_coil_bands(monkeypatch):
    strip = CaptureStrip(60)
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)
    palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]

    effects.slinky(strip, colors=palette, coils=8, stretch=0.5, steps=1, wait=0)

    frame = strip.frames[0]
    runs = _bright_runs(frame)
    assert len(runs) == 8, runs
    assert all(end >= start for start, end in runs)
    # Dark gaps between adjacent coils, like a real spring.
    for (_, end), (next_start, _) in zip(runs, runs[1:]):
        assert next_start > end + 1
        assert sum(frame[end + 1]) == 0
    # Each coil uses a palette color (with a neutral metallic highlight).
    lit = {tuple(c) for c in frame if sum(c) > 0}
    assert lit & set(palette)
    assert all(max(c) <= 255 and min(c) >= 0 for c in lit)


def test_slinky_compresses_and_walks_across_frames(monkeypatch):
    strip = CaptureStrip(60)
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)

    effects.slinky(strip, colors=[(255, 0, 0)], coils=8, stretch=0.65,
                   steps=61, wait=0, cycles=1, direction="right")

    assert len(strip.frames) == 61
    assert len(set(map(tuple, strip.frames))) > 40  # continuous motion

    centers = []
    for frame in strip.frames:
        runs = _bright_runs(frame)
        centers.append(sum((a + b) / 2.0 for a, b in runs) / len(runs))
    # The whole spring walks toward the far end and back to its starting pose.
    assert max(centers) - min(centers) >= 8
    assert abs(centers[-1] - centers[0]) < 2  # one frame short of a full cycle

    # Coil spacing changes as the compression wave passes through the spring.
    spacings = [
        runs[4][0] - runs[3][0]
        for frame in strip.frames
        if (runs := _bright_runs(frame)) and len(runs) >= 5
    ]
    assert max(spacings) - min(spacings) >= 2


def test_slinky_direction_and_short_strips(monkeypatch):
    monkeypatch.setattr(effects, "_sleep", lambda _s: None)

    right = CaptureStrip(40)
    effects.slinky(right, colors=[(255, 0, 0)], coils=6, steps=20, wait=0, direction="right")
    left = CaptureStrip(40)
    effects.slinky(left, colors=[(255, 0, 0)], coils=6, steps=20, wait=0, direction="left")
    assert right.frames[5] != left.frames[5]

    tiny = CaptureStrip(1)
    effects.slinky(tiny, coils=9, steps=2, wait=0)
    assert tiny.frames and len(tiny.frames[0]) == 1

    with colors.use_theme([(10, 20, 30), (200, 100, 50)], neutral=(255, 244, 229)):
        themed = CaptureStrip(30)
        effects.slinky(themed, steps=4, wait=0)
        seen = {c for frame in themed.frames for c in frame}
        assert (10, 20, 30) in seen or (200, 100, 50) in seen
        assert not (seen & {(255, 0, 0), (0, 255, 0), (0, 0, 255)})


def test_slinky_default_is_three_full_out_and_back_cycles(monkeypatch):
    sleeps = []
    monkeypatch.setattr(effects, "_sleep", sleeps.append)
    strip = CaptureStrip(60)
    effects.slinky(strip)
    assert len(strip.frames) == 360
    assert len(sleeps) == 360
    assert all(s == 0.03 for s in sleeps)
    assert sum(sleeps) >= 10.0

    override = themes.DEMO_OVERRIDES["slinky"]["kwargs"]
    assert override["cycles"] == 3
    assert override["steps"] * override["wait"] == sum(sleeps)

    # Track the spring's center of mass: three round trips = three visits to
    # each end of the strip, returning near the starting pose.
    centers = [
        sum((a + b) / 2.0 for a, b in _bright_runs(frame)) / len(_bright_runs(frame))
        for frame in strip.frames
    ]
    lo, hi = min(centers), max(centers)

    def clusters(flags):
        count, active = 0, False
        for lit in flags:
            if lit and not active:
                count += 1
                active = True
            elif not lit:
                active = False
        return count

    assert clusters([c >= hi - 0.5 for c in centers]) == 3
    assert clusters([c <= lo + 0.5 for c in centers]) == 3
    assert hi - lo >= 8
    assert abs(centers[-1] - centers[0]) < 2


def test_slinky_is_discoverable_and_has_demo_override():
    assert "slinky" in themes.discover_effects()
    assert "slinky" in themes.DEMO_OVERRIDES
    assert themes.effect_param_schema("slinky")["fields"]
