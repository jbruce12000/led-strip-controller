"""Animation and visual effects for NeoPixel-compatible strips.

All functions take a `pixels` object as the first argument. The object is
expected to behave like an Adafruit NeoPixel / PixelBuf strip:
  - len(pixels)
  - pixels[i] = color
  - pixels.fill(color)
  - pixels.show()

Colors can be (R, G, B)/(R, G, B, W) tuples or 24-bit ints (0xRRGGBB).
"""

from __future__ import annotations

import math
import random
import time

from .colors import (
    BLACK, active_neutral, active_palette, blend, normalize_color,
    random_color, scale_color, themed_palette, wheel,
)


def _show(pixels) -> None:
    """Call pixels.show() if available."""
    show = getattr(pixels, "show", None)
    if callable(show):
        show()


def _n(pixels) -> int:
    return len(pixels)


def _sleep(seconds: float) -> None:
    if seconds and seconds > 0:
        time.sleep(seconds)


# ---------------------------------------------------------------------------
# Basic operations
# ---------------------------------------------------------------------------

def clear(pixels) -> None:
    """Turn all pixels off."""
    pixels.fill(BLACK)
    _show(pixels)


def clear_random(pixels, duration_ms: int = 5000) -> None:
    """Clear pixels to black one at a time in random order.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total time to clear all pixels (default 5s).
    """
    n = _n(pixels)
    if n <= 0:
        return
    order = list(range(n))
    random.shuffle(order)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)
    for idx in order:
        pixels[idx] = BLACK
        _show(pixels)
        _sleep(step_delay)


def clear_sweep(pixels, duration_ms: int = 5000, direction: str = "random") -> None:
    """Clear pixels to black sweeping across from one side to the other.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total time to clear all pixels (default 5s).
        direction: Sweep direction ("random", "right"/"ltr"/"out", or "left"/"rtl"/"in").
    """
    n = _n(pixels)
    if n <= 0:
        return
    choice = str(direction if direction is not None else "random").lower().strip()
    if choice in ("", "random"):
        reverse = random.choice((False, True))
    elif choice in ("right", "ltr", "out"):
        reverse = False
    elif choice in ("left", "rtl", "in"):
        reverse = True
    else:
        raise ValueError("direction must be 'random', 'right'/'left', 'ltr'/'rtl', or 'out'/'in'")
    indices = range(n - 1, -1, -1) if reverse else range(n)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)
    for idx in indices:
        pixels[idx] = BLACK
        _show(pixels)
        _sleep(step_delay)


def clear_accordian(pixels, width: int = 19, duration_ms: int = 2000) -> None:
    """Clear pixels to black from both edges toward the center of each section.

    Splits the strip into contiguous sections of `width` pixels and clears
    every section symmetrically from its outside edges inward.

    Args:
        pixels: NeoPixel-compatible strip.
        width: Section width in pixels (default 19).
        duration_ms: Total time to clear all pixels (default 2s).
    """
    n = _n(pixels)
    if n <= 0:
        return
    section_width = max(1, int(width))
    sections = [
        (start, min(start + section_width, n) - 1)
        for start in range(0, n, section_width)
    ]
    max_steps = max((end - start + 2) // 2 for start, end in sections)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, max_steps)
    for step in range(max_steps):
        for start, end in sections:
            left = start + step
            right = end - step
            if left <= right:
                pixels[left] = BLACK
                pixels[right] = BLACK
        _show(pixels)
        _sleep(step_delay)


def clear_push(pixels, duration_ms: int = 5000, direction: str = "random") -> None:
    """Push the currently displayed pixels off the strip to black.

    Shifts all pixel colors one position per step toward one end of the strip,
    filling the trailing edge with black until every pixel is off.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total time to push all pixels off (default 5s).
        direction: Push direction ("random", "right"/"ltr"/"out", or "left"/"rtl"/"in").
    """
    n = _n(pixels)
    if n <= 0:
        return
    choice = str(direction if direction is not None else "random").lower().strip()
    if choice in ("", "random"):
        reverse = random.choice((False, True))
    elif choice in ("right", "ltr", "out"):
        reverse = False
    elif choice in ("left", "rtl", "in"):
        reverse = True
    else:
        raise ValueError("direction must be 'random', 'right'/'left', 'ltr'/'rtl', or 'out'/'in'")
    state = [normalize_color(pixels[i]) for i in range(n)]
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)
    for _ in range(n):
        if reverse:
            state = state[1:] + [BLACK]
        else:
            state = [BLACK] + state[:-1]
        for i, color in enumerate(state):
            pixels[i] = color
        _show(pixels)
        _sleep(step_delay)


def clear_fade(pixels, duration_ms: int = 2000, steps: int = 40) -> None:
    """Smoothly fade all currently displayed pixels down to black together.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total fade duration in milliseconds (default 2s).
        steps: Number of dimming frames (default 40).
    """
    n = _n(pixels)
    if n <= 0:
        return
    num_steps = max(1, int(steps))
    initial = [normalize_color(pixels[i]) for i in range(n)]
    step_delay = max(0.0, float(duration_ms) / 1000.0) / num_steps
    for step in range(1, num_steps + 1):
        factor = 1.0 - (step / num_steps)
        if step == num_steps:
            pixels.fill(BLACK)
        else:
            for i, (r, g, b) in enumerate(initial):
                pixels[i] = (int(r * factor), int(g * factor), int(b * factor))
        _show(pixels)
        _sleep(step_delay)


def clear_center(pixels, duration_ms: int = 2000, direction: str = "out") -> None:
    """Clear pixels symmetrically from the center outward or from edges inward.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total time to clear all pixels (default 2s).
        direction: "out" (center to edges), "in" (edges to center), or "random".
    """
    n = _n(pixels)
    if n <= 0:
        return
    choice = str(direction if direction is not None else "out").lower().strip()
    if choice in ("", "random"):
        outward = random.choice((True, False))
    elif choice == "out":
        outward = True
    elif choice == "in":
        outward = False
    else:
        raise ValueError("direction must be 'out', 'in', or 'random'")
    max_steps = (n + 1) // 2
    mid_left = (n - 1) // 2
    mid_right = n // 2
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, max_steps)
    for step in range(max_steps):
        if outward:
            left = mid_left - step
            right = mid_right + step
        else:
            left = step
            right = n - 1 - step
        if 0 <= left < n:
            pixels[left] = BLACK
        if 0 <= right < n:
            pixels[right] = BLACK
        _show(pixels)
        _sleep(step_delay)


def clear_sparkle_fade(pixels, duration_ms: int = 3000) -> None:
    """Fade pixels to black over staggered random start times and decay rates.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total time for all pixels to reach black (default 3s).
    """
    n = _n(pixels)
    if n <= 0:
        return
    num_steps = 40
    initial = [normalize_color(pixels[i]) for i in range(n)]
    schedules = []
    for _ in range(n):
        start = random.uniform(0.0, 0.55)
        span = random.uniform(0.2, 1.0 - start)
        schedules.append((start, span))
    step_delay = max(0.0, float(duration_ms) / 1000.0) / num_steps
    for step in range(1, num_steps + 1):
        t = step / num_steps
        if step == num_steps:
            pixels.fill(BLACK)
        else:
            for i, ((r, g, b), (start, span)) in enumerate(zip(initial, schedules)):
                if t <= start:
                    factor = 1.0
                elif t >= start + span:
                    factor = 0.0
                else:
                    factor = 1.0 - (t - start) / span
                pixels[i] = (int(r * factor), int(g * factor), int(b * factor))
        _show(pixels)
        _sleep(step_delay)


def clear_flicker(pixels, duration_ms: int = 2000, flickers: int = 3) -> None:
    """Clear pixels like a dying bulb that flickers off and back on before black.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total duration in milliseconds (default 2s).
        flickers: Number of off/on flicker cycles (default 3).
    """
    n = _n(pixels)
    if n <= 0:
        return
    count = max(1, int(flickers))
    initial = [normalize_color(pixels[i]) for i in range(n)]
    total_frames = count * 2 + 1
    step_delay = max(0.0, float(duration_ms) / 1000.0) / total_frames
    for i in range(count):
        pixels.fill(BLACK)
        _show(pixels)
        _sleep(step_delay)
        factor = max(0.15, 1.0 - (i + 1) / (count + 1))
        for idx, (r, g, b) in enumerate(initial):
            pixels[idx] = (int(r * factor), int(g * factor), int(b * factor))
        _show(pixels)
        _sleep(step_delay)
    pixels.fill(BLACK)
    _show(pixels)
    _sleep(step_delay)


def clear_split_push(pixels, duration_ms: int = 3000) -> None:
    """Split the strip at the center and push both halves off the outer ends.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total time to push all pixels off (default 3s).
    """
    n = _n(pixels)
    if n <= 0:
        return
    mid = n // 2
    left = [normalize_color(pixels[i]) for i in range(mid)]
    right = [normalize_color(pixels[i]) for i in range(mid, n)]
    steps = max(len(left), len(right))
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, steps)
    for _ in range(steps):
        if left:
            left = left[1:] + [BLACK]
        if right:
            right = [BLACK] + right[:-1]
        for i, color in enumerate(left + right):
            pixels[i] = color
        _show(pixels)
        _sleep(step_delay)


def clear_crt(pixels, duration_ms: int = 1500) -> None:
    """Collapse the strip to a bright center dot that fades out like a CRT.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_ms: Total duration in milliseconds (default 1.5s).
    """
    n = _n(pixels)
    if n <= 0:
        return
    total_s = max(0.0, float(duration_ms) / 1000.0)
    collapse_steps = max(0, (n - 1) // 2)
    fade_steps = 10
    collapse_delay = (total_s * 0.65) / collapse_steps if collapse_steps > 0 else 0.0
    fade_delay = (total_s * (0.35 if collapse_steps > 0 else 1.0)) / fade_steps

    for step in range(collapse_steps):
        pixels[step] = BLACK
        pixels[n - 1 - step] = BLACK
        _show(pixels)
        _sleep(collapse_delay)

    mid_left = (n - 1) // 2
    mid_right = n // 2
    for step in range(fade_steps):
        factor = 1.0 - (step / (fade_steps - 1)) if fade_steps > 1 else 0.0
        val = int(255 * factor)
        dot = BLACK if step == fade_steps - 1 else (val, val, val)
        pixels.fill(BLACK)
        pixels[mid_left] = dot
        pixels[mid_right] = dot
        _show(pixels)
        _sleep(fade_delay)


def fill(pixels, color, show: bool = True) -> None:
    """Fill all pixels with a single color."""
    pixels.fill(normalize_color(color))
    if show:
        _show(pixels)


def set_pixel(pixels, index: int, color, show: bool = True) -> None:
    """Set a single pixel to a color (with bounds checking)."""
    n = _n(pixels)
    if 0 <= index < n:
        pixels[index] = normalize_color(color)
        if show:
            _show(pixels)


def set_range(pixels, start: int, end: int, color, show: bool = True) -> None:
    """Set a range of pixels [start, end) to a color."""
    n = _n(pixels)
    start = max(0, int(start))
    end = min(n, int(end))
    c = normalize_color(color)
    for i in range(start, end):
        pixels[i] = c
    if show:
        _show(pixels)


def set_all(pixels, colors, show: bool = True) -> None:
    """
    Set pixels from an iterable of colors.

    If fewer colors than pixels are provided, remaining pixels are unchanged.
    If more are provided, extras are ignored.
    """
    n = _n(pixels)
    for i, color in enumerate(colors):
        if i >= n:
            break
        pixels[i] = normalize_color(color)
    if show:
        _show(pixels)


# ---------------------------------------------------------------------------
# Wipes / fills
# ---------------------------------------------------------------------------

def color_wipe(pixels, color, duration_ms: int = 1000, reverse: bool = False) -> None:
    """Light up pixels one by one in order (total time = duration_ms across the strip)."""
    n = _n(pixels)
    c = normalize_color(color)
    indices = range(n - 1, -1, -1) if reverse else range(n)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)
    for i in indices:
        pixels[i] = c
        _show(pixels)
        _sleep(step_delay)


