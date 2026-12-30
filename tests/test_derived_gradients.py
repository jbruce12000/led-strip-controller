"""Gradients are derived from theme palette colors, not authored separately."""

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.test_ui_bootstrap import _browser_context, _default_responses, _script_body


def test_builtin_gradients_derive_from_palette():
    from scripts.pixelfx_web import themes

    for name, theme in themes.BUILTIN_THEMES.items():
        expected = themes.derive_gradients(theme["palette"])
        assert theme["gradients"] == expected, name
        assert theme["gradient"] == expected[0], name
        assert theme["gradient2"] == expected[1], name
        assert len(expected) == max(2, len(theme["palette"])), name


def test_normalize_theme_always_derives_gradients_from_palette():
    from scripts.pixelfx_web import themes

    cfg = themes.normalize_theme({
        "label": "Five",
        "palette": ["#ff0000", "#00ff00", "#0000ff", "#ffff00", "#00ffff"],
        "gradient": ["#111111", "#222222"],
        "gradient2": ["#333333", "#444444"],
    })
    expected = themes.derive_gradients(cfg["palette"])
    assert cfg["gradients"] == expected
    assert len(cfg["gradients"]) == 5
    assert cfg["gradient"] == expected[0] == ((255, 0, 0), (0, 255, 0))
    assert cfg["gradient2"] == expected[1] == ((0, 255, 0), (0, 0, 255))
    assert expected[-1] == ((0, 255, 255), (255, 0, 0))

    # Small palettes still produce two usable gradients.
    for palette, length in ((["#ff0000"], 2), (["#ff0000", "#0000ff"], 2)):
        small = themes.normalize_theme({"label": "Small", "palette": palette})
        assert len(small["gradients"]) == length
        assert all(c in small["palette"] for pair in small["gradients"] for c in pair)


def test_saved_theme_palette_edits_update_gradients(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXELFX_DB", str(tmp_path / "lights.db"))
    ws = importlib.reload(importlib.import_module("scripts.controller"))
    try:
        ws.init_db()
        created = ws.save_theme({
            "label": "Orchard",
            "palette": ["#ff0000", "#00ff00", "#0000ff"],
        })
        assert created["gradient"] == ((255, 0, 0), (0, 255, 0))
        assert created["gradient2"] == ((0, 255, 0), (0, 0, 255))
        assert len(created["gradients"]) == 3

        updated = ws.save_theme({
            "label": "Orchard Two",
            "palette": ["#112233", "#445566"],
            "gradient": ["#ff0000", "#00ff00"],  # ignored; derived from palette
        }, created["id"])
        expected = ws.derive_gradients(updated["palette"])
        assert updated["gradients"] == expected == [
            ((17, 34, 51), (68, 85, 102)),
            ((68, 85, 102), (17, 34, 51)),
        ]
        assert updated["gradient"] == expected[0]
        assert updated["gradient2"] == expected[1]
        assert ws.get_theme(created["id"])["gradients"] == expected
        assert ws.THEMES[created["id"]]["gradients"] == expected
    finally:
        ws.SCHEDULER.stop()
        ws.SIM.stop_current()


def test_rotated_theme_gradients_follow_rotated_palette():
    from scripts.pixelfx_web import strips, themes

    for name, theme in themes.THEMES.items():
        for step in (1, 2, 3, 4):
            view = strips._rotated_theme(theme, step)
            expected = themes.derive_gradients(view["palette"])
            assert view["gradients"] == expected, (name, step)
            assert view["gradient"] == expected[0], (name, step)
            assert view["gradient2"] == expected[1], (name, step)


def test_theme_editor_removes_gradient_controls_and_previews_derived_gradients():
    assert "thGradA" not in _script_body()
    ctx = _browser_context(_script_body(), _default_responses())

    payload = json.loads(ctx.eval("JSON.stringify(collectThemePayload())"))
    assert "gradient" not in payload
    assert "gradient2" not in payload
    assert "gradients" not in payload
    assert len(payload["palette"]) == 3

    bar = "document.getElementById('thPreview').querySelector('.theme-gradient-bar')"
    assert "linear-gradient(90deg, #8c1ed2, #ffd700, #00d25a)" in ctx.eval(f"{bar}.style.background")

    # Editing the first palette color via the circular wheel updates the derived preview.
    ctx.eval("ELEMENTS['thPalette'].children[0].children[0].onclick()")
    ctx.eval("document.body.children[0].querySelector('#cwHex').value = '#112233'")
    ctx.eval("document.body.children[0].querySelector('#cwHex')._listeners.input()")
    assert "linear-gradient(90deg, #112233, #ffd700, #00d25a)" in ctx.eval(f"{bar}.style.background")
    assert ctx.eval("JSON.stringify(collectThemePayload().palette[0])") == "[17,34,51]"
