"""Hardware adapter coverage using strict fake driver modules (no GPIO required)."""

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


class StrictNeoPixelDriver(FakeDriver):
    """Mirrors real adafruit-circuitpython-neopixel NeoPixel behavior."""

    def __init__(self, n=4):
        super().__init__(n)
        self.pin_deinited = False
        self.pin = types.SimpleNamespace(deinit=lambda: setattr(self, "pin_deinited", True))

    def deinit(self):
        self.fill((0, 0, 0))
        self.show()
        self.pin.deinit()
        self.deinited = True


class StrictPixelStripDriver:
    """Mirrors real rpi_ws281x.PixelStrip: int-only items, no fill(), _cleanup()."""

    def __init__(self, num, pin, freq_hz=800000, dma=10, invert=False,
                 brightness=255, channel=0, strip_type=None, gamma=None):
        self.init_args = {
            "num": num, "pin": pin, "freq_hz": freq_hz, "dma": dma,
            "invert": invert, "brightness": brightness, "channel": channel,
            "strip_type": strip_type, "gamma": gamma,
        }
        self.n = int(num)
        self.pixels = [0] * self.n
        self.shows = 0
        self.begun = False
        self.cleaned_up = False

    def __len__(self):
        return self.n

    def __getitem__(self, index):
        return self.pixels[index]

    def __setitem__(self, index, value):
        if not isinstance(value, int):
            raise TypeError(f"rpi_ws281x expects packed int color, got {type(value).__name__}")
        self.pixels[index] = value

    def show(self):
        self.shows += 1

    def begin(self):
        self.begun = True

    def _cleanup(self):
        self.cleaned_up = True


def fake_modules(monkeypatch, driver_factory=None, ws281x_factory=None):
    created = []
    factory = driver_factory or (lambda pin, n, kw: created.append(FakeDriver(n)) or created[-1])
    ws_factory = ws281x_factory or (
        lambda *args, **kwargs: created.append(StrictPixelStripDriver(*args, **kwargs)) or created[-1]
    )
    board = types.ModuleType("board")
    board.D18 = "BOARD.D18"
    board.GPIO18 = "BOARD.GPIO18"
    board.D13 = "BOARD.D13"

    neopixel = types.ModuleType("neopixel")
    # Real adafruit-circuitpython-neopixel==6.4.2 does NOT define BRG.
    for name in ("RGB", "GRB", "BGR", "RGBW", "GRBW"):
        setattr(neopixel, name, f"NEOPIXEL.{name}")
    neopixel.NeoPixel = lambda pin, n, **kw: factory(pin, int(n), kw)

    ws281x = types.ModuleType("rpi_ws281x")
    for name in ("SK6812_STRIP_RGBW", "SK6812_STRIP_GRBW", "WS2811_STRIP_GRB",
                 "WS2811_STRIP_RGB", "WS2811_STRIP_BRG", "WS2812_STRIP"):
        setattr(ws281x, name, f"WS281X.{name}")
    ws281x.PixelStrip = ws_factory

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

    calls = []

    def capture(pin, n, **kw):
        calls.append((pin, n, kw))
        return FakeDriver(n)

    monkeypatch.setattr(neopixel, "NeoPixel", capture)

    cfg = {"pin": "D18", "num_pixels": 6, "pixel_order": "RGB", "chipset": "WS2812B",
           "frequency": 800000, "dma": 10, "invert": False, "hardware_backend": "neopixel",
           "max_brightness": 0.4}
    driver = mod._make_neopixel_driver(cfg)
    assert len(driver) == 6
    assert calls[-1] == (board.D18, 6, {"brightness": 0.4, "auto_write": False,
                                        "pixel_order": "NEOPIXEL.RGB"})

    # Unknown pixel order falls back to GRB.
    cfg["pixel_order"] = "UNKNOWN"
    cfg.pop("max_brightness")
    mod._make_neopixel_driver(cfg)
    assert calls[-1] == (board.D18, 6, {"brightness": 1.0, "auto_write": False,
                                        "pixel_order": "NEOPIXEL.GRB"})

    # BRG is unsupported by adafruit-circuitpython-neopixel.
    cfg["pixel_order"] = "BRG"
    with pytest.raises(RuntimeError, match="BRG"):
        mod._make_neopixel_driver(cfg)

    # RGBW/GRBW with n divisible by 3 triggers Blinka's RGB misdetection bug.
    cfg.update(pixel_order="GRBW", num_pixels=60)
    with pytest.raises(RuntimeError, match="divisible by 3"):
        mod._make_neopixel_driver(cfg)

    # RGBW with n NOT divisible by 3 passes bpp=4 explicitly.
    cfg.update(pixel_order="RGBW", num_pixels=10)
    mod._make_neopixel_driver(cfg)
    assert calls[-1] == (board.D18, 10, {"brightness": 1.0, "auto_write": False,
                                         "pixel_order": "NEOPIXEL.RGBW", "bpp": 4})


