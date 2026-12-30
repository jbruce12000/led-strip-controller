"""Coverage for the controller.py façade, UI assembly, and strip/hardware mirroring."""

import importlib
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
    module = importlib.reload(importlib.import_module("scripts.controller"))
    module.init_db()
    yield module
    module.SCHEDULER.stop()
    module.SIM.stop_current()


def test_facade_reexports_and_monkeypatch_forwarding(ws):
    # Every re-exported name must match the owning submodule and forward rebindings.
    for owner, names in ws._EXPORTS.items():
        for name in names:
            assert getattr(ws, name) is getattr(owner, name)
            assert ws._OWNERS[name] is owner

    sentinel = object()
    ws.DB_PATH = sentinel
    assert ws.db.DB_PATH is sentinel
    ws.THEMES = sentinel
    assert ws.themes.THEMES is sentinel
    ws.HTML = sentinel
    assert ws.ui.HTML is sentinel

    # Reloading the façade restores state from freshly reloaded submodules.
    reloaded = importlib.reload(ws)
    assert reloaded.DB_PATH is reloaded.db.DB_PATH
    assert not isinstance(reloaded.HTML, object) or reloaded.HTML == reloaded.ui.HTML

    # Static UI assets assemble into the same self-contained HTML string.
    ui_dir = ROOT / "scripts" / "pixelfx_web" / "ui"
    template = (ui_dir / "template.html").read_text(encoding="utf-8")
    css = (ui_dir / "style.css").read_text(encoding="utf-8")
    js = "\n".join((ui_dir / name).read_text(encoding="utf-8")
                   for name in ("core.js", "effects.js", "sequences.js", "groups.js", "strips.js", "color_picker.js", "themes.js"))
    expected = template.replace("__CSS__", css).replace("__JS__", js)
    assert reloaded.HTML == expected
    assert "<!doctype html>" in reloaded.HTML
    assert "requestAnimationFrame" in reloaded.HTML


def test_detect_local_ip_fallbacks(ws, monkeypatch):
    class FakeSocket:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def connect(self, addr):
            return None

        def getsockname(self):
            return ("10.1.2.3", 12345)

    monkeypatch.setattr(ws.socket, "socket", FakeSocket)
    assert ws._detect_local_ip() == "10.1.2.3"

    def broken(*args):
        raise OSError("no socket")

    monkeypatch.setattr(ws.socket, "socket", broken)
    monkeypatch.setattr(ws.socket, "gethostname", lambda: "host")
    monkeypatch.setattr(ws.socket, "gethostbyname", lambda _h: "192.168.0.7")
    assert ws._detect_local_ip() == "192.168.0.7"

    monkeypatch.setattr(ws.socket, "gethostbyname", broken)
    assert ws._detect_local_ip() == "127.0.0.1"


def test_main_wires_database_scheduler_and_server(ws, monkeypatch, capsys):
    monkeypatch.setenv("HOST", "")
    monkeypatch.setenv("PORT", "9123")
    calls = {"init_db": 0, "start": 0, "stop": 0, "close": 0, "args": None}

    class FakeServer:
        def __init__(self, addr, handler):
            calls["args"] = (addr, handler)

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            calls["close"] += 1

    monkeypatch.setattr(ws.db, "init_db", lambda: calls.__setitem__("init_db", calls["init_db"] + 1))
    monkeypatch.setattr(ws.simulator.SCHEDULER, "start", lambda: calls.__setitem__("start", calls["start"] + 1))
    monkeypatch.setattr(ws.simulator.SCHEDULER, "stop", lambda: calls.__setitem__("stop", calls["stop"] + 1))
    monkeypatch.setattr(ws, "ThreadingHTTPServer", FakeServer)
    monkeypatch.setattr(ws, "_detect_local_ip", lambda: "10.0.0.5")

    ws.main()
    out = capsys.readouterr().out
    assert calls == {"init_db": 1, "start": 1, "stop": 1, "close": 1,
                     "args": (("0.0.0.0", 9123), ws.http_handler.Handler)}
    assert "http://10.0.0.5:9123" in out
    assert "Local access: http://127.0.0.1:9123" in out
    assert str(ws.db.DB_PATH.resolve()) in out


class FakeHW:
    def __init__(self, n=4, fail_close=False):
        self.n = n
        self.pixels = [(0, 0, 0)] * n
        self.shows = 0
        self.closed = False
        self.fail_close = fail_close

    def __len__(self):
        return self.n

    def __getitem__(self, index):
        return self.pixels[index]

    def __setitem__(self, index, value):
        self.pixels[index] = tuple(value)

    def fill(self, color):
        self.pixels = [tuple(color)] * self.n

    def show(self):
        self.shows += 1

    def close(self):
        if self.fail_close:
            raise RuntimeError("close failed")
        self.closed = True


