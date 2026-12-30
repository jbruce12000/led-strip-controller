import importlib
import json
import os
import sys
import threading
import time
from datetime import datetime
from http.client import HTTPConnection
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


def start_server(ws):
    server = ws.ThreadingHTTPServer(("127.0.0.1", 0), ws.Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    return server, thread


def http_json(server, method, path, body=None):
    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    payload = None
    headers = {}
    if body is not None:
        payload = json.dumps(body)
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=payload, headers=headers)
    resp = conn.getresponse()
    data = json.loads(resp.read().decode("utf-8"))
    conn.close()
    return resp.status, data


# Item 1: Real hardware output/execution (opt-in, safe fallback)

def test_item1_strip_hardware_config_persists_and_migrates(ws, tmp_path):
    strip = ws.save_strip(
        {
            "name": "Porch",
            "pin": "D18",
            "num_pixels": 12,
            "hardware_enabled": True,
            "hardware_backend": "neopixel",
            "is_active": True,
        }
    )
    loaded = ws.get_strip(strip["id"])
    assert loaded["hardware_enabled"] is True
    assert loaded["hardware_backend"] == "neopixel"

    # Old DB migration adds hardware columns/defaults.
    import sqlite3

    old_path = tmp_path / "old.db"
    conn = sqlite3.connect(old_path)
    conn.execute(
        "CREATE TABLE sequences (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, repeat_count INTEGER NOT NULL DEFAULT 0, items_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE strips (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, pin TEXT NOT NULL, num_pixels INTEGER NOT NULL, pixel_order TEXT NOT NULL, chipset TEXT NOT NULL, frequency INTEGER NOT NULL, dma INTEGER NOT NULL, invert INTEGER NOT NULL DEFAULT 0, is_active INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO strips (name,pin,num_pixels,pixel_order,chipset,frequency,dma,created_at,updated_at) VALUES ('Old','D18',30,'GRB','WS2812B',800000,10,'a','b')"
    )
    conn.commit()
    conn.close()

    os.environ["PIXELFX_DB"] = str(old_path)
    ws2 = importlib.reload(ws)
    ws2.init_db()
    migrated = ws2.list_strips()[0]
    assert migrated["hardware_enabled"] is False
    assert migrated["hardware_backend"] == "auto"


def test_item1_hardware_test_and_runtime_mirroring_with_fake_driver(ws):
    class FakeHardware:
        instances = []

        def __init__(self, cfg):
            self.cfg = cfg
            self.backend = "fake"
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

    strip = ws.save_strip(
        {
            "name": "HW",
            "pin": "D18",
            "num_pixels": 8,
            "is_active": True,
            "hardware_enabled": True,
            "hardware_backend": "neopixel",
        }
    )
    ws.HardwareOutput = FakeHardware

    result = ws.test_hardware(strip["id"])
    assert result["ok"] is True
    assert result["pixels"] == 8
    assert FakeHardware.instances[-1].shows >= 4
    assert FakeHardware.instances[-1].closed is True

    started = ws.SIM.start_effect("blink", 8, "classic", params={"times": 1, "on_time": 0.01, "off_time": 0.01})
    assert started is True
    assert wait_for_idle(ws.SIM)
    runtime = FakeHardware.instances[-1]
    assert runtime.shows > 0
    assert runtime.closed is True


def test_item1_hardware_failure_falls_back_to_virtual(ws):
    ws.save_strip(
        {
            "name": "Broken HW",
            "pin": "D18",
            "num_pixels": 5,
            "is_active": True,
            "hardware_enabled": True,
            "hardware_backend": "neopixel",
        }
    )

    class BrokenHardware:
        def __init__(self, cfg):
            raise RuntimeError("no board")

    messages = []
    original = ws.SIM.broadcast
    ws.SIM.broadcast = lambda msg: messages.append(msg) or original(msg)
    ws.HardwareOutput = BrokenHardware

    assert ws.SIM.start_effect("blink", 5, "classic", params={"times": 1, "on_time": 0.01, "off_time": 0.01}) is True
    assert wait_for_idle(ws.SIM)
    assert any("Hardware output unavailable" in m.get("message", "") for m in messages)


# Item 2: Hours-of-operation enforcement

