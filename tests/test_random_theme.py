"""Coolors-style random palette generation and random theme creation."""

import colorsys
import importlib
import os
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.pixelfx_web import random_palette as rp
from scripts.pixelfx_web import themes as themes_mod

from tests.test_theme_adherence import LEGACY_COLORS, _hue as _hue_deg, _hue_distance, allowed_hues


@pytest.fixture
def ws(tmp_path):
    os.environ["PIXELFX_DB"] = str(tmp_path / "lights.db")
    module = importlib.reload(importlib.import_module("scripts.controller"))
    module.init_db()
    yield module
    module.SCHEDULER.stop()
    module.SIM.stop_current()


def _hue(rgb):
    h, _s, _v = colorsys.rgb_to_hsv(*(c / 255.0 for c in rgb))
    return h * 360.0


def _hue_diff(a, b):
    diff = abs(a - b) % 360
    return min(diff, 360 - diff)


def test_normalize_harmony_aliases():
    assert rp.normalize_harmony("split-complementary") == "SPLIT_COMPLEMENTARY"
    assert rp.normalize_harmony("SPLIT_COMP") == "SPLIT_COMPLEMENTARY"
    assert rp.normalize_harmony("monochromatic") == "MONO"
    assert rp.normalize_harmony("nonsense") == "AUTO"
    assert set(rp.RANDOM_HARMONIES) >= {
        "AUTO", "MONO", "ANALOGOUS", "COMPLEMENTARY", "SPLIT_COMPLEMENTARY",
        "TRIADIC", "TETRADIC", "SQUARE",
    }


@pytest.mark.parametrize("method,offsets", [
    ("mono", (0,)),
    ("complementary", (0, 180)),
    ("split_complementary", (0, 220, 140)),
    ("triadic", (0, 120, 240)),
    ("tetradic", (0, 60, 180, 240)),
    ("square", (0, 90, 180, 270)),
])
def test_harmony_hue_offsets_and_saturation_brightness_jitter(method, offsets):
    seed = (200, 40, 40)
    base_h, base_s, base_b = rp._rgb_to_hsb(seed)
    palette = rp.random_palette(5, method=method, locked=[seed, None, None, None, None],
                                rng=random.Random(42))
    assert palette[0] == seed
    for color in palette[1:]:
        assert any(_hue_diff(_hue(color), base_h + off) <= 1.0 for off in offsets)
        _h, s, b = rp._rgb_to_hsb(color)
        # Jitter ±40 (or ±50 for MONO), reflected back into [0, 100].
        jitter = 50 if method == "mono" else 40
        assert abs(s - base_s) <= jitter + 1
        assert abs(b - base_b) <= jitter + 1


def test_analogous_hue_stays_within_jitter_of_seed():
    seed = (200, 40, 40)
    base_h = rp._rgb_to_hsb(seed)[0]
    palette = rp.random_palette(5, method="analogous", locked=[seed], rng=random.Random(17))
    assert palette[0] == seed
    for color in palette[1:]:
        assert _hue_diff(_hue(color), base_h) <= 41.0


def test_locked_slots_are_preserved_positionally_and_deterministically():
    fixed = [(255, 0, 0), (0, 255, 0)]
    locked = [None, "#ff0000", None, "0,255,0", None]
    a = rp.random_palette(5, method="triadic", locked=locked, rng=random.Random(9))
    b = rp.random_palette(5, method="triadic", locked=locked, rng=random.Random(9))
    assert a == b
    assert a[1] == fixed[0] and a[3] == fixed[1]
    assert len({c for i, c in enumerate(a) if i not in (1, 3)}) >= 2

    # Compact list of locked colors fills from the front.
    compact = rp.random_palette(4, method="square", locked=["#112233", "#445566"],
                                rng=random.Random(9))
    assert compact[:2] == [(17, 34, 51), (68, 85, 102)]
    assert len(compact) == 4

    # Different seeds produce different palettes.
    other = rp.random_palette(5, method="triadic", locked=locked, rng=random.Random(10))
    assert other != a


def test_auto_filters_by_coolors_ciede2000_threshold(monkeypatch):
    near = (130, 90, 50)
    far = (250, 250, 250)
    locked = (120, 80, 40)
    assert rp.color_distance(near, locked) > 0.7
    assert rp.color_distance(far, locked) <= 0.7

    sequence = iter([far] * 5 + [near] * 5)
    monkeypatch.setattr(rp, "_random_hsb_color", lambda rng: next(sequence))
    palette = rp.random_palette(2, method="auto", locked=[locked, None],
                                rng=random.Random(1))
    assert palette == [locked, near]


def test_random_theme_config_derives_full_theme():
    locked = ["#ff0000", None, None, None, None]
    cfg = rp.random_theme_config(method="triadic", locked=locked, rng=random.Random(5))
    assert set(cfg) == set(themes_mod.THEME_CONFIG_KEYS)
    assert cfg["palette"][0] == (255, 0, 0)
    assert len(cfg["palette"]) == 5
    assert len(cfg["palette_alt"]) >= 6
    assert all(c in cfg["palette"] for c in cfg["palette_alt"])
    assert cfg["gradient"] == (cfg["primary"], cfg["secondary"])
    assert cfg["gradient2"] == (cfg["secondary"], cfg["tertiary"])
    assert min(cfg["neutral"]) >= 240
    assert "Random Triadic" in cfg["label"] and "#FF0000" in cfg["label"]
    assert all(isinstance(v, tuple) for k, v in cfg.items()
               if k in themes_mod.THEME_COLOR_KEYS or k in themes_mod.THEME_GRADIENT_KEYS)


def test_create_random_theme_persists_and_follows_theme(ws, monkeypatch):
    before = len(ws.list_themes())
    created = ws.create_random_theme({
        "method": "split-complementary",
        "locked": ["#ff0000", None, None, None, None],
    })
    assert created["is_builtin"] is False
    assert created["palette"][0] == (255, 0, 0)
    assert len(created["palette"]) == 5
    assert created["id"] in ws.THEMES
    assert len(ws.list_themes()) == before + 1
    assert ws.get_theme(created["id"])["palette"] == created["palette"]

    # Effects using the new theme stay on its colors.
    monkeypatch.setattr(ws.effects, "_sleep", lambda _s: None)
    random.seed(7)
    seen = set()
    ws.strips.run_effect(ws.WebStrip(12, lambda frame: seen.update(frame)),
                         "rainbow", theme_name=created["id"])
    theme = ws.THEMES[created["id"]]
    hues = allowed_hues(theme)
    assert not (seen & (set(LEGACY_COLORS) - {
        c for key in ("palette", "palette_alt", "gradient", "gradient2",
                      "primary", "secondary", "tertiary", "accent", "neutral")
        for c in ([theme[key]] if not (theme[key] and isinstance(theme[key][0], (tuple, list)))
                  else theme[key])
    }))
    for color in seen:
        h, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in color))
        if s > 0.6 and v > 0.35:
            assert min(_hue_distance(h * 360, allowed) for allowed in hues) <= 45