def test_ws281x_driver_signature_channel_and_fallbacks(hw, monkeypatch):
    _, _, ws281x, _ = fake_modules(monkeypatch)
    mod = sys.modules["pixelfx_web.hardware"]

    cfg = {"pin": "D18", "num_pixels": 3, "pixel_order": "RGBW", "chipset": "SK6812",
           "frequency": 800000, "dma": 10, "invert": True, "max_brightness": 0.5}
    driver = mod._make_ws281x_driver(cfg)
    assert driver.begun is True
    assert driver.init_args == {
        "num": 3, "pin": 18, "freq_hz": 800000, "dma": 10, "invert": True,
        "brightness": 128, "channel": 0, "strip_type": "WS281X.SK6812_STRIP_RGBW",
        "gamma": None,
    }

    # GPIO 13 and 19 must select PWM channel 1.
    cfg.update(pin="D13", chipset="WS2812B", pixel_order="BRG", max_brightness=1.0)
    driver13 = mod._make_ws281x_driver(cfg)
    assert driver13.init_args["channel"] == 1
    assert driver13.init_args["strip_type"] == "WS281X.WS2811_STRIP_BRG"
    assert driver13.init_args["brightness"] == 255

    cfg.update(pin="no-digits")
    with pytest.raises(RuntimeError, match="numeric GPIO"):
        mod._make_ws281x_driver(cfg)

    cfg.update(pin="D18", chipset="WS2812B", pixel_order="RGB")
    for attr in list(vars(ws281x)):
        if attr.startswith("WS2811_") or attr.startswith("WS2812_") or attr.startswith("SK6812_"):
            delattr(ws281x, attr)
    with pytest.raises(RuntimeError, match="Unsupported chipset"):
        mod._make_ws281x_driver(cfg)


def test_hardware_output_ws281x_packing_fill_and_cleanup(hw, monkeypatch):
    _, _, _, created = fake_modules(monkeypatch)
    mod = sys.modules["pixelfx_web.hardware"]
    cfg = {"pin": "D18", "num_pixels": 4, "pixel_order": "GRB", "chipset": "WS2812B",
           "frequency": 800000, "dma": 10, "invert": False, "hardware_backend": "rpi_ws281x"}

    out = mod.HardwareOutput(cfg)
    assert out.backend == "rpi_ws281x"
    out[0] = (0x12, 0x34, 0x56)
    assert out[0] == (0x12, 0x34, 0x56)
    assert out.driver.pixels[0] == 0x123456
    out[1] = (1, 2, 3, 4)
    assert out.driver.pixels[1] == 0x04010203

    out.fill((255, 0, 128))
    assert out.driver.pixels == [0xFF0080] * 4
    out.show()
    assert out.driver.shows == 1
    out.close()
    assert out.driver.cleaned_up is True
    assert out.driver.pixels == [0xFF0080] * 4  # last frame preserved

    # clear=True blanks the strip before cleaning up.
    out2 = mod.HardwareOutput(cfg)
    out2.fill((255, 255, 255))
    out2.close(clear=True)
    assert out2.driver.pixels == [0] * 4
    assert out2.driver.cleaned_up is True