def test_item2_hours_window_and_manual_block(ws):
    day = {"hours_enabled": True, "hours_start": "09:00", "hours_end": "17:00"}
    assert ws.group_hours_active(day, datetime(2026, 12, 20, 9, 0)) is True
    assert ws.group_hours_active(day, datetime(2026, 12, 20, 17, 0)) is True
    assert ws.group_hours_active(day, datetime(2026, 12, 20, 8, 59)) is False

    overnight = {"hours_enabled": True, "hours_start": "22:00", "hours_end": "06:00"}
    assert ws.group_hours_active(overnight, datetime(2026, 12, 20, 22, 0)) is True
    assert ws.group_hours_active(overnight, datetime(2026, 12, 20, 5, 59)) is True
    assert ws.group_hours_active(overnight, datetime(2026, 12, 20, 12, 0)) is False

    strip = ws.save_strip({"name": "Office", "pin": "D18", "num_pixels": 5, "is_active": True})
    seq = ws.save_sequence({"name": "S", "repeat_count": 1, "items": [{"kind": "effect", "effect": "clear", "theme": "classic", "cycles": 1}]})
    group = ws.save_group({"name": "G", "strip_ids": [strip["id"]], "sequence_id": seq["id"], "hours_enabled": True, "hours_start": "00:00", "hours_end": "00:00"})
    ok = ws.SIM.start_sequence(group["id"], 5)
    assert ok is False
    assert "Outside operating hours" in ws.SIM.status


def test_item2_scheduler_handles_open_close_without_linked_sequence_auto_run(ws):
    now = datetime.now()
    start = (now.hour * 60 + now.minute - 2) % 1440
    end = (now.hour * 60 + now.minute + 2) % 1440
    fmt = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    strip = ws.save_strip({"name": "Scheduled", "pin": "D18", "num_pixels": 7, "is_active": True})
    group = ws.save_group(
        {
            "name": "ScheduledGroup",
            "strip_ids": [strip["id"]],
            "hours_enabled": True,
            "hours_start": fmt(start),
            "hours_end": fmt(end),
        }
    )

    started = []
    ws.SIM.start_sequence = lambda group_id, n, source="manual": started.append((group_id, source, n)) or True
    ws.SCHEDULER.tick()
    assert started == []
    assert ws.SCHEDULER.state[group["id"]] is True

    ws.save_group(
        {
            "name": "ScheduledGroup",
            "strip_ids": [strip["id"]],
            "hours_enabled": True,
            "hours_start": "00:00",
            "hours_end": "00:00",
        },
        group_id=group["id"],
    )
    stops, clears = [], []
    ws.SIM.run_strip_id = strip["id"]
    ws.SIM.run_strip_ids = [strip["id"]]
    ws.SIM.stop_current = lambda: stops.append(True)
    ws.clear_hardware_output = lambda cfg: clears.append(cfg["name"])
    ws.SCHEDULER.state[group["id"]] = True
    ws.SCHEDULER.tick()
    assert stops == [True]
    assert clears == ["Scheduled"]
    assert ws.SCHEDULER.state[group["id"]] is False


# Item 3: Per-controller run targeting (backend)

def test_item3_run_endpoints_accept_group_and_strip_and_report_controller_status(ws):
    a = ws.save_strip({"name": "Alpha", "pin": "D18", "num_pixels": 6, "is_active": True})
    b = ws.save_strip({"name": "Beta", "pin": "D12", "num_pixels": 9})
    seq = ws.save_sequence({"name": "Seq", "repeat_count": 1, "items": [{"kind": "effect", "effect": "color_wipe", "theme": "classic", "cycles": 1, "params": {"duration_ms": 150}}]})
    group_b = ws.save_group({"name": "B only", "strip_ids": [b["id"]], "sequence_id": seq["id"]})

    server, thread = start_server(ws)
    try:
        status, data = http_json(server, "POST", "/run-sequence", {"group_id": group_b["id"], "n": 1})
        assert status == 200
        assert data["started"] is True
        time.sleep(0.05)

        status, payload = http_json(server, "GET", "/controllers/status", None)
        assert status == 200
        by_name = {row["name"]: row for row in payload["controllers"]}
        assert by_name["Alpha"]["running"] is False
        assert by_name["Beta"]["running"] is True
        assert by_name["Beta"]["source"] == "manual"

        wait_for_idle(ws.SIM)
        status, data = http_json(
            server,
            "POST",
            "/run",
            {
                "effect": "color_wipe",
                "n": 1,
                "theme": "classic",
                "strip_id": a["id"],
                "params": {"color": "#00ff00", "duration_ms": 300},
            },
        )
        assert status == 200
        assert data["started"] is True

        by_name = {}
        deadline = time.time() + 1.0
        while time.time() < deadline:
            _, payload = http_json(server, "GET", "/controllers/status", None)
            by_name = {row["name"]: row for row in payload["controllers"]}
            if by_name["Alpha"]["running"]:
                break
            time.sleep(0.02)

        assert by_name["Alpha"]["running"] is True
        assert by_name["Beta"]["running"] is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        wait_for_idle(ws.SIM)