def color_wipe_clear(pixels, color, duration_ms: int = 1000, clear_duration_ms: int = None) -> None:
    """Wipe a color across, then wipe off (black) across (each pass = duration_ms)."""
    if clear_duration_ms is None:
        clear_duration_ms = duration_ms
    color_wipe(pixels, color, duration_ms=duration_ms)
    color_wipe(pixels, BLACK, duration_ms=clear_duration_ms)


# ---------------------------------------------------------------------------
# Blink / strobe / pulse
# ---------------------------------------------------------------------------

def blink(pixels, color, times: int = 3, on_time: float = 0.3, off_time: float = 0.3) -> None:
    """Blink all pixels on and off."""
    c = normalize_color(color)
    for _ in range(max(0, int(times))):
        pixels.fill(c)
        _show(pixels)
        _sleep(on_time)
        pixels.fill(BLACK)
        _show(pixels)
        _sleep(off_time)


def strobe(pixels, color, flashes: int = 10, on_time: float = 0.05, off_time: float = 0.05) -> None:
    """Fast strobe effect."""
    blink(pixels, color, times=flashes, on_time=on_time, off_time=off_time)


def pulse(pixels, color, steps: int = 50, wait: float = 0.02, cycles: int = 1) -> None:
    """
    Smoothly fade a color in and out (breathe effect).

    `steps` controls smoothness per fade direction.
    """
    c = normalize_color(color)
    steps = max(1, int(steps))
    for _ in range(max(1, int(cycles))):
        # fade in
        for s in range(steps + 1):
            factor = s / steps
            pixels.fill(scale_color(c, factor))
            _show(pixels)
            _sleep(wait)
        # fade out
        for s in range(steps, -1, -1):
            factor = s / steps
            pixels.fill(scale_color(c, factor))
            _show(pixels)
            _sleep(wait)


def breathe(pixels, color, steps: int = 50, wait: float = 0.02, cycles: int = 1) -> None:
    """Alias for pulse()."""
    pulse(pixels, color, steps=steps, wait=wait, cycles=cycles)


# ---------------------------------------------------------------------------
# Chases / movement
# ---------------------------------------------------------------------------

def theater_chase(pixels, color, duration_ms: int = 1000, iterations: int = 10, spacing: int = 3) -> None:
    """Theater-marquee style chase (every Nth pixel lit, shifting).

    `duration_ms` is the total time for one pass/cycle across the strip.
    """
    n = _n(pixels)
    c = normalize_color(color)
    spacing = max(1, int(spacing))
    frame_delay = max(0.0, float(duration_ms) / 1000.0) / spacing
    for j in range(max(0, int(iterations))):
        for offset in range(spacing):
            for i in range(n):
                pixels[i] = c if (i + offset) % spacing == 0 else BLACK
            _show(pixels)
            _sleep(frame_delay)


def theater_chase_rainbow(pixels, duration_ms: int = 1000, iterations: int = 10, spacing: int = 3) -> None:
    """Theater chase with cycling rainbow colors.

    `duration_ms` is the total time for one pass/cycle across the strip.
    """
    n = _n(pixels)
    spacing = max(1, int(spacing))
    frame_delay = max(0.0, float(duration_ms) / 1000.0) / spacing
    for j in range(max(0, int(iterations))):
        for offset in range(spacing):
            for i in range(n):
                if (i + offset) % spacing == 0:
                    pixels[i] = wheel((i * 256 // max(1, n) + j * 4) & 255)
                else:
                    pixels[i] = BLACK
            _show(pixels)
            _sleep(frame_delay)


def chase(pixels, direction: str = "out", color=(255, 255, 255), brightness: float = 1.0,
          duration_ms: int = 1000, iterations: int = 1, every_n: int = 1, offset: int = 0) -> None:
    """
    Light one pixel at a time in sequence, then clear it before moving to the next.

    Args:
        pixels: NeoPixel-compatible strip.
        direction: One of "out", "in", "out_in", "in_out".
            - out: from start to end
            - in: from end to start
            - out_in: out then back in (bounce)
            - in_out: in then back out (bounce)
        color: Pixel color.
        brightness: Color brightness scale (0.0 to 1.0).
        duration_ms: Total time in milliseconds for one pass across the strip. Default 1000.
        iterations: Number of times to repeat the sequence.
        every_n: Step size (1 = every pixel, 3 = every 3rd pixel).
        offset: Starting offset for the pixel selection.
    """
    n = _n(pixels)
    if n <= 0:
        return

    every_n = max(1, int(every_n))
    start = max(0, int(offset))

    c = scale_color(normalize_color(color), brightness)
    direction = str(direction).lower().strip()

    out_seq = list(range(start, n, every_n))
    if not out_seq:
        return
    in_seq = list(reversed(out_seq))

    if direction == "out":
        seq = out_seq
    elif direction == "in":
        seq = in_seq
    elif direction == "out_in":
        # bounce: out then in, avoid repeating end/start points
        seq = out_seq + in_seq[1:-1] if len(out_seq) > 1 else out_seq
    elif direction == "in_out":
        # bounce: in then out, avoid repeating end/start points
        seq = in_seq + out_seq[1:-1] if len(out_seq) > 1 else in_seq
    else:
        raise ValueError("direction must be one of: 'out', 'in', 'out_in', 'in_out'")

    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, len(out_seq))

    for _ in range(max(1, int(iterations))):
        for idx in seq:
            pixels.fill(BLACK)
            pixels[idx] = c
            _show(pixels)
            _sleep(step_delay)
    # leave strip black after chase
    pixels.fill(BLACK)
    _show(pixels)


def chase_range(pixels, direction: str = "out", start_color=(255, 0, 0),
                end_color=(0, 0, 255), brightness: float = 1.0, duration_ms: int = 1000,
                iterations: int = 1, every_n: int = 1, offset: int = 0) -> None:
    """
    Light one pixel at a time in sequence, with color interpolated from
    start_color to end_color across the sequence. Each pixel turns off before
    the next one lights.

    Args:
        pixels: NeoPixel-compatible strip.
        direction: One of "out", "in", "out_in", "in_out".
            - out: from start to end
            - in: from end to start
            - out_in: out then back in (bounce)
            - in_out: in then back out (bounce)
        start_color: Color at the beginning of the sequence.
        end_color: Color at the end of the sequence.
        brightness: Brightness scale (0.0 to 1.0).
        duration_ms: Total time in milliseconds for one pass across the strip. Default 1000.
        iterations: Number of times to repeat the sequence.
        every_n: Step size (1 = every pixel, 3 = every 3rd pixel).
        offset: Starting offset for pixel selection.
    """
    n = _n(pixels)
    if n <= 0:
        return

    every_n = max(1, int(every_n))
    start = max(0, int(offset))
    direction = str(direction).lower().strip()

    sc = scale_color(normalize_color(start_color), brightness)
    ec = scale_color(normalize_color(end_color), brightness)

    out_seq = list(range(start, n, every_n))
    if not out_seq:
        return
    in_seq = list(reversed(out_seq))

    if direction == "out":
        seq = out_seq
    elif direction == "in":
        seq = in_seq
    elif direction == "out_in":
        # bounce: out then in, avoid repeating end/start points
        seq = out_seq + in_seq[1:-1] if len(out_seq) > 1 else out_seq
    elif direction == "in_out":
        # bounce: in then out, avoid repeating end/start points
        seq = in_seq + out_seq[1:-1] if len(out_seq) > 1 else in_seq
    else:
        raise ValueError("direction must be one of: 'out', 'in', 'out_in', 'in_out'")

    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, len(out_seq))

    for _ in range(max(1, int(iterations))):
        total = max(1, len(seq) - 1)
        for step, idx in enumerate(seq):
            t = step / total
            pixels.fill(BLACK)
            pixels[idx] = blend(sc, ec, t)
            _show(pixels)
            _sleep(step_delay)

    # leave strip black after chase
    pixels.fill(BLACK)
    _show(pixels)


def comet(pixels, color, duration_ms: int = 1000, iterations: int = 1, tail: int = 8,
          bg: tuple = BLACK, direction: str = "out") -> None:
    """
    A moving comet with a fading tail.

    `tail` is the length of the fading trail behind the head.
    `duration_ms` is the total time for one pass across the strip.
    `direction`: "out" (left-to-right) or "in" (right-to-left).
    """
    n = _n(pixels)
    c = normalize_color(color)
    bgc = normalize_color(bg)
    tail = max(1, int(tail))
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)

    direction = str(direction).lower().strip()
    if direction in ("out", "right", "ltr"):
        head_range = range(n + tail)
        dir_step = 1
    elif direction in ("in", "left", "rtl"):
        head_range = range(n - 1, -tail - 1, -1)
        dir_step = -1
    else:
        raise ValueError("direction must be 'out' or 'in'")

    for _ in range(max(1, int(iterations))):
        for head in head_range:
            pixels.fill(bgc)
            for t in range(tail + 1):
                idx = head - (t * dir_step)
                if 0 <= idx < n:
                    factor = 1.0 - (t / float(tail + 1))
                    # blend toward bg for a nice tail
                    pixels[idx] = blend(bgc, c, factor)
            _show(pixels)
            _sleep(step_delay)


