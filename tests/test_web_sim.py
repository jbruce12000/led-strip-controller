import importlib
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_websim(tmp_path):
    os.environ["PIXELFX_DB"] = str(tmp_path / "lights.db")
    import scripts.controller as ws

    ws = importlib.reload(ws)
    ws.init_db()
    return ws


def wait_for_idle(sim, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not sim.running:
            return True
        time.sleep(0.01)
    return not sim.running


@pytest.fixture
def ws(tmp_path):
    module = load_websim(tmp_path)
    yield module
    module.SIM.stop_current()
    wait_for_idle(module.SIM)


def test_html_has_separate_groups_tab(ws):
    html = ws.HTML
    assert 'data-tab="groupsTab"' in html
    assert 'id="groupsTab" class="tab-panel"' in html
    assert "showTab('groupsTab', this)" in html
    assert 'id="savedGroups" class="saved-list"' in html


def test_effect_param_schema_and_coercion(ws):
    schema = ws.effect_param_schema("blink")
    names = {field["name"] for field in schema["fields"]}
    assert {"color", "times", "on_time", "off_time"} <= names

    params = ws.coerce_effect_params(
        "blink",
        {"color": "#00ff00", "times": "3", "on_time": "0.1", "off_time": 0.2, "unknown": 1},
    )
    assert params == {"color": (0, 255, 0), "times": 3, "on_time": 0.1, "off_time": 0.2}


def test_sequence_params_and_nested_items_persist(ws):
    child = ws.save_sequence(
        {
            "name": "Child",
            "repeat_count": 1,
            "items": [
                {
                    "kind": "effect",
                    "effect": "blink",
                    "theme": "classic",
                    "cycles": 1,
                    "params": {"color": "#112233", "times": "2"},
                }
            ],
        }
    )
    parent = ws.save_sequence(
        {
            "name": "Parent",
            "repeat_count": 0,
            "items": [{"kind": "sequence", "sequence_id": child["id"], "cycles": 3}],
        }
    )

    loaded_child = ws.get_sequence(child["id"])
    loaded_parent = ws.get_sequence(parent["id"])
    assert loaded_child["items"][0]["params"]["color"] == (0x11, 0x22, 0x33)
    assert loaded_child["items"][0]["params"]["times"] == 2
    assert loaded_parent["items"][0] == {
        "kind": "sequence",
        "sequence_id": child["id"],
        "cycles": 3,
    }


def test_save_sequence_rejects_self_reference(ws):
    seq = ws.save_sequence(
        {"name": "Loop", "repeat_count": 1, "items": [{"kind": "effect", "effect": "clear", "theme": "classic", "cycles": 1}]}
    )
    with pytest.raises(ValueError):
        ws.save_sequence(
            {"name": "Loop", "repeat_count": 1, "items": [{"kind": "sequence", "sequence_id": seq["id"], "cycles": 1}]},
            seq_id=seq["id"],
        )


def test_reorder_import_and_duplicate_style_save(ws):
    a = ws.save_sequence({"name": "A", "repeat_count": 0, "items": [{"kind": "effect", "effect": "clear", "theme": "classic", "cycles": 1}]})
    b = ws.save_sequence({"name": "B", "repeat_count": 1, "items": [{"kind": "sequence", "sequence_id": a["id"], "cycles": 1}]})

    reordered = ws.reorder_sequences([b["id"], a["id"]])
    assert [seq["name"] for seq in reordered] == ["B", "A"]

    exported = {"sequences": ws.list_sequences()}
    imported = ws.import_sequences(exported)
    assert len(imported) == 2
    imported_b = next(seq for seq in imported if seq["name"] == "B")
    imported_a = next(seq for seq in imported if seq["name"] == "A")
    assert imported_b["items"][0]["sequence_id"] == imported_a["id"]

    copy = ws.save_sequence({"name": a["name"] + " (copy)", "repeat_count": a["repeat_count"], "items": a["items"]})
    assert copy["name"] == "A (copy)"
    assert copy["items"] == a["items"]

    bad = {
        "sequences": [
            {"id": 1000, "name": "X", "repeat_count": 1, "items": [{"kind": "sequence", "sequence_id": 1001, "cycles": 1}]},
            {"id": 1001, "name": "Y", "repeat_count": 1, "items": [{"kind": "sequence", "sequence_id": 1000, "cycles": 1}]},
        ]
    }
    with pytest.raises(ValueError):
        ws.import_sequences(bad)


def test_group_hours_active_supports_overnight_window(ws):
    day = {"hours_enabled": True, "hours_start": "09:00", "hours_end": "17:00"}
    assert ws.group_hours_active(day, datetime(2026, 12, 20, 12, 0)) is True
    assert ws.group_hours_active(day, datetime(2026, 12, 20, 20, 0)) is False

    overnight = {"hours_enabled": True, "hours_start": "22:00", "hours_end": "06:00"}
    assert ws.group_hours_active(overnight, datetime(2026, 12, 20, 23, 30)) is True
    assert ws.group_hours_active(overnight, datetime(2026, 12, 20, 3, 0)) is True
    assert ws.group_hours_active(overnight, datetime(2026, 12, 20, 12, 0)) is False


def test_start_effect_blocked_outside_group_hours(ws):
    strip = ws.save_strip({"name": "Gated", "pin": "D18", "num_pixels": 5, "is_active": True})
    ws.save_group({
        "name": "Night group",
        "strip_ids": [strip["id"]],
        "hours_enabled": True,
        "hours_start": "00:00",
        "hours_end": "00:00",
    })

    started = ws.SIM.start_effect("blink", 5, "classic", params={"times": 1, "on_time": 0.01, "off_time": 0.01})
    assert started is False
    assert "Outside operating hours" in ws.SIM.status


def test_run_targets_specific_controller_and_reports_status(ws):
    a = ws.save_strip({"name": "Alpha", "pin": "D18", "num_pixels": 6, "is_active": True})
    b = ws.save_strip({"name": "Beta", "pin": "D12", "num_pixels": 8})

    started = ws.SIM.start_effect(
        "color_wipe",
        6,
        "classic",
        params={"color": "#ff0000", "duration_ms": 200},
        strip_id=b["id"],
        source="manual",
    )
    assert started is True
    time.sleep(0.05)

    status = {item["name"]: item for item in ws.SIM.controller_status()}
    assert status["Alpha"]["running"] is False
    assert status["Beta"]["running"] is True
    assert status["Beta"]["source"] == "manual"

    assert wait_for_idle(ws.SIM)


def test_hardware_output_mirrors_frames_and_falls_back(ws):
    calls = {"fallback": []}

    class FakeHardware:
        instances = []

        def __init__(self, cfg):
            self.cfg = cfg
            self.n = cfg["num_pixels"]
            self.pixels = [(0, 0, 0)] * self.n
            self.shows = 0
            self.closed = False
            FakeHardware.instances.append(self)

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

    ws.save_strip(
        {
            "name": "HW",
            "pin": "D18",
            "num_pixels": 5,
            "is_active": True,
            "hardware_enabled": True,
            "hardware_backend": "neopixel",
        }
    )
    ws.HardwareOutput = FakeHardware

    assert ws.SIM.start_effect("blink", 5, "classic", params={"times": 1, "on_time": 0.01, "off_time": 0.01}) is True
    assert wait_for_idle(ws.SIM)
    assert FakeHardware.instances
    hw = FakeHardware.instances[-1]
    assert hw.shows > 0
    assert hw.closed is True

    class BrokenHardware:
        def __init__(self, cfg):
            raise RuntimeError("no device")

    ws.HardwareOutput = BrokenHardware
    original_broadcast = ws.SIM.broadcast
    ws.SIM.broadcast = lambda msg: calls["fallback"].append(msg) or original_broadcast(msg)
    assert ws.SIM.start_effect("blink", 5, "classic", params={"times": 1, "on_time": 0.01, "off_time": 0.01}) is True
    assert wait_for_idle(ws.SIM)
    assert any("Hardware output unavailable" in msg.get("message", "") for msg in calls["fallback"])


def test_scheduler_reports_open_close_without_linked_sequence_auto_run(ws):
    now = datetime.now()
    start = (now.hour * 60 + now.minute - 2) % 1440
    end = (now.hour * 60 + now.minute + 2) % 1440
    fmt = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    strip = ws.save_strip({"name": "AutoStrip", "pin": "D18", "num_pixels": 5, "is_active": True})
    group = ws.save_group(
        {
            "name": "AutoGroup",
            "strip_ids": [strip["id"]],
            "hours_enabled": True,
            "hours_start": fmt(start),
            "hours_end": fmt(end),
        }
    )

    started = []
    ws.SIM.start_sequence = lambda group_id, n, source="manual": started.append((group_id, source)) or True
    ws.SCHEDULER.tick()
    assert started == []
    assert ws.SCHEDULER.state[group["id"]] is True

    stops = []
    clears = []
    ws.SIM.run_strip_id = strip["id"]
    ws.SIM.run_strip_ids = [strip["id"]]
    ws.SIM.stop_current = lambda: stops.append(True)
    ws.clear_hardware_output = lambda cfg: clears.append(cfg["name"])
    ws.save_group(
        {
            "name": "AutoGroup",
            "strip_ids": [strip["id"]],
            "hours_enabled": True,
            "hours_start": "00:00",
            "hours_end": "00:00",
        },
        group_id=group["id"],
    )
    ws.SCHEDULER.state[group["id"]] = True
    ws.SCHEDULER.tick()
    assert stops == [True]
    assert clears == ["AutoStrip"]
    assert ws.SCHEDULER.state[group["id"]] is False
