"""Theme editor persistence: built-in seeding and DB-backed custom themes."""

import importlib
import os
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def ws(tmp_path):
    os.environ["PIXELFX_DB"] = str(tmp_path / "lights.db")
    module = importlib.reload(importlib.import_module("scripts.controller"))
    module.init_db()
    yield module
    module.SCHEDULER.stop()
    module.SIM.stop_current()


def test_builtin_themes_seeded_into_db(ws):
    from_db = {t["id"]: t for t in ws.list_themes()}
    assert set(from_db) == set(ws.BUILTIN_THEMES)
    for theme_id, builtin in ws.BUILTIN_THEMES.items():
        assert from_db[theme_id]["is_builtin"] is True
        assert from_db[theme_id]["label"] == builtin["label"]
        for key in ws.THEME_CONFIG_KEYS:
            assert from_db[theme_id][key] == builtin[key]
        assert all(
            ws.THEMES[theme_id][k] == from_db[theme_id][k] for k in ws.THEME_CONFIG_KEYS
        )

    # Re-initializing an existing DB must preserve user edits to built-in themes.
    updated = ws.save_theme({"label": "Halloween Deluxe"}, "halloween")
    assert updated["label"] == "Halloween Deluxe"
    ws.init_db()
    assert ws.get_theme("halloween")["label"] == "Halloween Deluxe"
    assert ws.THEMES["halloween"]["label"] == "Halloween Deluxe"


def test_custom_theme_crud_and_catalog_sync(ws):
    payload = {
        "label": "Neon Sunset",
        "primary": "#ff2a6d",
        "secondary": "30, 220, 255",
        "tertiary": [255, 230, 40],
        "accent": "#ffe9a8",
        "neutral": "#fff5e6",
        "palette": ["#ff2a6d", "#1edcff", "#ffe628"],
    }
    created = ws.save_theme(payload)
    assert created["id"] == "neon_sunset"
    assert created["is_builtin"] is False
    assert created["primary"] == (255, 42, 109)
    assert created["secondary"] == (30, 220, 255)
    assert created["tertiary"] == (255, 230, 40)
    assert created["palette"] == [(255, 42, 109), (30, 220, 255), (255, 230, 40)]
    assert len(created["palette_alt"]) >= 6
    assert created["gradient"] == (created["primary"], created["secondary"])
    assert created["gradient2"] == (created["secondary"], created["tertiary"])

    # Active catalog, sequence validation, and effect execution all see the custom theme.
    assert "neon_sunset" in ws.THEMES
    spec = ws.apply_theme_to_spec({"args": [(200, 200, 200)]}, "neon_sunset", ws.effects.color_wipe)
    assert spec["args"][0] == created["primary"]
    items = ws.normalize_sequence_items([{"kind": "effect", "effect": "rainbow", "theme": "neon_sunset"}])
    assert items[0]["theme"] == "neon_sunset"

    from pixelfx import colors
    with colors.use_theme(ws.THEMES["neon_sunset"]["palette_alt"]):
        assert colors.wheel(0) == created["primary"]

    # Updating keeps the same id; a duplicate label gets a distinct id.
    edited = ws.save_theme({"label": "Neon Sunset II", "primary": "#112233"}, "neon_sunset")
    assert edited["id"] == "neon_sunset" and edited["label"] == "Neon Sunset II"
    assert edited["primary"] == (17, 34, 51)
    assert ws.THEMES["neon_sunset"]["primary"] == (17, 34, 51)

    duplicate = ws.save_theme({"label": "Neon Sunset"})
    assert duplicate["id"] == "neon_sunset_2"
    assert len(ws.list_themes()) == len(ws.BUILTIN_THEMES) + 2

    assert ws.delete_theme("neon_sunset") is True
    assert ws.get_theme("neon_sunset") is None
    assert "neon_sunset" not in ws.THEMES
    assert ws.delete_theme("neon_sunset") is False
    with pytest.raises(ValueError):
        ws.delete_theme("classic")

    # Reset restores a built-in theme from themes.py.
    assert ws.reset_theme("ocean")["label"] == ws.BUILTIN_THEMES["ocean"]["label"]
    assert ws.THEMES["ocean"]["label"] == ws.BUILTIN_THEMES["ocean"]["label"]
    assert ws.reset_theme("neon_sunset") is None


def test_custom_theme_effects_stay_on_palette(ws, monkeypatch):
    ws.save_theme({
        "label": "Citrus",
        "primary": (255, 200, 0),
        "secondary": (120, 255, 0),
        "tertiary": (255, 100, 60),
        "palette": [(255, 200, 0), (120, 255, 0), (255, 100, 60)],
    })
    monkeypatch.setattr(ws.effects, "_sleep", lambda _s: None)
    random.seed(11)
    seen = set()
    ws.strips.run_effect(ws.WebStrip(12, lambda frame: seen.update(frame)), "rainbow", theme_name="citrus")
    assert any(c in seen for c in ws.THEMES["citrus"]["palette"])
    # No classic blue/purple leak from the default wheel.
    assert (0, 0, 255) not in seen
    assert (128, 0, 128) not in seen