def splat(pixels, width: int = 20, colors=None, duration_ms: int = 50,
          count: int = 100, gap_ms: int = 200, steps: int = 20) -> None:
    """
    Random splats of color that splash outward from their centers.

    Each splat is `width` pixels wide, starts at the center, and expands to the
    edges over `duration_ms`. The center is bright, with a steep falloff to much
    darker edges. Colors are chosen randomly from the palette (default red,
    green, gold, blue), and each splat's location is random.

    Splats are not cleared between runs; they remain until a later splat
    overwrites those pixels.

    Args:
        pixels: NeoPixel-compatible strip.
        width: Splat width in pixels.
        colors: Palette to choose from (default red, green, gold, blue).
        duration_ms: Time for one splat to splash outward.
        count: Number of splats to run.
        gap_ms: Hold time after each splat finishes.
        steps: Animation steps per splat.
    """
    n = _n(pixels)
    if n <= 0:
        return

    default_palette = [(255, 0, 0), (0, 255, 0), (255, 215, 0), (0, 0, 255)]
    if colors is None:
        palette = themed_palette(default_palette)
    else:
        palette = [normalize_color(c) for c in colors]
    if not palette:
        palette = themed_palette(default_palette)

    width = max(1, int(width))
    steps = max(1, int(steps))
    count = max(1, int(count))
    step_delay = max(0.0, float(duration_ms) / 1000.0) / steps

    # Keep a persistent canvas so existing splats stay visible and are only
    # replaced where the new splat expands over them.
    canvas = [normalize_color(pixels[i]) for i in range(n)]

    for _ in range(count):
        color = random.choice(palette)
        center = random.randrange(n) if n > 1 else 0
        half = width / 2.0

        for s in range(steps + 1):
            radius = (s / steps) * half  # 0 -> half width
            for i in range(n):
                dist = abs(i - center)
                if dist <= radius:
                    # bright center with a steep falloff to dim edges
                    t = min(1.0, dist / max(1.0, half))
                    factor = 1.0 - 0.92 * (t ** 1.3)
                    canvas[i] = scale_color(color, factor)
                pixels[i] = canvas[i]
            _show(pixels)
            _sleep(step_delay)

        if gap_ms > 0:
            _sleep(max(0.0, float(gap_ms) / 1000.0))


def firecrackers(pixels, start_color=(255, 0, 0), end_color=(255, 200, 0),
                 max_jump: int = 8, flashes: int = 4, flash_at_once: int = 4,
                 flash_on: float = 0.03, flash_off: float = 0.03, direction: str = "out") -> None:
    """
    Firecracker flashes that reveal an underlying gradient.

    Starts on one side and jumps ahead by a random number of pixels (up to
    max_jump). As the fire spreads forward, multiple pixels behind the front
    flash bright white on/off at the same time (like explosions), then settle
    to their underlying gradient color. Pixels behind the front are filled in
    random order.

    Args:
        pixels: NeoPixel-compatible strip.
        start_color: Gradient color at the starting side.
        end_color: Gradient color at the ending side.
        max_jump: Maximum random jump size in pixels.
        flashes: Number of white flashes per pixel.
        flash_at_once: Max number of pixels that flash simultaneously (random 1..max).
        flash_on: Seconds white flash stays on.
        flash_off: Seconds between flashes.
        direction: "out" (left-to-right) or "in" (right-to-left).
    """
    n = _n(pixels)
    if n <= 0:
        return

    sc = normalize_color(start_color)
    ec = normalize_color(end_color)
    max_jump = max(1, int(max_jump))
    flashes = max(1, int(flashes))
    flash_at_once = max(1, int(flash_at_once))

    direction = str(direction).lower().strip()
    if direction in ("out", "right", "ltr"):
        indices = list(range(n))
    elif direction in ("in", "left", "rtl"):
        indices = list(range(n - 1, -1, -1))
    else:
        raise ValueError("direction must be 'out' or 'in'")

    # underlying gradient mapped to physical pixel index
    gradient = [(0, 0, 0)] * n
    total = max(1, n - 1)
    for pos, idx in enumerate(indices):
        t = pos / total
        gradient[idx] = blend(sc, ec, t)

    revealed = [False] * n
    remaining = {}  # idx -> flashes left
    pixels.fill(BLACK)
    _show(pixels)

    pos = 0  # position in `indices` (directional order)
    while pos < n or remaining:
        # spread the fire front forward in random jumps, but keep it tight
        # (only advance when the flashing has mostly caught up)
        while pos < n and len(remaining) < flash_at_once + 2:
            jump = random.randint(1, max_jump)
            new_pos = min(n, pos + jump)
            for idx in indices[pos:new_pos]:
                if not revealed[idx] and idx not in remaining:
                    remaining[idx] = flashes
            pos = new_pos

        if not remaining:
            break

        # pick several unrevealed pixels behind the front to flash at once (random up to max)
        candidates = list(remaining.keys())
        count = random.randint(1, min(flash_at_once, len(candidates)))
        active = random.sample(candidates, count)

        # flash on (white explosion)
        for idx in active:
            pixels[idx] = active_neutral()
        _show(pixels)
        _sleep(max(0.0, float(flash_on)))

        # flash off / reveal settled gradient
        for idx in active:
            remaining[idx] -= 1
            if remaining[idx] <= 0:
                pixels[idx] = gradient[idx]
                revealed[idx] = True
                del remaining[idx]
            else:
                pixels[idx] = (0, 0, 0)
        _show(pixels)
        _sleep(max(0.0, float(flash_off)))

    # ensure full gradient is shown at end
    for i in range(n):
        pixels[i] = gradient[i]
    _show(pixels)


def comets_explode(pixels, color=(255, 255, 255), explode_colors=((255, 0, 0), (0, 255, 0)),
                   tail: int = 6, duration_ms: int = 1000, burst_ms: int = 800,
                   burst_steps: int = 30) -> None:
    """
    Two comets travel from the outside edges to the center, then explode outward.

    Args:
        pixels: NeoPixel-compatible strip.
        color: Comet/tail color (default white).
        explode_colors: Two colors for the outward explosion (default red, green).
        tail: Length of each comet tail.
        duration_ms: Time for the comets to travel from edges to center.
        burst_ms: Time for the explosion burst animation.
        burst_steps: Number of animation steps for the explosion.
    """
    n = _n(pixels)
    if n <= 0:
        return

    c = normalize_color(color)
    tail = max(1, int(tail))
    burst_steps = max(1, int(burst_steps))

    # normalize explosion colors
    if not explode_colors or len(explode_colors) < 2:
        explode_colors = themed_palette([(255, 0, 0), (0, 255, 0)])
    ec1 = normalize_color(explode_colors[0])
    ec2 = normalize_color(explode_colors[1] if len(explode_colors) > 1 else explode_colors[0])

    mid_left = (n - 1) // 2
    mid_right = n // 2
    steps_to_center = max(1, mid_right)  # distance from edge to center
    step_delay = max(0.0, float(duration_ms) / 1000.0) / steps_to_center

    # 1) Two comets move from outside to center
    # left comet head moves 0 -> mid_left, right comet head moves n-1 -> mid_right
    max_head = mid_right  # how many steps
    for step in range(max_head + 1):
        pixels.fill(BLACK)
        left_head = step
        right_head = (n - 1) - step

        # draw left comet (moving right)
        for t in range(tail + 1):
            idx = left_head - t
            if 0 <= idx < n:
                factor = 1.0 - (t / float(tail + 1))
                pix = blend((0, 0, 0), c, factor)
                # don't overwrite brighter pixel
                pixels[idx] = pix

        # draw right comet (moving left)
        for t in range(tail + 1):
            idx = right_head + t
            if 0 <= idx < n:
                factor = 1.0 - (t / float(tail + 1))
                pix = blend((0, 0, 0), c, factor)
                existing = pixels[idx]
                # simple max blend to keep bright collision
                if isinstance(existing, (tuple, list)):
                    pixels[idx] = tuple(max(int(existing[k]), int(pix[k])) for k in range(min(len(existing), len(pix))))
                else:
                    pixels[idx] = pix

        _show(pixels)
        _sleep(step_delay)

    # 2) Explosion burst outward from center
    burst_delay = max(0.0, float(burst_ms) / 1000.0) / burst_steps
    max_radius = max(mid_left, n - 1 - mid_right) + 1

    for s in range(burst_steps + 1):
        pixels.fill(BLACK)
        # radius grows then fades
        progress = s / burst_steps
        radius = progress * max_radius
        # intensity peaks early then fades
        if progress < 0.2:
            intensity = progress / 0.2
        else:
            intensity = max(0.0, 1.0 - ((progress - 0.2) / 0.8))

        for r in range(max_radius + 1):
            # only draw up to current radius
            if r > radius + 1:
                continue
            # fade by distance from center
            dist_fade = max(0.0, 1.0 - (r / max(1, max_radius)))
            factor = max(0.0, min(1.0, intensity * (0.4 + 0.6 * dist_fade)))

            left_idx = mid_left - r
            right_idx = mid_right + r

            # alternate / split colors outward: inner red, outer green mix
            # left side uses ec1, right side uses ec2, with blend
            color_left = blend(ec1, ec2, min(1.0, r / max(1, max_radius)))
            color_right = blend(ec2, ec1, min(1.0, r / max(1, max_radius)))

            if 0 <= left_idx < n:
                pixels[left_idx] = scale_color(color_left, factor)
            if 0 <= right_idx < n:
                pixels[right_idx] = scale_color(color_right, factor)

        # bright center flash
        center_flash = scale_color(active_neutral(), intensity * 0.8)
        if 0 <= mid_left < n:
            pixels[mid_left] = tuple(max(int(pixels[mid_left][k]), int(center_flash[k])) for k in range(3))
        if 0 <= mid_right < n:
            pixels[mid_right] = tuple(max(int(pixels[mid_right][k]), int(center_flash[k])) for k in range(3))

        _show(pixels)
        _sleep(burst_delay)

    clear(pixels)


