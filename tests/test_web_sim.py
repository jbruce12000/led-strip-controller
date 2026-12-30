import importlib
import json
import os
import socket
import sys
import tempfile
import threading
import time
from datetime import datetime
from http.server import ThreadingHTTPServer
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


def test_html_has_theme_editor_tab(ws):
    html = ws.HTML
    assert 'data-tab="themesTab"' in html
    assert 'id="themesTab" class="tab-panel"' in html
    assert "showTab('themesTab', this)" in html
    assert 'id="thColorRows"' in html
    assert 'id="savedThemes" class="saved-list"' in html
    assert "function saveTheme()" in html
    assert "function createColorCircle(" in html
    assert "function openColorWheel(" in html
    assert 'thGradA' not in html
    assert 'Gradients are derived automatically from the palette colors.' in html
    assert 'type="color"' not in html
    assert 'id="thRandomHarmony"' in html
    assert 'value="split_complementary"' in html
    assert "function createRandomTheme()" in html
    assert "function shuffleRandomPalette()" in html
    assert "palette-lock" in html
    assert "shuffleRandomPalette();" in html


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


def test_stream_client_coalesces_frames_and_bounds_status(ws):
    client = ws._StreamClient(max_frames=1, max_status=3)
    for i in range(100):
        client.put({"type": "frame", "pixels": [(i, 0, 0)]})
    for i in range(10):
        client.put({"type": "status", "message": f"s{i}"})

    messages = [client.get(timeout=0.01) for _ in range(4)]
    assert [m["message"] for m in messages[:3]] == ["s7", "s8", "s9"]
    assert messages[3]["pixels"] == [(99, 0, 0)]
    assert client.get(timeout=0.01) is None
    client.close()
    assert client.get(timeout=0.01) is None


def test_simulator_broadcast_keeps_only_latest_frame_per_client(ws):
    a = ws.SIM.add_client()
    b = ws.SIM.add_client()
    try:
        for i in range(50):
            ws.SIM.broadcast({"type": "frame", "pixels": [(i, 0, 0)]})
        assert len(a._frames) == 1
        assert b.get(timeout=0.01)["pixels"] == [(49, 0, 0)]
    finally:
        ws.SIM.remove_client(a)
        ws.SIM.remove_client(b)
    assert a.get(timeout=0.01) is None
    assert b.get(timeout=0.01) is None


def test_overlapping_workers_keep_interruptible_sleep_thread_local(ws):
    stop_a = threading.Event()
    stop_b = threading.Event()
    started_a = threading.Event()
    release_a = threading.Event()
    observed = []

    def worker_a():
        with ws._interruptible_sleep(stop_a):
            started_a.set()
            release_a.wait(2)

    def worker_b():
        with ws._interruptible_sleep(stop_b):
            try:
                ws.effects._sleep(0.01)
                observed.append("slept")
            except ws.StopEffect:
                observed.append("aborted")
            release_a.set()

    ta = threading.Thread(target=worker_a)
    tb = threading.Thread(target=worker_b)
    ta.start()
    assert started_a.wait(2)
    tb.start()
    ta.join(2)
    tb.join(2)
    assert observed == ["slept"]
    stop_a.set()
    stop_b.set()
    # A's already-set stop event must never leak into other threads.
    ws.effects._sleep(0.001)


def test_repeated_stops_do_not_break_later_effects(ws):
    frames = []
    original_broadcast = ws.SIM.broadcast

    def record(msg):
        if msg.get("type") == "frame":
            frames.append(msg)
        return original_broadcast(msg)

    ws.SIM.broadcast = record
    try:
        params = {"times": 2, "on_time": 0.02, "off_time": 0.02}
        for _ in range(5):
            assert ws.SIM.start_effect("blink", 5, "classic", params=params) is True
            time.sleep(0.01)
            ws.SIM.stop_current()
            assert wait_for_idle(ws.SIM)
        frames.clear()
        assert ws.SIM.start_effect("blink", 5, "classic", params=params) is True
        assert wait_for_idle(ws.SIM)
        assert frames
        assert not ws.SIM.status.startswith("Error:")
    finally:
        ws.SIM.broadcast = original_broadcast


def test_events_stream_replays_last_frame_on_connect(ws):
    ws.SIM.last_frame = [(1, 2, 3), (4, 5, 6)]
    server = ThreadingHTTPServer(("127.0.0.1", 0), ws.Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        with socket.create_connection(("127.0.0.1", server.server_port), timeout=2) as sock:
            sock.settimeout(2)
            sock.sendall(b"GET /events HTTP/1.1\r\nHost: localhost\r\n\r\n")
            data = b""
            while b"\r\n\r\n" not in data or b"\n\n" not in data.split(b"\r\n\r\n", 1)[1]:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                data += chunk
            line = next(line for line in data.split(b"\n") if line.startswith(b"data: "))
            msg = json.loads(line[len(b"data: "):].decode("utf-8"))
            assert msg["type"] == "status"
            assert msg["frame"] == [[1, 2, 3], [4, 5, 6]]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)
