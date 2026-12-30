"""Multiple gradients (2-color, 3-color, and full palette) derived from palette colors."""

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
        assert len(expected) == 2 * max(2, len(theme["palette"])) + 1, name
        assert {len(g) for g in expected} >= {2, 3, max(2, len(theme["palette"])) + 1}, name
        assert all(c in theme["palette"] for g in expected for c in g), name


def test_normalize_theme_derives_two_three_and_full_color_gradients():
    from scripts.pixelfx_web import themes

    cfg = themes.normalize_theme({
        "label": "Five",
        "palette": ["#ff0000", "#00ff00", "#0000ff", "#ffff00", "#00ffff"],
        "gradient": ["#111111", "#222222"],
        "gradient2": ["#333333", "#444444"],
    })
    expected = themes.derive_gradients(cfg["palette"])
    assert cfg["gradients"] == expected
    red, green, blue, yellow, cyan = cfg["palette"]
    # 5 adjacent 2-color pairs
    assert expected[:5] == [
        (red, green), (green, blue), (blue, yellow), (yellow, cyan), (cyan, red),
    ]
    # 5 consecutive 3-color triples
    assert expected[5:10] == [
        (red, green, blue), (green, blue, yellow), (blue, yellow, cyan),
        (yellow, cyan, red), (cyan, red, green),
    ]
    # full palette gradient, looping back to the first color
    assert expected[-1] == (red, green, blue, yellow, cyan, red)
    assert cfg["gradient"] == expected[0] == (red, green)
    assert cfg["gradient2"] == expected[1] == (green, blue)

    # Small palettes still produce usable 2-color and full-palette gradients.
    for palette in (["#ff0000"], ["#ff0000", "#0000ff"]):
        small = themes.normalize_theme({"label": "Small", "palette": palette})
        assert len(small["gradients"]) >= 3
        assert all(len(g) >= 2 for g in small["gradients"])
        assert all(c in small["palette"] for g in small["gradients"] for c in g)


def test_saved_theme_palette_edits_update_gradients(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXELFX_DB", str(tmp_path / "lights.db"))
    ws = importlib.reload(importlib.import_module("scripts.controller"))
    try:
        ws.init_db()
        created = ws.save_theme({
            "label": "Orchard",
            "palette": ["#ff0000", "#00ff00", "#0000ff"],
        })
        r, g, b = (255, 0, 0), (0, 255, 0), (0, 0, 255)
        assert created["gradient"] == (r, g)
        assert created["gradient2"] == (g, b)
        assert created["gradients"] == [
            (r, g), (g, b), (b, r),
            (r, g, b), (g, b, r), (b, r, g),
            (r, g, b, r),
        ]

        updated = ws.save_theme({
            "label": "Orchard Two",
            "palette": ["#112233", "#445566"],
            "gradient": ["#ff0000", "#00ff00"],  # ignored; derived from palette
        }, created["id"])
        a, c = (17, 34, 51), (68, 85, 102)
        expected = ws.derive_gradients(updated["palette"])
        assert updated["gradients"] == expected == [
            (a, c), (c, a), (a, c, a),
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


def test_theme_editor_removes_gradient_controls_and_previews_all_derived_gradients():
    assert "thGradA" not in _script_body()
    ctx = _browser_context(_script_body(), _default_responses())

    payload = json.loads(ctx.eval("JSON.stringify(collectThemePayload())"))
    assert "gradient" not in payload
    assert "gradient2" not in payload
    assert "gradients" not in payload
    assert len(payload["palette"]) == 3

    backgrounds = json.loads(ctx.eval(
        "JSON.stringify(Array.from(document.getElementById('thPreview')"
        ".querySelectorAll('.theme-gradient-bar')).map(b => b.style.background))"
    ))
    purple, gold, green = "#8c1ed2", "#ffd700", "#00d25a"
    assert len(backgrounds) == 7  # 3 pairs + 3 triples + 1 full palette
    assert backgrounds == [
        f"linear-gradient(90deg, {purple}, {gold})",
        f"linear-gradient(90deg, {gold}, {green})",
        f"linear-gradient(90deg, {green}, {purple})",
        f"linear-gradient(90deg, {purple}, {gold}, {green})",
        f"linear-gradient(90deg, {gold}, {green}, {purple})",
        f"linear-gradient(90deg, {green}, {purple}, {gold})",
        f"linear-gradient(90deg, {purple}, {gold}, {green}, {purple})",
    ]

    # Editing the first palette color via the circular wheel updates all previews.
    ctx.eval("ELEMENTS['thPalette'].children[0].children[0].onclick()")
    ctx.eval("document.body.children[0].querySelector('#cwHex').value = '#112233'")
    ctx.eval("document.body.children[0].querySelector('#cwHex')._listeners.input()")
    updated = json.loads(ctx.eval(
        "JSON.stringify(Array.from(document.getElementById('thPreview')"
        ".querySelectorAll('.theme-gradient-bar')).map(b => b.style.background))"
    ))
    assert updated[0] == f"linear-gradient(90deg, #112233, {gold})"
    assert updated[3] == f"linear-gradient(90deg, #112233, {gold}, {green})"
    assert updated[-1] == f"linear-gradient(90deg, #112233, {gold}, {green}, #112233)"
    assert ctx.eval("JSON.stringify(collectThemePayload().palette[0])") == "[17,34,51]"