def comets_explode_flashy(pixels, color=(255, 255, 255), explode_colors=((255, 0, 0), (0, 255, 0)),
                          tail: int = 6, duration_ms: int = 1000,
                          flash_count: int = 4, flash_pixels: int = 6,
                          flash_on: float = 0.04, flash_off: float = 0.05,
                          repeats: int = 4) -> None:
    """
    Two comets travel from the outside edges to the center, then explode into
    flashing bursts (like the end of firework).

    Args:
        pixels: NeoPixel-compatible strip.
        color: Comet/tail color (default white).
        explode_colors: Colors used for explosion flashes (default red, green).
        tail: Length of each comet tail.
        duration_ms: Time for the comets to travel from edges to center.
        flash_count: Number of flashes per burst.
        flash_pixels: Number of random pixels per flash.
        flash_on: Seconds each flash stays on.
        flash_off: Seconds between flashes.
        repeats: Number of flash bursts.
    """
    n = _n(pixels)
    if n <= 0:
        return

    c = normalize_color(color)
    tail = max(1, int(tail))

    if not explode_colors or len(explode_colors) < 1:
        explode_colors = themed_palette([(255, 0, 0), (0, 255, 0)])
    flash_palette = [normalize_color(x) for x in explode_colors]

    mid_left = (n - 1) // 2
    mid_right = n // 2
    steps_to_center = max(1, mid_right)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / steps_to_center

    # 1) Two comets move from outside to center
    max_head = mid_right
    for step in range(max_head + 1):
        pixels.fill(BLACK)
        left_head = step
        right_head = (n - 1) - step

        for t in range(tail + 1):
            idx = left_head - t
            if 0 <= idx < n:
                factor = 1.0 - (t / float(tail + 1))
                pixels[idx] = blend((0, 0, 0), c, factor)

        for t in range(tail + 1):
            idx = right_head + t
            if 0 <= idx < n:
                factor = 1.0 - (t / float(tail + 1))
                pix = blend((0, 0, 0), c, factor)
                existing = pixels[idx]
                if isinstance(existing, (tuple, list)):
                    pixels[idx] = tuple(max(int(existing[k]), int(pix[k])) for k in range(min(len(existing), len(pix))))
                else:
                    pixels[idx] = pix

        _show(pixels)
        _sleep(step_delay)

    # 2) Flashy explosion like firework end: random pixels flash, new pixels each flash
    flash_pixels = max(1, int(flash_pixels))
    repeats = max(1, int(repeats))
    flash_count = max(1, int(flash_count))

    for _ in range(repeats):
        for _pulse in range(flash_count):
            chosen = random.sample(range(n), min(flash_pixels, n))
            pixels.fill(BLACK)
            for idx in chosen:
                pixels[idx] = random.choice(flash_palette)
            _show(pixels)
            _sleep(max(0.0, float(flash_on)))
            pixels.fill(BLACK)
            _show(pixels)
            _sleep(max(0.0, float(flash_off)))

    clear(pixels)


def candy_cane(pixels, colors=None, group_size: int = 10, duration_ms: int = 6000,
               iterations: int = 1, direction: str = "out") -> None:
    """
    Scroll repeating colored groups along the strip (candy-cane style).

    Args:
        pixels: NeoPixel-compatible strip.
        colors: List of colors for the groups (default red, white).
        group_size: Number of pixels in each group.
        duration_ms: Total time for one full pass/scroll across the strip.
        iterations: Number of passes.
        direction: "out" (left-to-right) or "in" (right-to-left).
    """
    n = _n(pixels)
    if n <= 0:
        return

    default_palette = [(255, 0, 0), (255, 255, 255)]
    if colors is None:
        palette = themed_palette(default_palette)
    else:
        palette = [normalize_color(c) for c in colors]
    if not palette:
        palette = themed_palette(default_palette)

    group_size = max(1, int(group_size))
    iterations = max(1, int(iterations))
    direction = str(direction).lower().strip()

    if direction in ("out", "right", "ltr"):
        step_dir = 1
    elif direction in ("in", "left", "rtl"):
        step_dir = -1
    else:
        raise ValueError("direction must be 'out' or 'in'")

    pattern_len = group_size * len(palette)
    if pattern_len <= 0:
        return

    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)

    for _ in range(iterations):
        for step in range(n):
            offset = (step * step_dir) % pattern_len
            for i in range(n):
                pos = (i + offset) % pattern_len
                group_idx = pos // group_size
                pixels[i] = palette[group_idx % len(palette)]
            _show(pixels)
            _sleep(step_delay)


def scanner(pixels, color, duration_ms: int = 1000, iterations: int = 3, tail: int = 4, bg: tuple = BLACK) -> None:
    """
    Larson scanner (KITT/Cylon) effect: a comet bounces back and forth.

    `duration_ms` is the total time for one pass across the strip.
    """
    n = _n(pixels)
    if n <= 1:
        fill(pixels, color)
        _sleep(max(0.0, float(duration_ms) / 1000.0))
        return
    c = normalize_color(color)
    bgc = normalize_color(bg)
    tail = max(1, int(tail))
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)

    def draw(head: int, direction: int) -> None:
        pixels.fill(bgc)
        for t in range(tail + 1):
            idx = head - (t * direction)
            if 0 <= idx < n:
                factor = 1.0 - (t / float(tail + 1))
                pixels[idx] = blend(bgc, c, factor)
        _show(pixels)
        _sleep(step_delay)

    for _ in range(max(1, int(iterations))):
        for i in range(n):
            draw(i, 1)
        for i in range(n - 2, 0, -1):
            draw(i, -1)


# ---------------------------------------------------------------------------
# Rainbow effects
# ---------------------------------------------------------------------------

