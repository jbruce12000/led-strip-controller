"""
pixelfx - a small effects/utility library built on top of Adafruit NeoPixel.

Quick start:
    from pixelfx import NeoPixelFX, colors

    # Wrap an existing neopixel.NeoPixel object:
    fx = NeoPixelFX(existing_strip)
    fx.rainbow_cycle()
    fx.comet(colors.CYAN)

You can also use the functional helpers in `pixelfx.effects` directly with any
NeoPixel-compatible strip.
"""

from .core import NeoPixelFX
from . import colors
from . import effects
from .utils import MockStrip

__all__ = ["NeoPixelFX", "colors", "effects", "MockStrip"]
__version__ = "0.1.0"
