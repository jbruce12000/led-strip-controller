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
    order = getattr(neopixel, order_names.get(cfg["pixel_order"], "GRB"))
    return neopixel.NeoPixel(
        _neopixel_pin(cfg["pin"]),
        int(cfg["num_pixels"]),
        brightness=1.0,
        auto_write=False,
        pixel_order=order,
    )


def _make_ws281x_driver(cfg: dict):
    import rpi_ws281x

    digits = re.search(r"\d+", str(cfg["pin"] or ""))
    if not digits:
        raise RuntimeError("rpi_ws281x needs a numeric GPIO pin (for example D18)")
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

    strip = rpi_ws281x.PixelStrip(
        int(cfg["num_pixels"]), int(digits.group()), int(cfg["frequency"]),
        int(cfg["dma"]), bool(cfg["invert"]), 255, strip_type,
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
        self.n = len(self.driver)
        self._cache = [(0, 0, 0)] * self.n

    def __len__(self):
        return self.n

    def __getitem__(self, index):
        return self._cache[index]

    def __setitem__(self, index, value):
        color = colors.normalize_color(value)
        self._cache[index] = color
        self.driver[index] = color

    def fill(self, color):
        normalized = colors.normalize_color(color)
        self._cache = [normalized] * self.n
        self.driver.fill(normalized)

    def show(self):
        self.driver.show()

    def as_list(self):
        return list(self._cache)

    def close(self):
        cleanup = getattr(self.driver, "deinit", None) or getattr(self.driver, "cleanup", None)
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

