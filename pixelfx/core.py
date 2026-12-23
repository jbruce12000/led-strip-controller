"""High-level NeoPixelFX controller that wraps a NeoPixel strip."""

from __future__ import annotations

from . import colors as _colors
from . import effects as _effects


class NeoPixelFX:
    """
    A convenience wrapper around an Adafruit NeoPixel (or any compatible strip).

    You can pass an existing strip object, or provide a pin and count to create one.

    Examples:
        # Wrap an existing strip
        import board, neopixel
        strip = neopixel.NeoPixel(board.D18, 30, brightness=0.3, auto_write=False)
        fx = NeoPixelFX(strip)

        # Or let NeoPixelFX create the strip (requires board pin)
        fx = NeoPixelFX(pin=board.D18, n=30, brightness=0.3, auto_write=False)

    The underlying strip is available as `fx.pixels`.
    """

    def __init__(self, pixels=None, *, pin=None, n: int = 0, bpp: int = 3,
                 brightness: float = 1.0, auto_write: bool = True, pixel_order: str = None):
        if pixels is None:
            if pin is None or n <= 0:
                raise ValueError("Provide either an existing 'pixels' strip or both 'pin' and 'n'.")
            try:
                import neopixel  # type: ignore
            except Exception as e:  # pragma: no cover - hardware dependency
                raise RuntimeError(
                    "Could not import the 'neopixel' module. "
                    "Install adafruit-circuitpython-neopixel or pass an existing pixels object."
                ) from e

            kwargs = {
                "n": n,
                "bpp": bpp,
                "brightness": brightness,
                "auto_write": auto_write,
            }
            if pixel_order is not None:
                kwargs["pixel_order"] = pixel_order
            pixels = neopixel.NeoPixel(pin, **kwargs)

        self.pixels = pixels

    def __len__(self) -> int:
        return len(self.pixels)

    def __getitem__(self, index):
        return self.pixels[index]

    def __setitem__(self, index, value):
        self.pixels[index] = _colors.normalize_color(value)

    def __repr__(self) -> str:
        return f"<NeoPixelFX n={len(self)}>"

    # --- basic delegates ---
    @property
    def brightness(self):
        return getattr(self.pixels, "brightness", None)

    @brightness.setter
    def brightness(self, value):
        self.pixels.brightness = value

    def show(self):
        _effects._show(self.pixels)

    def fill(self, color, show: bool = True):
        _effects.fill(self.pixels, color, show=show)

    def clear(self):
        _effects.clear(self.pixels)

    def set_pixel(self, index: int, color, show: bool = True):
        _effects.set_pixel(self.pixels, index, color, show=show)

    def set_range(self, start: int, end: int, color, show: bool = True):
        _effects.set_range(self.pixels, start, end, color, show=show)

    def set_all(self, colors, show: bool = True):
        _effects.set_all(self.pixels, colors, show=show)

    # --- effects ---
    def color_wipe(self, color, duration_ms: int = 1000, reverse: bool = False):
        _effects.color_wipe(self.pixels, color, duration_ms=duration_ms, reverse=reverse)

    def color_wipe_clear(self, color, duration_ms: int = 1000, clear_duration_ms: int = None):
        _effects.color_wipe_clear(self.pixels, color, duration_ms=duration_ms, clear_duration_ms=clear_duration_ms)

    def blink(self, color, times: int = 3, on_time: float = 0.3, off_time: float = 0.3):
        _effects.blink(self.pixels, color, times=times, on_time=on_time, off_time=off_time)

    def strobe(self, color, flashes: int = 10, on_time: float = 0.05, off_time: float = 0.05):
        _effects.strobe(self.pixels, color, flashes=flashes, on_time=on_time, off_time=off_time)

    def pulse(self, color, steps: int = 50, wait: float = 0.02, cycles: int = 1):
        _effects.pulse(self.pixels, color, steps=steps, wait=wait, cycles=cycles)

    def breathe(self, color, steps: int = 50, wait: float = 0.02, cycles: int = 1):
        _effects.breathe(self.pixels, color, steps=steps, wait=wait, cycles=cycles)

    def theater_chase(self, color, duration_ms: int = 1000, iterations: int = 10, spacing: int = 3):
        _effects.theater_chase(self.pixels, color, duration_ms=duration_ms, iterations=iterations, spacing=spacing)

    def theater_chase_rainbow(self, duration_ms: int = 1000, iterations: int = 10, spacing: int = 3):
        _effects.theater_chase_rainbow(self.pixels, duration_ms=duration_ms, iterations=iterations, spacing=spacing)

    def chase(self, direction: str = "out", color=_colors.WHITE, brightness: float = 1.0,
              duration_ms: int = 1000, iterations: int = 1, every_n: int = 1, offset: int = 0):
        _effects.chase(self.pixels, direction=direction, color=color, brightness=brightness,
                       duration_ms=duration_ms, iterations=iterations, every_n=every_n, offset=offset)

    def chase_range(self, direction: str = "out", start_color=_colors.RED,
                    end_color=_colors.BLUE, brightness: float = 1.0, duration_ms: int = 1000,
                    iterations: int = 1, every_n: int = 1, offset: int = 0):
        _effects.chase_range(self.pixels, direction=direction, start_color=start_color,
                             end_color=end_color, brightness=brightness, duration_ms=duration_ms,
                             iterations=iterations, every_n=every_n, offset=offset)

    def comet(self, color, duration_ms: int = 1000, iterations: int = 1, tail: int = 8, bg=_colors.BLACK, direction: str = "out"):
        _effects.comet(self.pixels, color, duration_ms=duration_ms, iterations=iterations, tail=tail, bg=bg, direction=direction)

    def comets_explode(self, color=_colors.WHITE, explode_colors=((255, 0, 0), (0, 255, 0)),
                       tail: int = 6, duration_ms: int = 1000, burst_ms: int = 800,
                       burst_steps: int = 30):
        _effects.comets_explode(self.pixels, color=color, explode_colors=explode_colors,
                                tail=tail, duration_ms=duration_ms, burst_ms=burst_ms,
                                burst_steps=burst_steps)

    def comets_explode_flashy(self, color=_colors.WHITE, explode_colors=((255, 0, 0), (0, 255, 0)),
                              tail: int = 6, duration_ms: int = 1000,
                              flash_count: int = 4, flash_pixels: int = 6,
                              flash_on: float = 0.04, flash_off: float = 0.05,
                              repeats: int = 4):
        _effects.comets_explode_flashy(self.pixels, color=color, explode_colors=explode_colors,
                                       tail=tail, duration_ms=duration_ms,
                                       flash_count=flash_count, flash_pixels=flash_pixels,
                                       flash_on=flash_on, flash_off=flash_off, repeats=repeats)

    def candy_cane(self, colors=None, group_size: int = 10, duration_ms: int = 6000,
                   iterations: int = 1, direction: str = "out"):
        _effects.candy_cane(self.pixels, colors=colors, group_size=group_size,
                            duration_ms=duration_ms, iterations=iterations, direction=direction)

    def bounce(self, colors=None, count: int = 2, size: int = 1, duration_ms: int = 2500,
               iterations: int = 3, tail: int = 6, bg=_colors.BLACK):
        _effects.bounce(self.pixels, colors=colors, count=count, size=size, duration_ms=duration_ms,
                        iterations=iterations, tail=tail, bg=bg)

    def running_lights(self, color=_colors.RED, duration_ms: int = 1000, iterations: int = 2, waves: int = 2):
        _effects.running_lights(self.pixels, color=color, duration_ms=duration_ms, iterations=iterations, waves=waves)

    def ripple(self, color=None, duration_ms: int = 1000, waves: int = 5, fade: float = 0.85,
               center=None, max_radius: int = None):
        _effects.ripple(self.pixels, color=color, duration_ms=duration_ms, waves=waves, fade=fade,
                        center=center, max_radius=max_radius)

    def cylon_multi(self, colors=None, duration_ms: int = 2500, iterations: int = 2,
                    tail: int = 8, bg=_colors.BLACK):
        _effects.cylon_multi(self.pixels, colors=colors, duration_ms=duration_ms, iterations=iterations,
                             tail=tail, bg=bg)

    def breathing_rainbow(self, duration_s: float = 6.0, steps: int = 240, cycles: int = 1):
        _effects.breathing_rainbow(self.pixels, duration_s=duration_s, steps=steps, cycles=cycles)

    def color_morph(self, palettes=None, duration_s: float = 10.0, steps: int = 200, cycles: int = 1):
        _effects.color_morph(self.pixels, palettes=palettes, duration_s=duration_s, steps=steps, cycles=cycles)

    def sunset(self, palettes=None, duration_s: float = 20.0, steps: int = 300, cycles: int = 1):
        _effects.sunset(self.pixels, palettes=palettes, duration_s=duration_s, steps=steps, cycles=cycles)

    def lava_lamp(self, colors=None, blobs: int = 4, duration_s: float = 20.0, steps: int = 300, background=(10, 0, 0)):
        _effects.lava_lamp(self.pixels, colors=colors, blobs=blobs, duration_s=duration_s, steps=steps, background=background)

    def dual_gradient_sweep(self, left_colors=None, right_colors=None, duration_ms: int = 2000,
                            iterations: int = 1, meet_in_middle: bool = True, hold_ms: int = 300,
                            clear_after: bool = True):
        _effects.dual_gradient_sweep(self.pixels, left_colors=left_colors, right_colors=right_colors,
                                     duration_ms=duration_ms, iterations=iterations,
                                     meet_in_middle=meet_in_middle, hold_ms=hold_ms, clear_after=clear_after)

    def scanner(self, color, duration_ms: int = 1000, iterations: int = 3, tail: int = 4, bg=_colors.BLACK):
        _effects.scanner(self.pixels, color, duration_ms=duration_ms, iterations=iterations, tail=tail, bg=bg)

    def rainbow_cycle(self, wait: float = 0.02, iterations: int = 1):
        _effects.rainbow_cycle(self.pixels, wait=wait, iterations=iterations)

    def rainbow(self, wait: float = 0.02, iterations: int = 1):
        _effects.rainbow(self.pixels, wait=wait, iterations=iterations)

    def rainbow_chase(self, duration_ms: int = 6000, iterations: int = 1, size: int = 3):
        _effects.rainbow_chase(self.pixels, duration_ms=duration_ms, iterations=iterations, size=size)

    def sparkle(self, color=_colors.WHITE, wait: float = 0.05, iterations: int = 50,
                density: float = 0.1, bg=_colors.BLACK):
        _effects.sparkle(self.pixels, color=color, wait=wait, iterations=iterations, density=density, bg=bg)

    def twinkle(self, colors=None, density: float = 0.05, decay: float = 0.92,
                iterations: int = 200, wait: float = 0.03, bg=_colors.BLACK):
        _effects.twinkle(self.pixels, colors=colors, density=density, decay=decay,
                         iterations=iterations, wait=wait, bg=bg)

    def alternating(self, colors, show: bool = True):
        _effects.alternating(self.pixels, colors, show=show)

    def gradient(self, start_color, end_color, show: bool = True):
        _effects.gradient(self.pixels, start_color, end_color, show=show)

    def color_cycle(self, colors, wait: float = 0.5, iterations: int = 1):
        _effects.color_cycle(self.pixels, colors, wait=wait, iterations=iterations)

    def fade_in(self, color, steps: int = 50, wait: float = 0.02):
        _effects.fade_in(self.pixels, color, steps=steps, wait=wait)

    def fade_out(self, color=None, steps: int = 50, wait: float = 0.02):
        _effects.fade_out(self.pixels, color, steps=steps, wait=wait)

    def crossfade(self, from_color, to_color, steps: int = 50, wait: float = 0.02):
        _effects.crossfade(self.pixels, from_color, to_color, steps=steps, wait=wait)

    def color_drops(self, duration: float = 2.0, steps: int = 60, color=None, index: int = None, width: int = 10):
        _effects.color_drops(self.pixels, duration=duration, steps=steps, color=color, index=index, width=width)

    def color_drops_every_n(self, every_n: int = 23, duration: float = 2.0, steps: int = 60,
                            color=None, offset: int = 0, width: int = 10):
        _effects.color_drops_every_n(self.pixels, every_n, duration=duration, steps=steps,
                                     color=color, offset=offset, width=width)

    def splat(self, width: int = 20, colors=None, duration_ms: int = 50,
              count: int = 100, gap_ms: int = 200, steps: int = 20):
        _effects.splat(self.pixels, width=width, colors=colors, duration_ms=duration_ms,
                       count=count, gap_ms=gap_ms, steps=steps)

    def firework(self, colors=None, color_steps: int = 40, color_wait: float = 0.02,
                 flash_count: int = 3, flash_pixels: int = 2, flash_on: float = 0.03,
                 flash_off: float = 0.05, repeats: int = 3):
        _effects.firework(self.pixels, colors=colors, color_steps=color_steps, color_wait=color_wait,
                          flash_count=flash_count, flash_pixels=flash_pixels, flash_on=flash_on,
                          flash_off=flash_off, repeats=repeats)

    def firecrackers(self, start_color=_colors.RED, end_color=(255, 200, 0),
                     max_jump: int = 8, flashes: int = 4, flash_at_once: int = 4,
                     flash_on: float = 0.03, flash_off: float = 0.03, direction: str = "out"):
        _effects.firecrackers(self.pixels, start_color=start_color, end_color=end_color,
                              max_jump=max_jump, flashes=flashes, flash_at_once=flash_at_once,
                              flash_on=flash_on, flash_off=flash_off, direction=direction)

    def surge(self, every_n: int = 1, duration: float = 2.0, steps: int = 60,
              color=None, offset: int = 0):
        _effects.surge(self.pixels, every_n=every_n, duration=duration, steps=steps,
                       color=color, offset=offset)

    def flick(self, every_n: int = 1, duration_ms: int = 250, color=None, offset: int = 0):
        _effects.flick(self.pixels, every_n=every_n, duration_ms=duration_ms,
                       color=color, offset=offset)

    def slow_color_change(self, start_color=_colors.RED, end_color=_colors.GREEN,
                          brightness: float = 1.0, duration_s: float = 60.0,
                          every_n: int = 1, offset: int = 0, steps: int = 240,
                          cycles: int = 1):
        _effects.slow_color_change(self.pixels, start_color=start_color, end_color=end_color,
                                   brightness=brightness, duration_s=duration_s, every_n=every_n,
                                   offset=offset, steps=steps, cycles=cycles)

    def halves(self, color_a=_colors.RED, color_b=_colors.GREEN, cycle_s: float = 30.0,
               steps: int = 120):
        _effects.halves(self.pixels, color_a=color_a, color_b=color_b, cycle_s=cycle_s, steps=steps)

    def split_sweep(self, parts: int = 2, color=None, direction: str = "right",
                    duration_ms: int = 1000, brightness: float = 1.0, clear_first: bool = True):
        _effects.split_sweep(self.pixels, parts=parts, color=color, direction=direction,
                             duration_ms=duration_ms, brightness=brightness, clear_first=clear_first)

    # --- utilities ---
    def apply_to_all(self, func):
        """
        Apply a function to each pixel's current color.

        func(color) -> new_color
        """
        for i in range(len(self.pixels)):
            self.pixels[i] = _colors.normalize_color(func(self.pixels[i]))
        _effects._show(self.pixels)

    def snapshot(self):
        """Return a list of the current pixel colors."""
        return [tuple(self.pixels[i]) for i in range(len(self.pixels))]

    def restore(self, colors, show: bool = True):
        """Restore pixels from a previously taken snapshot/list."""
        _effects.set_all(self.pixels, colors, show=show)
