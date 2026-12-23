"""
Local demo using the in-memory MockStrip (no Raspberry Pi / LEDs required).

Run:
    ./venv/bin/python scripts/demo_mock.py
"""

import os
import sys

# Allow running from the project root without installing the package
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pixelfx import NeoPixelFX, colors, MockStrip


def main():
    # Create a fake 12-pixel strip
    strip = MockStrip(12, auto_write=False)
    fx = NeoPixelFX(strip)

    print("Filling red...")
    fx.fill(colors.RED)
    print(strip.as_list())

    print("Green wipe...")
    fx.color_wipe(colors.GREEN, duration_ms=100)
    print(strip.as_list())

    print("Gradient blue -> orange...")
    fx.gradient(colors.BLUE, colors.ORANGE)
    print(strip.as_list())

    print("Sparkle...")
    fx.sparkle(colors.WHITE, wait=0.0, iterations=5, density=0.3)
    print(strip.as_list())

    print("Clear...")
    fx.clear()
    print(strip.as_list())

    print(f"show() was called {strip.show_calls} times")
    print("Demo complete.")


if __name__ == "__main__":
    main()
