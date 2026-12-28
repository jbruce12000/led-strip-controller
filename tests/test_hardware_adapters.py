"""Hardware adapter coverage using fake driver modules (no GPIO required)."""

import importlib
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def hw(tmp_path):
    os.environ["PIXELFX_DB"] = str(tmp_path / "lights.db")
    ws = importlib.reload(importlib.import_module("scripts.controller"))
    ws.init_db()
    return ws


class FakeDriver:
    def __init__(self, n=4):
        self.n = n
        self.pixels = [(0, 0, 0)] * n
        self.shows = 0
        self.deinited = False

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

    def begin(self):
        return None

    def deinit(self):
        self.deinited = True


def fake_modules(monkeypatch, driver_factory=None):
    created = []
    factory = driver_factory or (lambda pin, n, kw: created.append(FakeDriver(n)) or created[-1])
    board = types.ModuleType("board")
    board.D18 = "BOARD.D18"
    board.GPIO18 = "BOARD.GPIO18"

    neopixel = types.ModuleType("neopixel")
    for name in ("RGB", "GRB", "BGR", "BRG", "RGBW", "GRBW"):
        setattr(neopixel, name, f"NEOPIXEL.{name}")
    neopixel.NeoPixel = lambda pin, n, **kw: factory(pin, int(n), kw)

    ws281x = types.ModuleType("rpi_ws281x")
    for name in ("SK6812_STRIP_RGBW", "WS2811_STRIP_GRB", "WS2811_STRIP_RGB", "WS2812_STRIP"):
        setattr(ws281x, name, f"WS281X.{name}")
    ws281x.PixelStrip = lambda *args: factory("ws281x", int(args[0]), {"strip_type": args[-1], "args": args})

    monkeypatch.setitem(sys.modules, "board", board)
    monkeypatch.setitem(sys.modules, "neopixel", neopixel)
    monkeypatch.setitem(sys.modules, "rpi_ws281x", ws281x)
    return board, neopixel, ws281x, created


def test_pin_resolution_and_neopixel_driver(hw, monkeypatch):
    board, neopixel, _, _ = fake_modules(monkeypatch)
    mod = sys.modules["pixelfx_web.hardware"]

    assert mod._neopixel_pin("D18") == board.D18
    assert mod._neopixel_pin("GPIO18") == board.GPIO18
    assert mod._neopixel_pin("18") == board.D18
    with pytest.raises(RuntimeError, match="not available"):
        mod._neopixel_pin("D5")

    cfg = {"pin": "D18", "num_pixels": 6, "pixel_order": "RGB", "chipset": "WS2812B",
           "frequency": 800000, "dma": 10, "invert": False, "hardware_backend": "neopixel"}
    driver = mod._make_neopixel_driver(cfg)
    assert len(driver) == 6

    calls = []

    def capture(pin, n, **kw):
        calls.append((pin, n, kw))
        return FakeDriver(n)

    monkeypatch.setattr(neopixel, "NeoPixel", capture)
    cfg["pixel_order"] = "UNKNOWN"
    mod._make_neopixel_driver(cfg)
    assert calls == [(board.D18, 6, {"brightness": 1.0, "auto_write": False,
                                     "pixel_order": "NEOPIXEL.GRB"})]


def test_ws281x_driver_and_fallbacks(hw, monkeypatch):
    _, _, ws281x, _ = fake_modules(monkeypatch)
    mod = sys.modules["pixelfx_web.hardware"]
    cfg = {"pin": "D18", "num_pixels": 3, "pixel_order": "RGBW", "chipset": "SK6812",
           "frequency": 800000, "dma": 10, "invert": True}

    captured = []

    def capture(*args):
        captured.append(args)
        return FakeDriver(args[0])

    monkeypatch.setattr(ws281x, "PixelStrip", capture)
    assert len(mod._make_ws281x_driver(cfg)) == 3
    assert captured[0][-1] == "WS281X.SK6812_STRIP_RGBW"
    assert captured[0][1:6] == (18, 800000, 10, True, 255)

    cfg.update(pin="no-digits")
    with pytest.raises(RuntimeError, match="numeric GPIO"):
        mod._make_ws281x_driver(cfg)

    cfg.update(pin="D18", chipset="WS2812B", pixel_order="RGB")
    mod._make_ws281x_driver(cfg)
    assert captured[-1][-1] == "WS281X.WS2811_STRIP_RGB"

    for attr in list(vars(ws281x)):
        if attr.startswith("WS2811_") or attr.startswith("WS2812_") or attr.startswith("SK6812_"):
            delattr(ws281x, attr)
    with pytest.raises(RuntimeError, match="Unsupported chipset"):
        mod._make_ws281x_driver(cfg)


def test_hardware_output_adapter_and_clear(hw, monkeypatch):
    _, _, _, created = fake_modules(monkeypatch)
    mod = sys.modules["pixelfx_web.hardware"]
    cfg = {"pin": "D18", "num_pixels": 4, "pixel_order": "GRB", "chipset": "WS2812B",
           "frequency": 800000, "dma": 10, "invert": False, "hardware_backend": "neopixel"}

    out = mod.HardwareOutput(cfg)
    assert out.backend == "neopixel" and len(out) == 4
    out[0] = (255, 0, 0)
    assert out[0] == (255, 0, 0) == out.driver[0]
    out.fill((1, 2, 3))
    assert out.as_list() == [(1, 2, 3)] * 4
    out.show()
    assert out.driver.shows == 1
    out.close()
    assert out.driver.deinited is True

    # Auto backend tries neopixel first, then falls back to rpi_ws281x.
    import neopixel

    def broken(*a, **kw):
        raise RuntimeError("no neopixel")

    monkeypatch.setattr(neopixel, "NeoPixel", broken)
    cfg["hardware_backend"] = "auto"
    out = mod.HardwareOutput(cfg)
    assert out.backend == "rpi_ws281x"

    cfg["hardware_backend"] = "nope"
    with pytest.raises(RuntimeError, match="Unknown hardware backend"):
        mod.HardwareOutput(cfg)

    # clear_hardware_output is best-effort and closes the driver.
    mod.clear_hardware_output({"hardware_enabled": False})
    assert len(created) == 2  # no new driver for disabled config
    mod.clear_hardware_output(cfg | {"hardware_enabled": True, "hardware_backend": "auto"})
    assert created[-1].pixels == [(0, 0, 0)] * 4
    assert created[-1].deinited is True

    driver = FakeDriver(2)
    driver.deinit = None
    driver.cleanup = lambda: setattr(driver, "cleaned", True)
    adapter = mod.HardwareOutput.__new__(mod.HardwareOutput)
    adapter.driver = driver
    adapter.close()
    assert driver.cleaned is True


def test_hardware_test_helper(hw, monkeypatch):
    fake_modules(monkeypatch)
    mod = sys.modules["pixelfx_web.hardware"]
    monkeypatch.setattr(mod.time, "sleep", lambda _s: None)

    with pytest.raises(ValueError, match="No controller"):
        mod.test_hardware()

    disabled = hw.save_strip({"name": "Virtual", "pin": "D18", "num_pixels": 3})
    with pytest.raises(ValueError, match="disabled"):
        mod.test_hardware(disabled["id"])

    hw.save_strip({"name": "Physical", "pin": "D18", "num_pixels": 3,
                   "is_active": True, "hardware_enabled": True, "hardware_backend": "neopixel"},
                  strip_id=disabled["id"])
    result = mod.test_hardware()
    assert result == {"ok": True, "backend": "neopixel", "strip": "Physical", "pixels": 3}
