"""Ensure virtual and physical pixels are all turned off when operating hours end."""

import importlib
import os
import sys
import time
from datetime import datetime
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
    module.SIM.stop_current()


def _closed_window():
    now = datetime.now()
    # Pick a 1-minute window 2 hours away from now.
    start_min = ((now.hour + 2) % 24) * 60 + now.minute
    end_min = (start_min + 1) % 1440
    fmt = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    return fmt(start_min), fmt(end_min)


def _open_window():
    now = datetime.now()
    start_min = (now.hour * 60 + now.minute - 5) % 1440
    end_min = (now.hour * 60 + now.minute + 5) % 1440
    fmt = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    return fmt(start_min), fmt(end_min)


def test_hours_close_stops_run_and_clears_virtual_and_physical_pixels(ws):
    cleared_hw = []

    class FakeHardware:
        def __init__(self, cfg):
            self.cfg = cfg
            self.n = cfg["num_pixels"]
            self.pixels = [(255, 100, 50)] * self.n
            self.shows = 0
            self.closed = False
            cleared_hw.append(self)

        def __len__(self):
            return self.n

        def __setitem__(self, index, value):
            self.pixels[index] = tuple(value)

        def fill(self, color):
            self.pixels = [tuple(color)] * self.n

        def show(self):
            self.shows += 1

        def as_list(self):
            return list(self.pixels)

        def close(self):
            self.closed = True

    ws.HardwareOutput = FakeHardware
    a = ws.save_strip({"name": "A", "pin": "D18", "num_pixels": 6, "is_active": True,
                       "hardware_enabled": True, "hardware_backend": "neopixel"})
    b = ws.save_strip({"name": "B", "pin": "D13", "num_pixels": 6,
                       "hardware_enabled": True, "hardware_backend": "rpi_ws281x"})
    open_start, open_end = _open_window()
    group = ws.save_group({
        "name": "Porch", "strip_ids": [a["id"], b["id"]],
        "hours_enabled": True, "hours_start": open_start, "hours_end": open_end,
    })

    frames = []
    original_broadcast = ws.SIM.broadcast
    ws.SIM.broadcast = lambda msg: (frames.append(msg) if msg.get("type") == "frame" else None) or original_broadcast(msg)

    # Start a long effect and wait briefly for it to paint non-black pixels.
    assert ws.SIM.start_effect("color_wipe", 6, "classic", params={"color": "#ff0000", "duration_ms": 2000})
    deadline = time.time() + 1.0
    while time.time() < deadline:
        if ws.SIM.last_frame and any(px != (0, 0, 0) for px in ws.SIM.last_frame):
            break
        time.sleep(0.01)
    assert ws.SIM.last_frame and any(px != (0, 0, 0) for px in ws.SIM.last_frame)

    ws.SCHEDULER.tick()
    assert ws.SCHEDULER.state[group["id"]] is True

    # Transition to closed hours: stops the effect, blanks virtual frame & both physical strips.
    cleared_hw.clear()
    frames.clear()
    closed_start, closed_end = _closed_window()
    ws.save_group({
        "name": "Porch", "strip_ids": [a["id"], b["id"]],
        "hours_enabled": True, "hours_start": closed_start, "hours_end": closed_end,
    }, group_id=group["id"])

    ws.SCHEDULER.tick()

    assert ws.SCHEDULER.state[group["id"]] is False
    assert ws.SIM.running is False
    assert ws.SIM.last_frame == [(0, 0, 0)] * 6
    assert any(msg["pixels"] == [(0, 0, 0)] * 6 for msg in frames)

    # Both strips in the group were explicitly filled with black, shown, and closed.
    by_name = {hw.cfg["name"]: hw for hw in cleared_hw}
    assert set(by_name) == {"A", "B"}
    for hw in by_name.values():
        assert hw.pixels == [(0, 0, 0)] * 6
        assert hw.shows >= 1
        assert hw.closed is True


def test_initial_tick_outside_hours_clears_pixels(ws):
    cleared = []
    ws.clear_hardware_output = lambda cfg: cleared.append(cfg["name"])

    strip = ws.save_strip({"name": "Night", "pin": "D18", "num_pixels": 5, "is_active": True,
                           "hardware_enabled": True})
    closed_start, closed_end = _closed_window()
    group = ws.save_group({
        "name": "NightGroup", "strip_ids": [strip["id"]],
        "hours_enabled": True, "hours_start": closed_start, "hours_end": closed_end,
    })

    ws.SIM.last_frame = [(255, 255, 255)] * 5
    ws.SCHEDULER.tick()

    assert ws.SCHEDULER.state[group["id"]] is False
    assert ws.SIM.last_frame == [(0, 0, 0)] * 5
    assert cleared == ["Night"]