def rainbow_cycle(pixels, wait: float = 0.02, iterations: int = 1) -> None:
    """Cycle a rainbow across the whole strip."""
    n = _n(pixels)
    for j in range(256 * max(1, int(iterations))):
        for i in range(n):
            rc_index = ((i * 256 // max(1, n)) + j) & 255
            pixels[i] = wheel(rc_index)
        _show(pixels)
        _sleep(wait)


def rainbow(pixels, wait: float = 0.02, iterations: int = 1) -> None:
    """Spin a rainbow wheel over all pixels uniformly."""
    for j in range(256 * max(1, int(iterations))):
        pixels.fill(wheel(j & 255))
        _show(pixels)
        _sleep(wait)


def rainbow_chase(pixels, duration_ms: int = 6000, iterations: int = 1, size: int = 3) -> None:
    """A rainbow-colored chase that moves along the strip.

    `duration_ms` is the total time for one pass across the strip.
    """
    n = _n(pixels)
    size = max(1, int(size))
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)
    for j in range(max(1, n) * max(1, int(iterations))):
        for i in range(n):
            if (i + j) % size == 0:
                pixels[i] = wheel((i * 256 // max(1, n)) & 255)
            else:
                pixels[i] = BLACK
        _show(pixels)
        _sleep(step_delay)


def wave(
    pixels,
    width: int = 9,
    duration_ms: int = 4000,
    iterations: int = 2,
    colors=None,
    direction: str = "out",
    bg: tuple = BLACK,
) -> None:
    """
    Moving wave bands across the strip.

    Each wave is `width` pixels wide, lightest at the center and darker toward
    the edges. Waves cycle through ROYGBIV colors (or the active theme's palette),
    with a slight brightness variation from one wave to the next.
    """
    n = _n(pixels)
    width = max(3, int(width))
    if width % 2 == 0:
        width += 1
    bgc = normalize_color(bg)

    if colors is None:
        palette = themed_palette([
            (255, 0, 0),      # red
            (255, 127, 0),    # orange
            (255, 255, 0),    # yellow
            (0, 255, 0),      # green
            (0, 0, 255),      # blue
            (75, 0, 130),     # indigo
            (148, 0, 211),    # violet
        ])
    else:
        palette = [normalize_color(c) for c in colors] or [active_neutral()]

    direction = str(direction).lower().strip()
    if direction in ("out", "right", "ltr", "forward"):
        offsets = range(n + width)
    elif direction in ("in", "left", "rtl", "reverse"):
        offsets = range(n + width - 1, -1, -1)
    else:
        raise ValueError("direction must be 'out' or 'in'")

    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)
    half = width // 2
    spacing = width  # distance between wave centers

    for _ in range(max(1, int(iterations))):
        for offset in offsets:
            pixels.fill(bgc)
            # Draw enough waves to cover the strip for this offset.
            wave_index_start = -((offset // spacing) + 3)
            wave_index_end = ((n - offset) // spacing) + 3
            for k in range(wave_index_start, wave_index_end + 1):
                center = offset + (k * spacing)
                base = palette[k % len(palette)]
                # Slightly differing color/brightness from the previous wave.
                tint = 0.82 + (0.18 * ((k * 3) % 4) / 3.0)
                wc = scale_color(base, tint)
                for dx in range(-half, half + 1):
                    idx = center + dx
                    if not (0 <= idx < n):
                        continue
                    dist = abs(dx)
                    # Lightest at center, darker toward edges.
                    factor = 1.0 - (dist / max(1, half)) * 0.75
                    r, g, b = scale_color(wc, factor)
                    pr, pg, pb = pixels[idx]
                    pixels[idx] = (
                        min(255, int(pr) + int(r)),
                        min(255, int(pg) + int(g)),
                        min(255, int(pb) + int(b)),
                    )
            _show(pixels)
            _sleep(step_delay)

    pixels.fill(bgc)
    _show(pixels)


# ---------------------------------------------------------------------------
# Sparkle / twinkle
# ---------------------------------------------------------------------------

def sparkle(pixels, color= (255, 255, 255), wait: float = 0.05, iterations: int = 50,
            density: float = 0.1, bg: tuple = BLACK) -> None:
    """
    Random sparkles over a background color.

    `density` is the fraction of pixels lit per frame (0.0-1.0).
    """
    n = _n(pixels)
    c = normalize_color(color)
    bgc = normalize_color(bg)
    density = max(0.0, min(1.0, float(density)))
    count = max(1, int(round(n * density)))
    for _ in range(max(0, int(iterations))):
        pixels.fill(bgc)
        for idx in random.sample(range(n), min(count, n)):
            pixels[idx] = c
        _show(pixels)
        _sleep(wait)


def twinkle(pixels, colors=None, density: float = 0.05, decay: float = 0.92,
            iterations: int = 200, wait: float = 0.03, bg: tuple = BLACK) -> None:
    """
    Random pixels twinkle on to colors, then slowly fade out individually.

    Args:
        pixels: NeoPixel-compatible strip.
        colors: Optional palette. If None, fully random colors are used.
        density: Chance per pixel per frame to spawn a new twinkle (0.0-1.0).
        decay: Per-frame brightness multiplier for existing pixels (0.0-1.0).
        iterations: Number of frames.
        wait: Delay between frames in seconds.
        bg: Background color.
    """
    n = _n(pixels)
    if n <= 0:
        return

    bgc = normalize_color(bg)
    palette = [normalize_color(c) for c in colors] if colors is not None else None
    density = max(0.0, min(1.0, float(density)))
    decay = max(0.0, min(1.0, float(decay)))
    iterations = max(1, int(iterations))

    # current RGB state per pixel
    state = [list(bgc) for _ in range(n)]

    for _ in range(iterations):
        # randomly seed new twinkles
        for i in range(n):
            if random.random() < density:
                c = random.choice(palette) if palette is not None else random_color()
                state[i] = list(normalize_color(c))

        # render and decay
        for i in range(n):
            r, g, b = state[i]
            pixels[i] = (int(r), int(g), int(b))
            # decay toward background
            state[i] = [
                bgc[0] + (r - bgc[0]) * decay,
                bgc[1] + (g - bgc[1]) * decay,
                bgc[2] + (b - bgc[2]) * decay,
            ]
            # snap tiny values to background
            if abs(state[i][0] - bgc[0]) < 1 and abs(state[i][1] - bgc[1]) < 1 and abs(state[i][2] - bgc[2]) < 1:
                state[i] = list(bgc)

        _show(pixels)
        _sleep(max(0.0, float(wait)))


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

def alternating(pixels, colors, show: bool = True) -> None:
    """Fill the strip with repeating alternating colors."""
    n = _n(pixels)
    if not colors:
        return
    palette = [normalize_color(c) for c in colors]
    for i in range(n):
        pixels[i] = palette[i % len(palette)]
    if show:
        _show(pixels)


def gradient(pixels, start_color, end_color, show: bool = True) -> None:
    """Apply a linear gradient across the strip."""
    n = _n(pixels)
    if n <= 0:
        return
    sc = normalize_color(start_color)
    ec = normalize_color(end_color)
    denom = max(1, n - 1)
    for i in range(n):
        t = i / denom
        pixels[i] = blend(sc, ec, t)
    if show:
        _show(pixels)


def color_cycle(pixels, colors, wait: float = 0.5, iterations: int = 1) -> None:
    """Cycle the whole strip through a list of solid colors."""
    if not colors:
        return
    palette = [normalize_color(c) for c in colors]
    for _ in range(max(1, int(iterations))):
        for c in palette:
            pixels.fill(c)
            _show(pixels)
            _sleep(wait)


# ---------------------------------------------------------------------------
# Fades
# ---------------------------------------------------------------------------

def fade_in(pixels, color, steps: int = 50, wait: float = 0.02) -> None:
    """Fade all pixels from off to a color."""
    c = normalize_color(color)
    steps = max(1, int(steps))
    for s in range(steps + 1):
        pixels.fill(scale_color(c, s / steps))
        _show(pixels)
        _sleep(wait)


def fade_out(pixels, color=None, steps: int = 50, wait: float = 0.02) -> None:
    """Fade all pixels from their current color (or a specified color) to off."""
    n = _n(pixels)
    steps = max(1, int(steps))
    if color is None:
        start = [normalize_color(pixels[i]) for i in range(n)]
    else:
        c = normalize_color(color)
        start = [c] * n
    for s in range(steps, -1, -1):
        factor = s / steps
        for i in range(n):
            pixels[i] = scale_color(start[i], factor)
        _show(pixels)
        _sleep(wait)


def crossfade(pixels, from_color, to_color, steps: int = 50, wait: float = 0.02) -> None:
    """Fade the whole strip from one color to another."""
    a = normalize_color(from_color)
    b = normalize_color(to_color)
    steps = max(1, int(steps))
    for s in range(steps + 1):
        pixels.fill(blend(a, b, s / steps))
        _show(pixels)
        _sleep(wait)


def color_drops(pixels, duration: float = 2.0, steps: int = 60, color=None, index: int = None, width: int = 10) -> None:
    """
    Clear the strip, light a random block of pixels in a random color, then fade
    it from minimum brightness to maximum over `duration` seconds and clear again.

    Args:
        pixels: NeoPixel-compatible strip.
        duration: Total time for the fade-in (seconds). Defaults to 2.0.
        steps: Number of brightness steps for the fade.
        color: Optional fixed color. If None, a random color is chosen.
        index: Optional starting pixel index. If None, a random position is chosen.
        width: Number of pixels to light (default 3).
    """
    n = _n(pixels)
    if n <= 0:
        return

    width = max(1, int(width))

    # 1. Clear the strip
    clear(pixels)

    # 2. Pick a random starting pixel (ensure the block fits when possible)
    if index is None:
        max_start = max(0, n - width)
        chosen_index = random.randint(0, max_start)
    else:
        chosen_index = max(0, min(n - 1, int(index)))

    # 3. Pick a random color
    chosen_color = random_color() if color is None else normalize_color(color)

    # 4. Fade from minimum brightness to max over duration, then clear
    steps = max(1, int(steps))
    wait = max(0.0, float(duration)) / steps
    for s in range(steps + 1):
        factor = s / steps
        scaled = scale_color(chosen_color, factor)
        pixels.fill(BLACK)
        for j in range(width):
            idx = chosen_index + j
            if 0 <= idx < n:
                pixels[idx] = scaled
        _show(pixels)
        _sleep(wait)

    clear(pixels)


def color_drops_every_n(pixels, every_n: int = 23, duration: float = 2.0, steps: int = 60,
                        color=None, offset: int = 0, width: int = 10) -> None:
    """
    Clear the strip, pick every Nth pixel, pick a random color, then fade those
    pixels (and a block of `width` pixels at each position) from minimum
    brightness to maximum over `duration` seconds and clear again.

    Args:
        pixels: NeoPixel-compatible strip.
        every_n: Step between block starts (default 23 = 3 on, 20 off in between).
        duration: Total time for the fade-in (seconds). Defaults to 2.0.
        steps: Number of brightness steps for the fade.
        color: Optional fixed color. If None, a random color is chosen.
        offset: Starting index offset (default 0).
        width: Number of pixels to light at each selected position (default 3).
    """
    n = _n(pixels)
    if n <= 0:
        return

    every_n = int(every_n)
    if every_n <= 0:
        raise ValueError("every_n must be a positive integer")
    width = max(1, int(width))

    # 1. Clear the strip
    clear(pixels)

    # 2. Pick every Nth pixel
    start = max(0, int(offset))
    indices = list(range(start, n, every_n))
    if not indices:
        clear(pixels)
        return

    # 3. Pick a random color
    chosen_color = random_color() if color is None else normalize_color(color)

    # 4. Fade from minimum brightness to max over duration, then clear
    steps = max(1, int(steps))
    wait = max(0.0, float(duration)) / steps
    for s in range(steps + 1):
        factor = s / steps
        scaled = scale_color(chosen_color, factor)
        pixels.fill(BLACK)
        for idx in indices:
            for j in range(width):
                p = idx + j
                if 0 <= p < n:
                    pixels[p] = scaled
        _show(pixels)
        _sleep(wait)

    clear(pixels)


def firework(pixels, colors=None, color_steps: int = 40, color_wait: float = 0.02,
             flash_count: int = 3, flash_pixels: int = 2, flash_on: float = 0.03,
             flash_off: float = 0.05, repeats: int = 3) -> None:
    """
    Simulate a firework burst.

    Sequence:
      1. Smoothly rotate through a few colors across all pixels (e.g. purple -> red).
      2. Clear to black.
      3. Randomly pick a few pixels and quickly flash white pulses at max brightness.
      4. Repeat the white-pulse bursts `repeats` times (new random pixels each flash).

    Args:
        pixels: NeoPixel-compatible strip.
        colors: List of colors to rotate through. Defaults to a vivid random-ish palette.
        color_steps: Steps per color transition (smoothness).
        color_wait: Delay per transition step (seconds).
        flash_count: Number of white pulses per burst.
        flash_pixels: Number of random pixels to flash in each pulse.
        flash_on: Seconds white stays on per pulse.
        flash_off: Seconds black stays on between pulses.
        repeats: How many times to repeat the white-pulse burst (step 4).
    """
    n = _n(pixels)
    if n <= 0:
        return

    # 1. Smoothly rotate through a few colors on all pixels
    if colors is None:
        # Default: a purple -> red -> orange burst (firework-like), or theme colors
        palette = themed_palette([(128, 0, 128), (255, 0, 0), (255, 120, 0)])
    else:
        palette = [normalize_color(c) for c in colors]
        if len(palette) == 0:
            palette = [random_color()]

    # Ensure we have at least 2 points to crossfade through
    if len(palette) == 1:
        palette = [BLACK, palette[0]]

    for i in range(len(palette) - 1):
        crossfade(pixels, palette[i], palette[i + 1], steps=color_steps, wait=color_wait)

    # 2. Clear to black
    clear(pixels)

    # 3 & 4. Randomly pick a few pixels to quickly flash white pulses, repeat
    flash_pixels = max(1, int(flash_pixels))
    repeats = max(1, int(repeats))
    flash_count = max(1, int(flash_count))

    for _ in range(repeats):
        for _pulse in range(flash_count):
            chosen = random.sample(range(n), min(flash_pixels, n))
            pixels.fill(BLACK)
            for idx in chosen:
                pixels[idx] = active_neutral()
            _show(pixels)
            _sleep(flash_on)
            pixels.fill(BLACK)
            _show(pixels)
            _sleep(flash_off)


def surge(pixels, every_n: int = 1, duration: float = 2.0, steps: int = 60,
          color=None, offset: int = 0) -> None:
    """
    A slow brightness surge on all pixels or every Nth pixel.

    Sequence:
      1. Start black.
      2. Pick a random color (or use provided color).
      3. Slowly ramp brightness up.
      4. Ramp brightness down.
      5. Return to black.

    Args:
        pixels: NeoPixel-compatible strip.
        every_n: Apply to every Nth pixel (1 = all pixels).
        duration: Total time for the full up+down surge (seconds). Default 2.0.
        steps: Number of steps per ramp direction (up and down).
        color: Optional fixed color. If None, a random color is chosen.
        offset: Starting index offset when using every_n.
    """
    n = _n(pixels)
    if n <= 0:
        return

    every_n = int(every_n)
    if every_n <= 0:
        raise ValueError("every_n must be a positive integer")

    # 1. Start black
    clear(pixels)

    # 2. Pick a random color
    chosen_color = random_color() if color is None else normalize_color(color)

    start = max(0, int(offset))
    indices = list(range(start, n, every_n)) if every_n > 1 else list(range(n))
    if not indices:
        clear(pixels)
        return

    steps = max(1, int(steps))
    # Split total duration across ramp up + ramp down
    wait = max(0.0, float(duration)) / (steps * 2)

    def render(factor: float) -> None:
        scaled = scale_color(chosen_color, factor)
        pixels.fill(BLACK)
        for idx in indices:
            pixels[idx] = scaled
        _show(pixels)
        _sleep(wait)

    # 3. Ramp up
    for s in range(steps + 1):
        render(s / steps)

    # 4. Ramp down
    for s in range(steps - 1, -1, -1):
        render(s / steps)

    # 5. Black
    clear(pixels)


def flick(pixels, every_n: int = 1, duration_ms: int = 250, color=None, offset: int = 0) -> None:
    """
    A quick flick of color on all pixels or every Nth pixel.

    Sequence:
      1. Start black.
      2. Pick a random color (or use provided color).
      3. Show at max brightness for a short period.
      4. Return to black.

    Args:
        pixels: NeoPixel-compatible strip.
        every_n: Apply to every Nth pixel (1 = all pixels).
        duration_ms: How long to stay at max brightness, in milliseconds. Default 250.
        color: Optional fixed color. If None, a random color is chosen.
        offset: Starting index offset when using every_n.
    """
    n = _n(pixels)
    if n <= 0:
        return

    every_n = int(every_n)
    if every_n <= 0:
        raise ValueError("every_n must be a positive integer")

    # 1. Start black
    clear(pixels)

    # 2. Pick a random color
    chosen_color = random_color() if color is None else normalize_color(color)

    start = max(0, int(offset))
    indices = list(range(start, n, every_n)) if every_n > 1 else list(range(n))
    if not indices:
        clear(pixels)
        return

    # 3. Max brightness for configured duration
    pixels.fill(BLACK)
    for idx in indices:
        pixels[idx] = chosen_color
    _show(pixels)
    _sleep(max(0.0, float(duration_ms)) / 1000.0)

    # 4. Black
    clear(pixels)


def slow_color_change(pixels, start_color=(255, 0, 0), end_color=(0, 255, 0),
                      brightness: float = 1.0, duration_s: float = 60.0,
                      every_n: int = 1, offset: int = 0, steps: int = 240,
                      cycles: int = 1) -> None:
    """
    Slowly transition between two colors over time on all pixels or every Nth pixel.

    Rotates smoothly from start_color to end_color and back again (one cycle),
    repeated for `cycles`.

    Args:
        pixels: NeoPixel-compatible strip.
        start_color: Starting color (default red).
        end_color: Ending color (default green).
        brightness: Brightness scale (0.0 to 1.0).
        duration_s: Time in seconds for one full start->end->start cycle.
        every_n: Apply to every Nth pixel (1 = all pixels).
        offset: Starting index offset when using every_n.
        steps: Number of blend steps per half-cycle (smoothness).
        cycles: Number of full cycles to run.
    """
    n = _n(pixels)
    if n <= 0:
        return

    every_n = int(every_n)
    if every_n <= 0:
        raise ValueError("every_n must be a positive integer")

    start = max(0, int(offset))
    indices = list(range(start, n, every_n)) if every_n > 1 else list(range(n))
    if not indices:
        return

    sc = scale_color(normalize_color(start_color), brightness)
    ec = scale_color(normalize_color(end_color), brightness)
    steps = max(1, int(steps))
    cycles = max(1, int(cycles))

    # One full cycle = up (start->end) + down (end->start)
    total_steps = steps * 2
    step_delay = max(0.0, float(duration_s)) / total_steps

    for _ in range(cycles):
        # start -> end
        for s in range(steps + 1):
            t = s / steps
            c = blend(sc, ec, t)
            pixels.fill(BLACK)
            for idx in indices:
                pixels[idx] = c
            _show(pixels)
            _sleep(step_delay)
        # end -> start
        for s in range(steps - 1, -1, -1):
            t = s / steps
            c = blend(sc, ec, t)
            pixels.fill(BLACK)
            for idx in indices:
                pixels[idx] = c
            _show(pixels)
            _sleep(step_delay)


def halves(pixels, color_a=(255, 0, 0), color_b=(0, 255, 0), cycle_s: float = 30.0,
           steps: int = 120) -> None:
    """
    Fade in/out patterns that keep splitting in halves.

    Sequence:
      1. Whole strip fades in as color_a, then fades out.
      2. Strip splits into halves (color_a, color_b), fade in, fade out.
      3. Split into quarters; segments that were color_a become color_b and vice versa,
         fade in, fade out.
      4. Continue splitting until segments can no longer be split.

    Each fade-in + fade-out cycle takes `cycle_s` seconds by default.
    """
    n = _n(pixels)
    if n <= 0:
        return

    a = normalize_color(color_a)
    b = normalize_color(color_b)
    steps = max(1, int(steps))
    cycle_s = max(0.0, float(cycle_s))
    # split cycle into fade-in and fade-out
    step_delay = cycle_s / (steps * 2)

    segments = 1
    # Round 1 uses color_a for whole strip as specified
    # For subsequent rounds we alternate starting with a, b, a, b...
    round_num = 0
    while segments <= n:
        # build pattern for this round
        # round 0: all A
        # round 1: A, B
        # round 2: (flip previous segments) -> B, A, B, A
        # round 3: flip again etc.
        pattern = []
        if round_num == 0:
            pattern = [a]
        elif round_num == 1:
            pattern = [a, b]
        else:
            # alternate starting with b for round 2, then flip each round
            # round 2 => b,a,b,a ; round 3 => a,b,a,b,a,b,a,b etc.
            start_with_a = (round_num % 2 == 1)  # round 3 odd -> starts a
            for i in range(segments):
                use_a = (i % 2 == 0) if start_with_a else (i % 2 == 1)
                pattern.append(a if use_a else b)

        # render pattern into a full-strip color map
        strip_colors = [ (0,0,0) ] * n
        for i in range(n):
            # determine which segment this pixel belongs to
            seg_idx = min(segments - 1, (i * segments) // n)
            strip_colors[i] = pattern[seg_idx]

        # fade in
        for s in range(steps + 1):
            factor = s / steps
            for i in range(n):
                pixels[i] = scale_color(strip_colors[i], factor)
            _show(pixels)
            _sleep(step_delay)

        # fade out
        for s in range(steps - 1, -1, -1):
            factor = s / steps
            for i in range(n):
                pixels[i] = scale_color(strip_colors[i], factor)
            _show(pixels)
            _sleep(step_delay)

        # next split
        round_num += 1
        next_segments = segments * 2
        # stop if splitting produces same as before or exceeds pixel resolution meaningfully
        if next_segments > n:
            break
        segments = next_segments

    clear(pixels)


def bounce(pixels, colors=None, count: int = 2, size: int = 1, duration_ms: int = 2500,
           iterations: int = 3, tail: int = 6, bg: tuple = BLACK) -> None:
    """
    Bouncing colored dots that reflect off the ends and pass through each other.

    Args:
        pixels: NeoPixel-compatible strip.
        colors: List of dot colors. Defaults to a bright palette.
        count: Number of bouncing dots.
        size: Width of each dot in pixels.
        duration_ms: Time for one pass across the strip.
        iterations: Number of passes.
        tail: Optional fading tail length behind each dot.
        bg: Background color.
    """
    n = _n(pixels)
    if n <= 0:
        return

    if colors is None:
        palette = themed_palette([
            (255, 0, 0), (0, 180, 255), (255, 255, 0), (0, 255, 0), (255, 0, 255),
        ])
    else:
        palette = [normalize_color(c) for c in colors]
    if not palette:
        palette = [active_neutral()]

    count = max(1, int(count))
    size = max(1, int(size))
    tail = max(0, int(tail))
    iterations = max(1, int(iterations))
    bgc = normalize_color(bg)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)

    # Initialize dots spaced across strip with alternating directions
    dots = []
    for i in range(count):
        pos = int((i * n) / max(1, count)) % n
        direction = 1 if (i % 2 == 0) else -1
        color = palette[i % len(palette)]
        dots.append({"pos": pos, "dir": direction, "color": color})

    total_steps = max(1, n) * iterations
    for _ in range(total_steps):
        pixels.fill(bgc)
        # draw tails then heads
        for d in dots:
            c = d["color"]
            head = d["pos"]
            direction = d["dir"]
            for t in range(tail, -1, -1):
                idx = head - (t * direction)
                if 0 <= idx < n:
                    factor = 1.0 if t == 0 else max(0.0, 1.0 - (t / float(tail + 1)))
                    pix = blend(bgc, c, factor)
                    existing = pixels[idx]
                    if isinstance(existing, (tuple, list)):
                        pixels[idx] = tuple(max(int(existing[k]), int(pix[k])) for k in range(3))
                    else:
                        pixels[idx] = pix
            # draw size block around head
            for s in range(size):
                idx = head + (s if direction >= 0 else -s)
                if 0 <= idx < n:
                    existing = pixels[idx]
                    if isinstance(existing, (tuple, list)):
                        pixels[idx] = tuple(max(int(existing[k]), int(c[k])) for k in range(3))
                    else:
                        pixels[idx] = c
        _show(pixels)
        _sleep(step_delay)

        # move and bounce
        for d in dots:
            next_pos = d["pos"] + d["dir"]
            if next_pos >= n:
                d["dir"] = -1
                next_pos = n - 2 if n > 1 else 0
            elif next_pos < 0:
                d["dir"] = 1
                next_pos = 1 if n > 1 else 0
            d["pos"] = max(0, min(n - 1, next_pos))


def running_lights(pixels, color=(255, 0, 0), duration_ms: int = 1000,
                   iterations: int = 2, waves: int = 2) -> None:
    """
    Sine-wave moving brightness pattern in a chosen color.

    Args:
        pixels: NeoPixel-compatible strip.
        color: Base color.
        duration_ms: Time for one full movement pass across the strip.
        iterations: Number of passes.
        waves: Number of sine waves across the strip.
    """
    n = _n(pixels)
    if n <= 0:
        return

    c = normalize_color(color)
    iterations = max(1, int(iterations))
    waves = max(1, int(waves))
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)

    for _ in range(iterations):
        for step in range(n):
            phase = (2.0 * math.pi * step) / max(1, n)
            for i in range(n):
                level = (math.sin((2.0 * math.pi * waves * i / max(1, n)) + phase) + 1.0) / 2.0
                # keep a small floor so it's not fully dark
                level = 0.1 + 0.9 * level
                pixels[i] = scale_color(c, level)
            _show(pixels)
            _sleep(step_delay)


def ripple(pixels, color=None, duration_ms: int = 1000, waves: int = 5,
           fade: float = 0.85, center: int = None, max_radius: int = None) -> None:
    """
    A color pulse originates at a point and ripples outward, fading as it expands.

    Args:
        pixels: NeoPixel-compatible strip.
        color: Ripple color. If None, a random color is chosen per wave.
        duration_ms: Time for one ripple to expand across the strip.
        waves: Number of ripple waves.
        fade: How much brightness remains at the outer edge (0.0-1.0).
        center: Starting index. If None, random per wave.
        max_radius: Max ripple radius in pixels. Defaults to full strip span.
    """
    n = _n(pixels)
    if n <= 0:
        return

    waves = max(1, int(waves))
    fade = max(0.0, min(1.0, float(fade)))

    for _ in range(waves):
        c = random_color() if color is None else normalize_color(color)
        ctr = random.randrange(n) if center is None else max(0, min(n - 1, int(center)))
        radius_limit = max(1, int(max_radius)) if max_radius is not None else max(ctr, n - 1 - ctr)
        radius_limit = max(1, radius_limit)
        step_delay = max(0.0, float(duration_ms) / 1000.0) / radius_limit

        for r in range(radius_limit + 1):
            pixels.fill(BLACK)
            # draw ripple ring with a small thickness and fading tail behind it
            for rr in range(r + 1):
                dist = r - rr
                if dist > 3:
                    continue
                strength = 1.0 - (r / float(radius_limit))
                strength *= (1.0 - (dist / 4.0))
                strength = max(0.0, min(1.0, strength))
                # blend fade so outer ripples are dimmer
                strength *= (fade + (1.0 - fade) * (1.0 - r / float(radius_limit)))
                pix = scale_color(c, strength)
                left = ctr - rr
                right = ctr + rr
                if 0 <= left < n:
                    pixels[left] = pix
                if 0 <= right < n and right != left:
                    pixels[right] = pix
            _show(pixels)
            _sleep(step_delay)

        clear(pixels)


def cylon_multi(pixels, colors=None, duration_ms: int = 2500, iterations: int = 2,
                tail: int = 8, bg: tuple = BLACK) -> None:
    """
    Multiple Larson/Cylon scanners in different colors crossing the strip.

    Args:
        pixels: NeoPixel-compatible strip.
        colors: List of scanner colors. Defaults to a bright palette.
        duration_ms: Time for one pass across the strip.
        iterations: Number of back-and-forth cycles.
        tail: Tail length for each scanner.
        bg: Background color.
    """
    n = _n(pixels)
    if n <= 0:
        return
    if n == 1:
        c = normalize_color(colors[0]) if colors else themed_palette([(255, 0, 0)])[0]
        fill(pixels, c)
        _sleep(max(0.0, float(duration_ms) / 1000.0))
        return

    if colors is None:
        palette = themed_palette([(255, 0, 0), (0, 180, 255), (0, 255, 0), (255, 255, 0)])
    else:
        palette = [normalize_color(c) for c in colors]
    if not palette:
        palette = themed_palette([(255, 0, 0)])

    tail = max(1, int(tail))
    iterations = max(1, int(iterations))
    bgc = normalize_color(bg)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, n)

    # build a full back-and-forth path (positions, direction)
    path = [(i, 1) for i in range(n)] + [(i, -1) for i in range(n - 2, 0, -1)]
    if not path:
        path = [(0, 1)]
    path_len = len(path)

    scanners = []
    for i, c in enumerate(palette):
        offset = int((i * path_len) / max(1, len(palette)))
        scanners.append({"color": c, "offset": offset})

    for cycle in range(iterations):
        for step in range(path_len):
            pixels.fill(bgc)
            for sc in scanners:
                pidx = (step + sc["offset"]) % path_len
                head, direction = path[pidx]
                c = sc["color"]
                for t in range(tail + 1):
                    idx = head - (t * direction)
                    if 0 <= idx < n:
                        factor = 1.0 - (t / float(tail + 1))
                        pix = blend(bgc, c, factor)
                        existing = pixels[idx]
                        if isinstance(existing, (tuple, list)):
                            pixels[idx] = tuple(min(255, int(existing[k]) + int(pix[k])) for k in range(3))
                        else:
                            pixels[idx] = pix
            _show(pixels)
            _sleep(step_delay)


def breathing_rainbow(pixels, duration_s: float = 6.0, steps: int = 240, cycles: int = 1) -> None:
    """
    Whole strip breathes brightness while cycling through rainbow hues.

    Args:
        pixels: NeoPixel-compatible strip.
        duration_s: Time for one full breath+color cycle.
        steps: Number of frames per cycle.
        cycles: Number of cycles to run.
    """
    n = _n(pixels)
    if n <= 0:
        return

    steps = max(1, int(steps))
    cycles = max(1, int(cycles))
    step_delay = max(0.0, float(duration_s)) / steps

    for c in range(cycles):
        for s in range(steps):
            t = s / float(steps)
            hue_pos = int((t * 256)) & 255
            base = wheel(hue_pos)
            # breathing brightness: 0 -> 1 -> 0
            breath = 0.5 - 0.5 * math.cos(2.0 * math.pi * t)
            # keep a tiny floor
            breath = 0.05 + 0.95 * breath
            color = scale_color(base, breath)
            pixels.fill(color)
            _show(pixels)
            _sleep(step_delay)

    clear(pixels)


def _sample_palette(stops, t: float):
    """Sample a color from a list of gradient stops at position t in [0,1]."""
    if not stops:
        return (0, 0, 0)
    stops = [normalize_color(c) for c in stops]
    if len(stops) == 1:
        return stops[0]
    t = max(0.0, min(1.0, float(t)))
    # map t to segment
    pos = t * (len(stops) - 1)
    idx = int(math.floor(pos))
    if idx >= len(stops) - 1:
        return stops[-1]
    local = pos - idx
    return blend(stops[idx], stops[idx + 1], local)


def _render_palette(stops, n: int):
    """Render n pixels for a gradient palette (list of color stops)."""
    if n <= 0:
        return []
    if not stops:
        return [(0, 0, 0)] * n
    if n == 1:
        return [_sample_palette(stops, 0.0)]
    return [_sample_palette(stops, i / float(n - 1)) for i in range(n)]


def color_morph(pixels, palettes=None, duration_s: float = 10.0, steps: int = 200,
                cycles: int = 1) -> None:
    """
    Morph smoothly between multi-stop gradient palettes across the strip.

    Args:
        pixels: NeoPixel-compatible strip.
        palettes: List of palettes, where each palette is a list of color stops
                  spread across the strip. If None, a colorful default is used.
        duration_s: Time to transition from one palette to the next.
        steps: Frames per transition.
        cycles: Number of times to cycle through all palettes.
    """
    n = _n(pixels)
    if n <= 0:
        return

    active = active_palette()
    if palettes is None:
        if active:
            # Build dim-to-bright themed gradients, rotating through the palette
            # so consecutive morphs stay within the active theme.
            palettes = [
                [scale_color(active[(k + j) % len(active)],
                             0.25 + 0.75 * (j / max(1, len(active) - 1)))
                 for j in range(len(active))]
                for k in range(4)
            ]
        else:
            palettes = [
                [(0, 0, 40), (0, 40, 255), (0, 200, 255), (255, 255, 255)],
                [(20, 0, 0), (180, 0, 0), (255, 120, 0), (255, 220, 80)],
                [(0, 20, 0), (0, 120, 40), (120, 255, 80), (255, 255, 180)],
                [(30, 0, 40), (120, 0, 180), (255, 60, 160), (255, 180, 220)],
            ]
    palettes = [list(p) for p in palettes if p]
    if not palettes:
        palettes = [[BLACK, active_neutral()]]
    if len(palettes) == 1:
        palettes = palettes + palettes

    steps = max(1, int(steps))
    cycles = max(1, int(cycles))
    step_delay = max(0.0, float(duration_s)) / steps

    for _ in range(cycles):
        for pidx in range(len(palettes)):
            a = palettes[pidx]
            b = palettes[(pidx + 1) % len(palettes)]
            start = _render_palette(a, n)
            end = _render_palette(b, n)
            for s in range(steps):
                t = s / float(steps)
                for i in range(n):
                    pixels[i] = blend(start[i], end[i], t)
                _show(pixels)
                _sleep(step_delay)

    # leave on final palette
    final = _render_palette(palettes[0], n)
    for i in range(n):
        pixels[i] = final[i]
    _show(pixels)


def sunset(pixels, palettes=None, duration_s: float = 20.0, steps: int = 300,
           cycles: int = 1) -> None:
    """
    Slow transition through sunset-like gradient palettes across the strip.

    Args:
        pixels: NeoPixel-compatible strip.
        palettes: List of gradient palettes (each a list of color stops). If None,
                  a default sunset progression is used.
        duration_s: Time to transition from one palette to the next.
        steps: Frames per transition.
        cycles: Number of times to cycle through the sunset progression.
    """
    # With an active theme, let color_morph generate themed palettes instead.
    if palettes is None and active_palette() is None:
        palettes = [
            [(10, 10, 60), (40, 40, 140), (120, 80, 160), (255, 160, 120)],   # dusk
            [(20, 0, 60), (120, 20, 120), (255, 80, 40), (255, 180, 60)],    # sunset
            [(40, 0, 20), (120, 10, 10), (200, 40, 0), (120, 20, 0)],        # afterglow
            [(0, 0, 10), (10, 0, 30), (30, 10, 40), (10, 5, 20)],            # night
            [(0, 0, 20), (10, 20, 60), (40, 60, 120), (80, 100, 160)],       # pre-dawn
        ]
    color_morph(pixels, palettes=palettes, duration_s=duration_s, steps=steps, cycles=cycles)


def lava_lamp(pixels, colors=None, blobs: int = 4, duration_s: float = 20.0,
              steps: int = 300, background=(10, 0, 0)) -> None:
    """
    Slow-moving blurred/gradient blobs that merge and separate (lava-lamp feel).

    Args:
        pixels: NeoPixel-compatible strip.
        colors: Blob colors. Defaults to warm lava colors.
        blobs: Number of moving blobs.
        duration_s: Total animation time.
        steps: Number of frames.
        background: Base background color.
    """
    n = _n(pixels)
    if n <= 0:
        return

    if colors is None:
        palette = themed_palette([(255, 40, 0), (255, 120, 0), (255, 0, 60), (255, 200, 40)])
    else:
        palette = [normalize_color(c) for c in colors]
    if not palette:
        palette = [active_neutral()]

    blobs = max(1, int(blobs))
    steps = max(1, int(steps))
    step_delay = max(0.0, float(duration_s)) / steps
    bg = normalize_color(background)
    active = active_palette()
    if active and max(bg[:3]) <= 15:
        # Tint near-black backgrounds with the active theme instead of default red.
        bg = scale_color(active[0], 0.05)

    # precompute blob parameters (position phase, speed, width, color)
    blob_params = []
    for i in range(blobs):
        blob_params.append({
            "phase": random.random() * math.pi * 2.0,
            "speed": 0.5 + random.random() * 1.5,  # cycles over full animation
            "width": max(2.0, n * (0.08 + random.random() * 0.18)),
            "color": palette[i % len(palette)],
            "drift": random.random() * math.pi * 2.0,
        })

    for s in range(steps):
        t = s / float(steps)
        # start from background
        frame = [list(bg) for _ in range(n)]
        for b in blob_params:
            # position moves smoothly using sine
            center = (0.5 + 0.5 * math.sin((t * math.pi * 2.0 * b["speed"]) + b["phase"])) * (n - 1)
            width = b["width"] * (0.75 + 0.25 * math.sin((t * math.pi * 2.0 * 0.7) + b["drift"]))
            c = b["color"]
            # draw blob influence
            lo = max(0, int(center - width * 2.5))
            hi = min(n - 1, int(center + width * 2.5))
            for i in range(lo, hi + 1):
                dist = abs(i - center) / max(0.001, width)
                influence = math.exp(-(dist * dist) * 1.5)
                if influence < 0.01:
                    continue
                frame[i][0] = frame[i][0] + (c[0] - frame[i][0]) * influence
                frame[i][1] = frame[i][1] + (c[1] - frame[i][1]) * influence
                frame[i][2] = frame[i][2] + (c[2] - frame[i][2]) * influence

        for i in range(n):
            pixels[i] = (max(0, min(255, int(frame[i][0]))),
                         max(0, min(255, int(frame[i][1]))),
                         max(0, min(255, int(frame[i][2]))))
        _show(pixels)
        _sleep(step_delay)


def dual_gradient_sweep(pixels, left_colors=None, right_colors=None,
                        duration_ms: int = 2000, iterations: int = 1,
                        meet_in_middle: bool = True, hold_ms: int = 300,
                        clear_after: bool = True) -> None:
    """
    Two gradients sweep from opposite ends and meet/mix in the middle.

    Args:
        pixels: NeoPixel-compatible strip.
        left_colors: Gradient stops for the left side (sweeps from left end).
                     Defaults to blue/cyan/white.
        right_colors: Gradient stops for the right side (sweeps from right end).
                      Defaults to red/orange/yellow.
        duration_ms: Time for the sweep-in phase.
        iterations: Number of sweep cycles.
        meet_in_middle: If True, both sides sweep in to meet. If False, they sweep
                        across and pass each other.
        hold_ms: Time to hold when fully met.
        clear_after: Clear strip at end.
    """
    n = _n(pixels)
    if n <= 0:
        return

    active = active_palette()
    if left_colors is None:
        left_colors = ([BLACK, active[0], active[min(1, len(active) - 1)]] if active
                       else [(0, 0, 0), (0, 40, 180), (0, 200, 255)])
    if right_colors is None:
        right_colors = ([BLACK, active[-1], active[max(0, len(active) - 2)]] if active
                        else [(0, 0, 0), (180, 30, 0), (255, 200, 0)])

    left = [normalize_color(c) for c in left_colors]
    right = [normalize_color(c) for c in right_colors]
    iterations = max(1, int(iterations))

    # steps = how many positions to sweep
    max_steps = max(1, n // 2) if meet_in_middle else max(1, n)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max_steps

    for _ in range(iterations):
        # sweep in
        for step in range(max_steps + 1):
            pixels.fill(BLACK)
            # left side fills from 0 upward
            left_len = max(1, step)
            if meet_in_middle:
                left_len = min(step, (n + 1) // 2)
                right_len = min(step, (n + 1) // 2)
            else:
                left_len = min(step, n)
                right_len = min(step, n)

            # render left gradient over its region (full gradient scaled to revealed length)
            for i in range(left_len):
                gt = 0.0 if left_len == 1 else i / float(left_len - 1)
                pixels[i] = _sample_palette(left, gt)

            # render right gradient over its region (from right end inward)
            for j in range(right_len):
                idx = n - 1 - j
                if idx < 0:
                    break
                gt = 0.0 if right_len == 1 else j / float(right_len - 1)
                pix = _sample_palette(right, gt)
                existing = pixels[idx]
                if isinstance(existing, (tuple, list)) and any(int(v) > 0 for v in existing):
                    pixels[idx] = blend(existing, pix, 0.5)
                else:
                    pixels[idx] = pix

            _show(pixels)
            _sleep(step_delay)

        if hold_ms and hold_ms > 0:
            _sleep(float(hold_ms) / 1000.0)

        # sweep out (reverse)
        for step in range(max_steps, -1, -1):
            pixels.fill(BLACK)
            if meet_in_middle:
                left_len = min(step, (n + 1) // 2)
                right_len = min(step, (n + 1) // 2)
            else:
                left_len = min(step, n)
                right_len = min(step, n)

            for i in range(left_len):
                gt = 0.0 if left_len == 1 else i / float(left_len - 1)
                pixels[i] = _sample_palette(left, gt)

            for j in range(right_len):
                idx = n - 1 - j
                if idx < 0:
                    break
                gt = 0.0 if right_len == 1 else j / float(right_len - 1)
                pix = _sample_palette(right, gt)
                existing = pixels[idx]
                if isinstance(existing, (tuple, list)) and any(int(v) > 0 for v in existing):
                    pixels[idx] = blend(existing, pix, 0.5)
                else:
                    pixels[idx] = pix

            _show(pixels)
            _sleep(step_delay)

    if clear_after:
        clear(pixels)


def split_sweep(pixels, parts: int = 2, color=None, direction: str = "right",
                duration_ms: int = 1000, brightness: float = 1.0, clear_first: bool = True) -> None:
    """
    Divide the strip into N parts and fill them with a color one pixel at a time.

    Each part is swept simultaneously in the chosen direction.

    Args:
        pixels: NeoPixel-compatible strip.
        parts: Number of parts to divide the strip into.
        color: Fill color. If None, a random color is chosen.
        direction: "right" (left-to-right) or "left" (right-to-left).
        duration_ms: Total time for the sweep across one part.
        brightness: Brightness scale (0.0 to 1.0).
        clear_first: Whether to clear the strip before starting.
    """
    n = _n(pixels)
    if n <= 0:
        return

    parts = max(1, int(parts))
    direction = str(direction).lower().strip()
    if direction not in ("right", "left", "ltr", "rtl", "out", "in"):
        raise ValueError("direction must be 'right'/'left' (or 'out'/'in')")

    # Normalize direction names
    if direction in ("out", "ltr"):
        direction = "right"
    if direction in ("in", "rtl"):
        direction = "left"

    chosen = scale_color(normalize_color(random_color() if color is None else color), brightness)

    if clear_first:
        pixels.fill(BLACK)
        _show(pixels)

    # Build segments (contiguous ranges)
    base = n // parts
    remainder = n % parts
    segments = []
    start = 0
    for p in range(parts):
        size = base + (1 if p < remainder else 0)
        if size > 0:
            segments.append(list(range(start, start + size)))
        start += size

    if not segments:
        return

    max_len = max(len(seg) for seg in segments)
    step_delay = max(0.0, float(duration_ms) / 1000.0) / max(1, max_len)

    # Sweep one pixel at a time across all segments simultaneously
    for i in range(max_len):
        for seg in segments:
            if i >= len(seg):
                continue
            idx = seg[i] if direction == "right" else seg[-(i + 1)]
            pixels[idx] = chosen
        _show(pixels)
        _sleep(step_delay)


def slinky(pixels, colors=None, coils: int = 9, stretch: float = 0.55,
           steps: int = 360, wait: float = 0.03, cycles: int = 3,
           direction: str = "right", bg: tuple = BLACK) -> None:
    """A coiling Slinky spring that stretches, bunches, and walks back and forth.

    The spring is drawn as bright metallic coil bands separated by dark gaps.
    A compression wave runs along the coils so they alternately bunch up and
    spread apart, while the whole spring inches toward one end of the strip and
    then walks back, like the toy stepping down stairs. Coil colors cycle
    through the active theme palette (or `colors` if supplied), with a neutral
    specular highlight along each coil.

    Args:
        pixels: NeoPixel-compatible strip.
        colors: Optional list of coil colors. Defaults to the active theme palette.
        coils: Number of coils in the spring.
        stretch: Amplitude of the compression/stretch wave (0.0 - 1.0).
        steps: Number of animation frames.
        wait: Delay between frames in seconds.
        cycles: Number of full out-and-back compression cycles.
        direction: Initial walking direction, "right" or "left".
        bg: Background color.
    """
    n = _n(pixels)
    if n <= 0:
        return

    if colors is None:
        palette = themed_palette([
            (255, 0, 0), (255, 165, 0), (255, 255, 0), (0, 255, 0),
            (0, 255, 255), (0, 0, 255), (148, 0, 211),
        ])
    else:
        palette = [normalize_color(c)[:3] for c in colors]
    if not palette:
        palette = [active_neutral()]

    coil_count = max(2, min(int(coils), max(2, n // 2)))
    stretch = max(0.0, min(1.0, float(stretch)))
    steps = max(1, int(steps))
    cycles = max(1, int(cycles))
    bgc = normalize_color(bg)[:3]
    neutral = active_neutral()
    sign = -1.0 if str(direction).lower().strip().startswith("l") else 1.0

    # Leave room at both ends for the spring to step without running off-strip.
    span = (n - 1) * 0.62
    start = ((n - 1) - span) / 2.0
    spacing = span / (coil_count - 1)
    wave = 2.0 * math.pi / max(3, coil_count)
    # Bound the wave so neighboring coils never cross even on short strips.
    amp = min(spacing * stretch, spacing * 0.7 / wave)
    travel = max(0.0, start - amp)

    for s in range(steps):
        phase = sign * (4.0 * math.pi * cycles * s / float(steps))  # out-and-back cycles
        # The whole spring walks right then left; the traveling compression
        # wave makes the leading end reach out while the tail catches up.
        center_shift = travel * math.sin(phase / 2.0)
        pulse = 0.8 + 0.2 * math.cos(phase)

        frame = [list(bgc) for _ in range(n)]
        for k in range(coil_count):
            local = phase - sign * k * wave
            x = start + center_shift + k * spacing + amp * pulse * math.sin(local)
            ds = spacing - amp * pulse * wave * math.cos(local)
            half = max(0.45, ds * 0.28)
            c = palette[k % len(palette)]
            compression = min(1.4, max(0.6, spacing / max(0.001, ds)))
            lo = max(0, int(math.floor(x - half)))
            hi = min(n - 1, int(math.ceil(x + half)))
            for i in range(lo, hi + 1):
                u = (i - x) / half
                if abs(u) > 1.0:
                    continue
                body = (0.45 + 0.55 * math.cos(u * math.pi / 2.0) ** 2) * compression
                sheen = max(0.0, 1.0 - abs(u + 0.35) * 3.0)
                pix = scale_color(c, min(1.0, body))
                if sheen > 0:
                    pix = blend(pix, neutral, 0.45 * sheen)
                frame[i] = [max(a, b) for a, b in zip(frame[i], pix)]

        for i in range(n):
            pixels[i] = tuple(frame[i])
        _show(pixels)
        _sleep(wait)