# Item 4: Effect parameter controls

def test_item4_parameter_schema_coercion_and_runtime_override(ws):
    schema = ws.effect_param_schema("color_wipe")
    fields = {field["name"]: field for field in schema["fields"]}
    assert "color" in fields
    assert "duration_ms" in fields
    assert fields["reverse"]["kind"] == "boolean"

    params = ws.coerce_effect_params(
        "color_wipe",
        {"color": "0,255,0", "duration_ms": "10", "reverse": "true", "nope": "x"},
    )
    assert params == {"color": (0, 255, 0), "duration_ms": 10, "reverse": True}

    ws.save_strip({"name": "Sim", "pin": "D18", "num_pixels": 4, "is_active": True})
    assert ws.SIM.start_effect("color_wipe", 4, "classic", params={"color": "#0000ff", "duration_ms": 5}) is True
    assert wait_for_idle(ws.SIM)
    assert ws.SIM.last_frame == [(0, 0, 255)] * 4

    seq = ws.save_sequence(
        {
            "name": "Params",
            "repeat_count": 1,
            "items": [{"kind": "effect", "effect": "blink", "theme": "classic", "cycles": 1, "params": {"color": "#ff00aa", "times": "2"}}],
        }
    )
    assert ws.get_sequence(seq["id"])["items"][0]["params"] == {"color": (255, 0, 170), "times": 2}


# Item 5: Sequence editing ergonomics

def test_item5_duplicate_reorder_export_import_and_validation(ws):
    base = ws.save_sequence(
        {"name": "Base", "repeat_count": 2, "items": [{"kind": "effect", "effect": "blink", "theme": "classic", "cycles": 1, "params": {"times": 1}}]}
    )
    other = ws.save_sequence(
        {"name": "Other", "repeat_count": 1, "items": [{"kind": "sequence", "sequence_id": base["id"], "cycles": 2}]}
    )

    duplicate = ws.save_sequence({"name": base["name"] + " (copy)", "repeat_count": base["repeat_count"], "items": base["items"]})
    assert duplicate["id"] != base["id"]
    assert duplicate["items"] == base["items"]

    ordered = ws.reorder_sequences([other["id"], duplicate["id"], base["id"]])
    assert [s["id"] for s in ordered][:3] == [other["id"], duplicate["id"], base["id"]]

    exported = {"version": 1, "sequences": ws.list_sequences()}
    imported = ws.import_sequences(exported)
    names = [s["name"] for s in imported]
    assert "Base" in names and "Other" in names
    imported_other = next(s for s in imported if s["name"] == "Other")
    imported_base = next(s for s in imported if s["name"] == "Base")
    assert imported_other["items"][0]["sequence_id"] == imported_base["id"]

    with pytest.raises(ValueError):
        ws.import_sequences(
            {
                "sequences": [
                    {"id": 1, "name": "X", "repeat_count": 1, "items": [{"kind": "sequence", "sequence_id": 2, "cycles": 1}]},
                    {"id": 2, "name": "Y", "repeat_count": 1, "items": [{"kind": "sequence", "sequence_id": 1, "cycles": 1}]},
                ]
            }
        )

    # Validation/safety: unknown effects and missing sequence refs are dropped by normalization.
    normalized = ws.normalize_sequence_items(
        [
            {"kind": "effect", "effect": "not_real", "theme": "classic", "cycles": 1},
            {"kind": "sequence", "sequence_id": 999999, "cycles": 1},
            {"kind": "effect", "effect": "clear", "theme": "bad-theme", "cycles": 500, "params": {"x": 1}},
        ]
    )
    assert normalized == [{"kind": "effect", "effect": "clear", "theme": "classic", "cycles": 100, "params": {}}]
