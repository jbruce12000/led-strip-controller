"""Physical LED output adapters and hardware test helper."""

from __future__ import annotations

import re
import time

from pixelfx import colors

from . import db

def clear_hardware_output(cfg: dict) -> None:
    """Best-effort clear of a physical strip when a controller goes off-hours."""
    if not cfg or not cfg.get("hardware_enabled"):
        return
    try:
        output = HardwareOutput(cfg)
        try:
            output.fill((0, 0, 0))
            output.show()
        finally:
            output.close()
    except Exception:
        pass


def _max_brightness(cfg: dict) -> float:
    """Return configured hardware brightness cap in [0.0, 1.0]."""
    raw = cfg.get("max_brightness", 1.0)
    if raw is None or raw == "":
        return 1.0
    try:
        return max(0.0, min(1.0, float(raw)))
    except (TypeError, ValueError):
        return 1.0


def _pwm_channel(pin_num: int) -> int:
    """Return the Raspberry Pi PWM channel for a BCM GPIO pin number."""
    return 1 if int(pin_num) in (13, 19, 41, 45) else 0


def _pack_ws281x_color(color) -> int:
    """Pack an RGB or RGBW tuple into the integer format rpi_ws281x expects."""
    if len(color) >= 4:
        r, g, b, w = color[:4]
        return (int(w) << 24) | (int(r) << 16) | (int(g) << 8) | int(b)
    r, g, b = color[:3]
    return (int(r) << 16) | (int(g) << 8) | int(b)


def _neopixel_pin(name):
    """Resolve a configured pin name (D18/GPIO18/18) to a board pin object."""
    import board

    raw = str(name or "").strip()
    candidates = [raw.upper(), raw.lower()]
    digits = re.search(r"\d+", raw)
    if digits:
        candidates.extend([f"D{digits.group()}", f"GPIO{digits.group()}"])
    for candidate in candidates:
        pin = getattr(board, candidate, None)
        if pin is not None:
            return pin
    raise RuntimeError(f"Board pin {raw!r} is not available on this device")


def _make_neopixel_driver(cfg: dict):
    import neopixel

    order_names = {
        "RGB": "RGB", "GRB": "GRB", "BGR": "BGR", "BRG": "BRG",
        "RGBW": "RGBW", "GRBW": "GRBW",
    }
    order_name = order_names.get(str(cfg.get("pixel_order") or "").upper(), "GRB")
    order = getattr(neopixel, order_name, None)
    if order is None:
        raise RuntimeError(
            f"neopixel backend does not support pixel order {order_name!r}; use rpi_ws281x"
        )
    num_pixels = int(cfg["num_pixels"])
    bpp = 4 if order_name in ("RGBW", "GRBW") else 3
    if bpp == 4 and num_pixels % 3 == 0:
        raise RuntimeError(
            f"neopixel/Blinka misdetects {order_name} ({num_pixels} px) as RGB when 4*n is divisible by 3; use rpi_ws281x"
        )
    kwargs = {
        "brightness": _max_brightness(cfg),
        "auto_write": False,
        "pixel_order": order,
    }
    if bpp == 4:
        kwargs["bpp"] = 4
    return neopixel.NeoPixel(_neopixel_pin(cfg["pin"]), num_pixels, **kwargs)


def _make_ws281x_driver(cfg: dict):
    import rpi_ws281x

    digits = re.search(r"\d+", str(cfg["pin"] or ""))
    if not digits:
        raise RuntimeError("rpi_ws281x needs a numeric GPIO pin (for example D18)")
    pin_num = int(digits.group())
    chipset = str(cfg["chipset"] or "").upper()
    order = str(cfg["pixel_order"] or "").upper()
    type_candidates = []
    if chipset == "SK6812" and order in ("RGBW", "GRBW"):
        type_candidates.append(f"SK6812_STRIP_{order}")
    if order in ("RGB", "GRB", "BGR", "BRG", "RGBW", "GRBW"):
        type_candidates.append(f"WS2811_STRIP_{order}")
    type_candidates.append("WS2812_STRIP")
    strip_type = None
    for candidate in type_candidates:
        strip_type = getattr(rpi_ws281x, candidate, None)
        if strip_type is not None:
            break
    if strip_type is None:
        raise RuntimeError("Unsupported chipset/pixel-order combination for rpi_ws281x")

    brightness = int(round(_max_brightness(cfg) * 255))
    strip = rpi_ws281x.PixelStrip(
        int(cfg["num_pixels"]),
        pin_num,
        int(cfg["frequency"]),
        int(cfg["dma"]),
        bool(cfg["invert"]),
        brightness,
        channel=_pwm_channel(pin_num),
        strip_type=strip_type,
    )
    strip.begin()
    return strip


