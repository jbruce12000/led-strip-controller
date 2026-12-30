"""Simple web simulator for pixelfx effects using a MockStrip-like in-memory strip.

Run:
    ./venv/bin/python scripts/controller.py

Then open:
    http://localhost:8765

Set PORT=<port> to override the default port.
Set HOST=<ip> to override the bind address (defaults to 0.0.0.0, auto-detected for display).
Physical LED output is opt-in per controller ("Enable physical hardware output") and safely
falls back to the browser preview when drivers or hardware are unavailable.
Saved sequences are stored in a local SQLite database at ./db/lights.db.
Set PIXELFX_DB=<path> to override the database location.

The implementation lives in scripts/pixelfx_web/. This module is the entry point and
re-exports the public API so existing imports and monkeypatches keep working.
"""

from __future__ import annotations

import importlib
import os
import socket
import sys
import types
from http.server import ThreadingHTTPServer

# Allow running from the project root or directly from scripts/ without installing
_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (os.path.dirname(_SCRIPTS_DIR), _SCRIPTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from pixelfx import colors, effects
from pixelfx.utils import MockStrip

from pixelfx_web import config, db, hardware, http_handler, random_palette, simulator, strips, themes, ui

# Reload submodules so importlib.reload(scripts.controller) resets all state
# (DB_PATH, SIM, SCHEDULER, ...) just as the single-file version did.
for _mod in (config, random_palette, themes, db, hardware, strips, simulator, http_handler, ui):
    importlib.reload(_mod)

# Re-exports: name -> owning module. Rebinding a name on scripts.controller
# (for example in tests) updates the owning module too, so submodules see it.
_OWNERS: dict[str, types.ModuleType] = {}

_EXPORTS = {
    config: ("NUM_PIXELS",),
    ui: ("HTML",),
    themes: (
        "THEMES", "BUILTIN_THEMES", "DEFAULT_THEME", "DEMO_OVERRIDES", "EXTRA_DEMOS", "_HIDDEN_EFFECTS",
        "THEME_COLOR_KEYS", "THEME_LIST_KEYS", "THEME_GRADIENT_KEYS", "THEME_GRADIENTS_KEY",
        "THEME_CONFIG_KEYS", "derive_gradients",
        "RANDOM_HARMONIES", "HARMONY_HUE_OFFSETS", "normalize_harmony", "color_distance",
        "random_palette", "random_theme_config",
        "theme_slug", "normalize_theme", "sync_from_records", "_parse_color",
        "discover_effects", "effect_param_schema", "coerce_effect_params",
        "apply_theme_to_spec", "_is_white_like", "_is_dark_like",
        "_themed_color_value", "_themed_colors_list",
    ),
    db: (
        "DB_PATH", "STRIP_DEFAULTS", "GROUP_DEFAULTS", "GROUP_COLUMNS", "STRIP_COLUMNS",
        "VALID_PIXEL_ORDERS", "VALID_CHIPSETS", "VALID_HARDWARE_BACKENDS",
        "_db_connect", "_db", "init_db", "_now_iso", "linked_strip_group",
        "group_hours_active", "normalize_group", "list_groups", "get_group",
        "get_group_for_strip", "save_group", "delete_group",
        "normalize_sequence_items", "list_sequences", "get_sequence", "save_sequence",
        "delete_sequence", "reorder_sequences", "import_sequences",
        "normalize_strip", "list_strips", "get_strip", "get_active_strip",
        "save_strip", "set_active_strip", "delete_strip",
        "list_themes", "get_theme", "sync_themes", "save_theme", "delete_theme", "reset_theme",
        "generate_random_theme", "create_random_theme",
    ),
    hardware: (
        "HardwareOutput", "clear_hardware_output", "test_hardware",
        "_neopixel_pin", "_make_neopixel_driver", "_make_ws281x_driver",
    ),
    strips: (
        "StopEffect", "WebStrip", "MirroredStrip", "MultiMirroredStrip",
        "run_effect", "_interruptible_sleep", "_ORIGINAL_EFFECT_SLEEP",
        "_SLEEP_STATE", "_dispatch_effect_sleep",
    ),
    simulator: ("_StreamClient", "Simulator", "SIM", "ScheduleManager", "SCHEDULER"),
    http_handler: ("Handler",),
}
for _owner, _names in _EXPORTS.items():
    for _name in _names:
        globals()[_name] = getattr(_owner, _name)
        _OWNERS[_name] = _owner


class _ControllerModule(types.ModuleType):
    """Forward rebindings on scripts.controller to the module that owns the name."""

    def __setattr__(self, name, value):
        owner = _OWNERS.get(name)
        if owner is not None:
            setattr(owner, name, value)
        super().__setattr__(name, value)


sys.modules[__name__].__class__ = _ControllerModule


def _detect_local_ip() -> str:
    """Best-effort LAN IP detection without sending data."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip:
                return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def main():
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST")
    if not host:
        # Auto-configure: bind to all interfaces so the UI is reachable locally and on LAN.
        host = "0.0.0.0"
    db.init_db()
    simulator.SCHEDULER.start()
    server = ThreadingHTTPServer((host, port), http_handler.Handler)
    display_host = _detect_local_ip() if host == "0.0.0.0" else host
    print(f"pixelfx web simulator running at http://{display_host}:{port}")
    if host == "0.0.0.0":
        print(f"Local access: http://127.0.0.1:{port}")
    print(f"Saved sequences database: {db.DB_PATH.resolve()}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        simulator.SCHEDULER.stop()
        server.server_close()


if __name__ == "__main__":
    main()
