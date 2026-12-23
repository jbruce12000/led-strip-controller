import importlib
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_websim(tmp_path):
    os.environ["PIXELFX_DB"] = str(tmp_path / "lights.db")
    import scripts.controller as ws

    return importlib.reload(ws)


def wait_for_idle(sim, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not sim.running:
            return True
        time.sleep(0.01)
    return not sim.running


def strip_cfg(name, **extra):
    result = {
        "name": name,
        "pin": "D18",
        "num_pixels": 8,
        "pixel_order": "GRB",
        "chipset": "WS2812B",
        "frequency": 800000,
        "dma": 10,
        "invert": False,
        "is_active": False,
        "hardware_enabled": True,
        "hardware_backend": "fake",
        "hours_enabled": False,
        "hours_start": "00:00",
        "hours_end": "23:59",
    }
    result.update(extra)
    return result


def fake_hardware_class():
    class FakeHardware:
        instances = []

        def __init__(self, cfg):
            self.cfg = cfg
            self.backend = cfg.get("hardware_backend", "fake")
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

    return FakeHardware


def test_group_persistence_and_sequence_attachment(tmp_path):
    ws = load_websim(tmp_path)
    ws.init_db()
    a = ws.save_strip(strip_cfg("A", hardware_enabled=False))
    b = ws.save_strip(strip_cfg("B", hardware_enabled=False, num_pixels=12))
    c = ws.save_strip(strip_cfg("C", hardware_enabled=False))
    seq = ws.save_sequence(
        {
            "name": "Synced",
            "repeat_count": 1,
            "items": [{"kind": "effect", "effect": "clear", "theme": "classic", "cycles": 1}],
        }
    )
    group = ws.save_group({"name": "Porch pair", "strip_ids": [a["id"], b["id"], b["id"], 9999], "sequence_id": seq["id"]})
    assert group["strip_ids"] == [a["id"], b["id"]]
    assert group["sequence_id"] == seq["id"]

    ws2 = importlib.reload(ws)
    ws2.init_db()
    assert ws2.get_group(group["id"])["strip_ids"] == [a["id"], b["id"]]
    assert ws2.get_group(group["id"])["sequence_id"] == seq["id"]

    ws2.save_group({"name": "Porch pair", "strip_ids": [c["id"]], "sequence_id": seq["id"]}, group_id=group["id"])
    assert ws2.get_group(group["id"])["strip_ids"] == [c["id"]]


def test_delete_strip_and_group_cleanup(tmp_path):
    ws = load_websim(tmp_path)
    ws.init_db()
    a = ws.save_strip(strip_cfg("A", hardware_enabled=False))
    b = ws.save_strip(strip_cfg("B", hardware_enabled=False))
    seq = ws.save_sequence(
        {"name": "S", "repeat_count": 1,
         "items": [{"kind": "effect", "effect": "clear", "theme": "classic", "cycles": 1}]}
    )
    group = ws.save_group({"name": "G", "strip_ids": [a["id"], b["id"]], "sequence_id": seq["id"]})

    assert ws.delete_strip(b["id"]) is True
    assert ws.get_group(group["id"])["strip_ids"] == [a["id"]]

    assert ws.delete_group(group["id"]) is True
    # deleting group does not delete the reusable sequence
    assert ws.get_sequence(seq["id"]) is not None
    assert ws.get_sequence(seq["id"])["name"] == "S"


def test_group_sequence_runs_all_strips_in_sync(tmp_path):
    ws = load_websim(tmp_path)
    ws.init_db()
    a = ws.save_strip(strip_cfg("Alpha", num_pixels=8))
    b = ws.save_strip(strip_cfg("Beta", num_pixels=5))
    seq = ws.save_sequence(
        {
            "name": "Multi",
            "repeat_count": 1,
            "items": [
                {
                    "kind": "effect",
                    "effect": "color_wipe",
                    "theme": "classic",
                    "cycles": 1,
                    "params": {"color": "#00ff00", "duration_ms": 120},
                }
            ],
        }
    )
    group = ws.save_group({"name": "Pair", "strip_ids": [a["id"], b["id"]], "sequence_id": seq["id"]})

    FakeHardware = fake_hardware_class()
    ws.HardwareOutput = FakeHardware
    assert ws.SIM.start_sequence(group["id"], 100) is True

    deadline = time.time() + 1.0
    status = {}
    while time.time() < deadline:
        status = {row["id"]: row for row in ws.SIM.controller_status()}
        if status[a["id"]]["running"] and status[b["id"]]["running"]:
            break
        time.sleep(0.02)
    assert status[a["id"]]["running"] is True
    assert status[b["id"]]["running"] is True
    assert status[a["id"]]["source"] == "manual"

    assert wait_for_idle(ws.SIM)
    assert len(FakeHardware.instances) == 2
    assert all(hw.shows > 0 for hw in FakeHardware.instances)
    assert all(hw.closed for hw in FakeHardware.instances)
    assert ws.SIM.last_frame == [(0, 255, 0)] * 8
    ws.SIM.stop_current()


def test_group_sequence_blocked_by_group_hours(tmp_path):
    ws = load_websim(tmp_path)
    ws.init_db()
    a = ws.save_strip(strip_cfg("Open", hardware_enabled=False))
    b = ws.save_strip(strip_cfg("Also", hardware_enabled=False))
    seq = ws.save_sequence(
        {"name": "S", "repeat_count": 1,
         "items": [{"kind": "effect", "effect": "clear", "theme": "classic", "cycles": 1}]}
    )
    group = ws.save_group({
        "name": "Closed group",
        "strip_ids": [a["id"], b["id"]],
        "sequence_id": seq["id"],
        "hours_enabled": True,
        "hours_start": "00:00",
        "hours_end": "00:00",
    })

    assert ws.SIM.start_sequence(group["id"], 6) is False
    assert "Outside operating hours" in ws.SIM.status

    open_group = ws.save_group({
        "name": "Open group",
        "strip_ids": [a["id"], b["id"]],
        "sequence_id": seq["id"],
        "hours_enabled": False,
        "hours_start": "00:00",
        "hours_end": "23:59",
    }, group_id=group["id"])
    assert open_group["hours_enabled"] is False
    assert ws.SIM.start_sequence(group["id"], 6) is True
    assert wait_for_idle(ws.SIM)
    ws.SIM.stop_current()