class HardwareOutput:
    """Adapter that mirrors a pixelfx strip onto physical LEDs."""

    def __init__(self, cfg: dict):
        self.cfg = dict(cfg)
        backend = str(self.cfg.get("hardware_backend") or "auto").lower()
        candidates = ["neopixel", "rpi_ws281x"] if backend == "auto" else [backend]
        errors = []
        self.driver = None
        self.backend = backend
        for candidate in candidates:
            try:
                if candidate == "neopixel":
                    driver = _make_neopixel_driver(self.cfg)
                elif candidate == "rpi_ws281x":
                    driver = _make_ws281x_driver(self.cfg)
                else:
                    raise RuntimeError(f"Unknown hardware backend {candidate!r}")
                self.driver = driver
                self.backend = candidate
                break
            except Exception as e:
                errors.append(f"{candidate}: {e}")
        if self.driver is None:
            raise RuntimeError("Hardware output unavailable (" + "; ".join(errors) + ")")
        self._pack_colors = not callable(getattr(self.driver, "fill", None))
        self.n = len(self.driver)
        self._cache = [(0, 0, 0)] * self.n

    def __len__(self):
        return self.n

    def __getitem__(self, index):
        return self._cache[index]

    def __setitem__(self, index, value):
        color = colors.normalize_color(value)
        self._cache[index] = color
        self.driver[index] = _pack_ws281x_color(color) if self._pack_colors else color

    def fill(self, color):
        normalized = colors.normalize_color(color)
        self._cache = [normalized] * self.n
        fill_fn = getattr(self.driver, "fill", None)
        if callable(fill_fn):
            fill_fn(normalized)
        else:
            packed = _pack_ws281x_color(normalized)
            for i in range(self.n):
                self.driver[i] = packed

    def show(self):
        self.driver.show()

    def as_list(self):
        return list(self._cache)

    def close(self, *, clear: bool = False):
        if not clear:
            # NeoPixel.deinit() blanks the strip before releasing the pin; release
            # only the pin so the last frame remains visible on physical LEDs.
            pin = getattr(self.driver, "pin", None)
            pin_deinit = getattr(pin, "deinit", None)
            if callable(pin_deinit):
                try:
                    pin_deinit()
                except Exception:
                    pass
                power = getattr(self.driver, "_power", None)
                power_deinit = getattr(power, "deinit", None)
                if callable(power_deinit):
                    try:
                        power_deinit()
                    except Exception:
                        pass
                return
        elif callable(getattr(self.driver, "deinit", None)):
            try:
                self.driver.deinit()
            except Exception:
                pass
            return
        elif callable(getattr(self.driver, "fill", None)) or hasattr(self.driver, "_cleanup"):
            try:
                self.fill((0, 0, 0))
                self.show()
            except Exception:
                pass

        cleanup = (
            getattr(self.driver, "deinit", None)
            or getattr(self.driver, "cleanup", None)
            or getattr(self.driver, "_cleanup", None)
        )
        if callable(cleanup):
            try:
                cleanup()
            except Exception:
                pass


def test_hardware(strip_id: int | None = None) -> dict:
    """Briefly light the configured physical strip red/green/blue, then clear it."""
    cfg = db.get_strip(strip_id) if strip_id is not None else db.get_active_strip()
    if not cfg:
        raise ValueError("No controller/strip is configured")
    if not cfg.get("hardware_enabled"):
        raise ValueError("Hardware output is disabled for this controller")
    output = HardwareOutput(cfg)
    try:
        for color in ((255, 0, 0), (0, 255, 0), (0, 0, 255)):
            output.fill(color)
            output.show()
            time.sleep(0.25)
        output.fill((0, 0, 0))
        output.show()
    finally:
        output.close()
    return {
        "ok": True,
        "backend": getattr(output, "backend", "unknown"),
        "strip": cfg["name"],
        "pixels": output.n,
    }