def test_neopixel_close_preserves_last_frame_until_explicit_clear(hw, monkeypatch):
    created = []
    fake_modules(
        monkeypatch,
        driver_factory=lambda pin, n, kw: created.append(StrictNeoPixelDriver(n)) or created[-1],
    )
    mod = sys.modules["pixelfx_web.hardware"]
    cfg = {"pin": "D18", "num_pixels": 4, "pixel_order": "GRB", "chipset": "WS2812B",
           "frequency": 800000, "dma": 10, "invert": False, "hardware_backend": "neopixel"}

    out = mod.HardwareOutput(cfg)
    out.fill((10, 20, 30))
    out.show()
    out.close()
    assert out.driver.pin_deinited is True
    assert out.driver.deinited is False
    assert out.driver.pixels == [(10, 20, 30)] * 4

    out2 = mod.HardwareOutput(cfg)
    out2.fill((10, 20, 30))
    out2.show()
    out2.close(clear=True)
    assert out2.driver.deinited is True
    assert out2.driver.pixels == [(0, 0, 0)] * 4


def test_hardware_output_auto_fallback_and_clear(hw, monkeypatch):
    _, _, _, created = fake_modules(monkeypatch)
    mod = sys.modules["pixelfx_web.hardware"]
    cfg = {"pin": "D18", "num_pixels": 4, "pixel_order": "BRG", "chipset": "WS2812B",
           "frequency": 800000, "dma": 10, "invert": False, "hardware_backend": "auto"}

    # Auto falls back from neopixel (which doesn't support BRG) to rpi_ws281x.
    out = mod.HardwareOutput(cfg)
    assert out.backend == "rpi_ws281x"

    cfg["hardware_backend"] = "nope"
    with pytest.raises(RuntimeError, match="Unknown hardware backend"):
        mod.HardwareOutput(cfg)

    # clear_hardware_output is best-effort and clears + cleans up the driver.
    mod.clear_hardware_output({"hardware_enabled": False})
    assert len(created) == 1
    mod.clear_hardware_output(cfg | {"hardware_enabled": True, "hardware_backend": "auto"})
    assert created[-1].pixels == [0] * 4
    assert created[-1].cleaned_up is True

    driver = FakeDriver(2)
    driver.deinit = None
    driver.cleanup = lambda: setattr(driver, "cleaned", True)
    adapter = mod.HardwareOutput.__new__(mod.HardwareOutput)
    adapter.driver = driver
    adapter.close()
    assert driver.cleaned is True


def test_hardware_test_helper_and_max_brightness_persistence(hw, monkeypatch):
    fake_modules(monkeypatch)
    mod = sys.modules["pixelfx_web.hardware"]
    monkeypatch.setattr(mod.time, "sleep", lambda _s: None)

    with pytest.raises(ValueError, match="No controller"):
        mod.test_hardware()

    disabled = hw.save_strip({"name": "Virtual", "pin": "D18", "num_pixels": 3, "max_brightness": 1.5})
    assert disabled["max_brightness"] == 1.0
    with pytest.raises(ValueError, match="disabled"):
        mod.test_hardware(disabled["id"])

    saved = hw.save_strip({"name": "Physical", "pin": "D18", "num_pixels": 3, "max_brightness": 0.3,
                           "is_active": True, "hardware_enabled": True, "hardware_backend": "neopixel"},
                          strip_id=disabled["id"])
    assert saved["max_brightness"] == 0.3
    result = mod.test_hardware()
    assert result == {"ok": True, "backend": "neopixel", "strip": "Physical", "pixels": 3}

    # Verify Controllers tab template dropped D4 and includes max brightness + backend notes.
    from scripts.pixelfx_web import ui
    assert 'value="D4"' not in ui.HTML
    assert 'id="cfgMaxBrightness"' in ui.HTML
    assert 'id="cfgBackendNote"' in ui.HTML
