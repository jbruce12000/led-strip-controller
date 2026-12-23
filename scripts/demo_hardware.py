"""
Hardware example for a Raspberry Pi (or other CircuitPython/Blinka board).

Adjust PIN and NUM_PIXELS for your setup, then run with the venv python:
    sudo ./venv/bin/python scripts/demo_hardware.py

Note: On Raspberry Pi, WS2812 access often requires root.
"""

import os
import sys
import time

# Allow running from the project root without installing the package
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import board
import neopixel

from pixelfx import NeoPixelFX, colors

# --- Configuration ---
PIN = board.D18        # GPIO pin connected to the NeoPixels (common: D18 on Pi)
NUM_PIXELS = 30        # Number of pixels in your strip
BRIGHTNESS = 0.3       # 0.0 to 1.0
ORDER = neopixel.GRB   # GRB is common for WS2812; use RGB/GRBW as needed


def main():
    # Create the real Adafruit NeoPixel strip
    strip = neopixel.NeoPixel(
        PIN,
        NUM_PIXELS,
        brightness=BRIGHTNESS,
        auto_write=False,
        pixel_order=ORDER,
    )

    fx = NeoPixelFX(strip)

    print("NeoPixelFX hardware demo - Ctrl+C to exit")
    try:
        while True:
            print("Color wipe red")
            fx.color_wipe(colors.RED, duration_ms=1000)
            fx.color_wipe(colors.BLACK, duration_ms=1000)

            print("Theater chase white")
            fx.theater_chase(colors.WHITE, duration_ms=800, iterations=10)

            print("Rainbow cycle")
            fx.rainbow_cycle(wait=0.01, iterations=2)

            print("Comet cyan")
            fx.comet(colors.CYAN, duration_ms=1000, iterations=2, tail=6)

            print("Scanner magenta")
            fx.scanner(colors.MAGENTA, duration_ms=1000, iterations=3, tail=5)

            print("Pulse gold")
            fx.pulse(colors.GOLD, steps=40, wait=0.01, cycles=2)

            print("Twinkle")
            fx.twinkle(wait=0.08, iterations=60, density=0.15)

            print("Gradient green -> blue")
            fx.gradient(colors.GREEN, colors.BLUE)
            time.sleep(2)

            fx.clear()
            time.sleep(0.5)

    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        fx.clear()


if __name__ == "__main__":
    main()
