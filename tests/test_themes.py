"""Theme remapping and effect parameter schema/coercion coverage."""

import importlib
import inspect
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def ws(tmp_path):
    os.environ["PIXELFX_DB"] = str(tmp_path / "lights.db")
    return importlib.reload(importlib.import_module("scripts.controller"))


def test_color_helpers(ws):
    assert ws._is_white_like((255, 250, 240))
    assert not ws._is_white_like((10, 20, 30))
    assert not ws._is_white_like("nope")
    assert ws._is_dark_like((0, 0, 0))
    assert not ws._is_dark_like((10, 20, 30))
    assert not ws._is_dark_like(None)

    theme = ws.THEMES[ws.DEFAULT_THEME]
    assert ws._themed_color_value("bg", (255, 255, 255), theme) == (255, 255, 255)
    assert ws._themed_color_value("color", (0, 0, 0), theme) == (0, 0, 0)
    assert ws._themed_color_value("color", (255, 255, 255), theme) == theme["neutral"]
    assert ws._themed_color_value("color", (10, 20, 30), theme) == theme["primary"]
    assert ws._themed_color_value("start_color", (10, 20, 30), theme) == theme["gradient"][0]
    assert ws._themed_color_value("from_color", (10, 20, 30), theme) == theme["gradient"][0]
    assert ws._themed_color_value("end_color", (10, 20, 30), theme) == theme["gradient"][1]
    assert ws._themed_color_value("to_color", (10, 20, 30), theme) == theme["gradient"][1]
    assert ws._themed_color_value("color_a", (10, 20, 30), theme) == theme["gradient2"][0]
    assert ws._themed_color_value("color_b", (10, 20, 30), theme) == theme["gradient2"][1]
    assert ws._themed_color_value("other", (255, 255, 255), theme) == theme["neutral"]
    assert ws._themed_color_value("other", (10, 20, 30), theme) == theme["primary"]
    assert ws._themed_color_value("color", "raw", theme) == "raw"

    theme_name = next(name for name in ws.THEMES if name != ws.DEFAULT_THEME)
    other = ws.THEMES[theme_name]
    assert ws._themed_colors_list("colors", [(1, 2, 3)] * 2, other) == list(other["palette"][:2])
    assert ws._themed_colors_list("colors", [(1, 2, 3)] * 8, other)[0] == other["palette_alt"][0]
    assert ws._themed_colors_list("explode_colors", [(1, 2, 3)] * 5, other)[0] == other["secondary"]
    assert ws._themed_colors_list("other_colors", [(1, 2, 3)] * 3, other) == [
        other["palette"][i % len(other["palette"])] for i in range(3)
    ]
    assert ws._themed_colors_list("colors", "raw", other) == "raw"


def test_apply_theme_to_spec(ws):
    spec = {"args": [(255, 255, 255)], "kwargs": {"colors": [(255, 0, 0)], "bg": (0, 0, 0)}}
    assert ws.apply_theme_to_spec(spec, ws.DEFAULT_THEME) == {
        "args": [(255, 255, 255)], "kwargs": {"colors": [(255, 0, 0)], "bg": (0, 0, 0)},
    }

    theme_name = next(name for name in ws.THEMES if name != ws.DEFAULT_THEME)
    theme = ws.THEMES[theme_name]
    themed = ws.apply_theme_to_spec(spec, theme_name, ws.effects.color_wipe)
    assert themed["args"][0] == theme["neutral"]
    assert themed["kwargs"]["colors"] == theme["palette"][:1]
    assert themed["kwargs"]["bg"] == (0, 0, 0)

    # Positional list of colors and keyword fallback color are remapped too.
    pos_spec = {"args": [[(255, 255, 255), (10, 10, 10)]], "kwargs": {"start_color": (255, 0, 0)}}
    pos_themed = ws.apply_theme_to_spec(pos_spec, theme_name, ws.effects.bounce)
    assert pos_themed["args"][0] == [theme["palette"][0], theme["palette"][1]]
    assert pos_themed["kwargs"]["start_color"] == theme["gradient"][0]

    kw_list = ws.apply_theme_to_spec({"kwargs": {"explode_colors": [(1, 2, 3)]}}, theme_name)
    assert kw_list["kwargs"]["explode_colors"] == [theme["secondary"]]
    kw_colors = ws.apply_theme_to_spec({"kwargs": {"colors": [(1, 2, 3)]}}, theme_name)
    assert kw_colors["kwargs"]["colors"] == theme["palette"][:1]


def test_effect_param_schema_and_coercion(ws, monkeypatch):
    assert ws.effect_param_schema("clear") == {}
    assert ws.effect_param_schema("not_an_effect") == {}
    assert "blink" in ws.effect_param_schema()
    assert {f["name"] for f in ws.effect_param_schema("blink")["fields"]} >= {"color", "times"}

    def custom(pixels, color=(255, 255, 255), reverse=False, speed=1.0, mode="a", extra=(0, 0, 0), *args):
        return None

    monkeypatch.setattr(ws.themes.effects, "custom", custom, raising=False)
    monkeypatch.setitem(ws.themes.EXTRA_DEMOS, "custom_extra", {"func": "custom"})
    try:
        fields = {f["name"]: f["kind"] for f in ws.effect_param_schema("custom_extra")["fields"]}
        assert fields == {"color": "color", "reverse": "boolean", "speed": "number", "mode": "text", "extra": "color"}
        assert "custom_extra" in ws.discover_effects()

        assert ws.coerce_effect_params("custom_extra", "not a dict") == {}
        assert ws.coerce_effect_params("missing", {"color": "bad"}) == {}
        assert ws.coerce_effect_params("custom", {
            "color": "#ff0000", "reverse": "yes", "speed": "2.5", "mode": "fast",
            "extra": "10,20,30", "unknown": "ignored", "speed_bad": "x",
        }) == {"color": (255, 0, 0), "reverse": True, "speed": 2.5, "mode": "fast", "extra": (10, 20, 30)}
        assert ws.coerce_effect_params("custom", {"color": "not-a-color", "speed": "bad"}) == {"color": "not-a-color"}
        assert ws.coerce_effect_params("custom", {"extra": [(1, 2, 3), "4,5,6"]}) == {"extra": [(1, 2, 3), (4, 5, 6)]}
        assert ws.coerce_effect_params("custom", {"color": [999, -5, 10]}) == {"color": (255, 0, 10)}
    finally:
        monkeypatch.delitem(ws.themes.EXTRA_DEMOS, "custom_extra")
        monkeypatch.delattr(ws.themes.effects, "custom")