def _web_strip(ws, n=4):
    frames = []

    def publish(frame):
        frames.append(frame)

    return ws.WebStrip(n, publish), frames


def test_run_effect_aliases_extras_and_theme_args(ws, monkeypatch):
    strip, frames = _web_strip(ws, 4)
    strip.fill((9, 9, 9))
    ws.run_effect(strip, "clear")
    assert strip.as_list() == [(0, 0, 0)] * 4

    strip.fill((9, 9, 9))
    ws.run_effect(strip, "not_a_real_effect")
    assert strip.as_list() == [(0, 0, 0)] * 4

    ws.run_effect(strip, "color_wipe", params={"color": (0, 255, 0), "duration_ms": 5})
    assert frames

    # Extra demo path with a positional arg overridden by keyword params.
    ws.themes.EXTRA_DEMOS["extra_wipe"] = {
        "func": "color_wipe", "args": [(255, 0, 0)], "kwargs": {"duration_ms": 5},
    }
    try:
        ws.run_effect(strip, "extra_wipe", params={"duration_ms": 5, "color": (0, 0, 255)})
    finally:
        ws.themes.EXTRA_DEMOS.pop("extra_wipe")

    # Required-argument filling for a signature that declares theme-supplied params.
    calls = []

    def dummy(pixels, color, colors, start_color, end_color, from_color, to_color,
              color_a, color_b, every_n, duration_ms, duration_s):
        calls.append((color, colors, every_n, duration_ms))

    monkeypatch.setattr(ws.strips.effects, "dummy_effect", dummy, raising=False)
    try:
        ws.run_effect(strip, "dummy_effect")
        assert calls and calls[0][2:] == (2, 1000)
    finally:
        monkeypatch.delattr(ws.strips.effects, "dummy_effect")

    monkeypatch.setattr(ws.strips.effects, "_sleep", lambda _s: None)
    ws.run_effect(strip, "comet", params={"duration_ms": 5})
    ws.run_effect(strip, "scanner", params={"duration_ms": 5, "iterations": 1})
    ws.run_effect(strip, "sparkle", params={"iterations": 1, "wait": 0.001})
    ws.run_effect(strip, "theater_chase", params={"duration_ms": 5, "iterations": 1})


def test_mirrored_and_multi_mirrored_strips(ws):
    hw1, hw2 = FakeHW(4), FakeHW(4)
    strip = ws.MirroredStrip(4, lambda _f: None, lambda: False, hw1)
    strip[0] = (1, 2, 3)
    strip.fill((4, 5, 6))
    strip.show()
    assert hw1[0] == (4, 5, 6)
    assert hw1.shows == 1
    strip.close_hardware()
    assert hw1.closed is True

    hw2.fail_close = True
    multi = ws.MultiMirroredStrip(4, lambda _f: None, lambda: False, [hw1, hw2])
    multi[1] = (7, 8, 9)
    multi.fill((10, 11, 12))
    multi.show()
    assert hw1[1] == (10, 11, 12) and hw2[1] == (10, 11, 12)
    assert hw1.shows == 2 and hw2.shows == 1
    multi.close_hardware()  # tolerates a failing close on one output
    assert hw1.closed is True


def test_schedule_manager_start_stop_and_open_transition(ws):
    mgr = ws.ScheduleManager(interval=1.0)
    mgr.start()
    first_thread = mgr.thread
    mgr.start()  # idempotent
    assert mgr.thread is first_thread
    mgr.stop()
    assert mgr.stop_event.is_set()

    strip = ws.save_strip({"name": "Timed", "pin": "D18", "num_pixels": 4, "is_active": True})
    from datetime import datetime

    now = datetime.now()
    fmt = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    start = (now.hour * 60 + now.minute - 2) % 1440
    end = (now.hour * 60 + now.minute + 2) % 1440
    group = ws.save_group({
        "name": "Window", "strip_ids": [strip["id"]], "hours_enabled": True,
        "hours_start": fmt(start), "hours_end": fmt(end),
    })
    seen = []
    original_broadcast = ws.SIM.broadcast_status
    ws.SIM.broadcast_status = lambda msg: seen.append(msg) or original_broadcast(msg)
    try:
        mgr.tick()
        assert mgr.state[group["id"]] is True
        assert any("Operating hours open" in msg for msg in seen)
        seen.clear()
        mgr.tick()  # no transition on second tick
        assert seen == []
        mgr.state.pop(group["id"])
        assert group["id"] not in mgr.state
    finally:
        ws.SIM.broadcast_status = original_broadcast
