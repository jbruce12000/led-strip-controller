"""Virtual strip, effect execution, and interruptible sleep dispatch."""

from __future__ import annotations

import inspect
import threading
import time
from contextlib import contextmanager

from pixelfx import colors, effects
from pixelfx.utils import MockStrip

from . import themes

class StopEffect(Exception):
    """Raised to interrupt a running effect."""
# Each effect worker installs its own interruptible sleep in thread-local state.
# Patching effects._sleep globally let overlapping/interrupted workers restore a
# stale sleep bound to an already-set stop_event, which silently killed every
# later effect before it could publish a frame.
_ORIGINAL_EFFECT_SLEEP = effects._sleep
if not getattr(_ORIGINAL_EFFECT_SLEEP, "_pixelfx_sleep_dispatcher", False):
    _SLEEP_STATE = threading.local()
    _original_sleep = _ORIGINAL_EFFECT_SLEEP

    def _dispatch_effect_sleep(seconds, _original=_original_sleep, _state=_SLEEP_STATE):
        fn = getattr(_state, "sleep", None)
        return _original(seconds) if fn is None else fn(seconds)

    _dispatch_effect_sleep._pixelfx_sleep_dispatcher = True
    _dispatch_effect_sleep._state = _SLEEP_STATE
    effects._sleep = _dispatch_effect_sleep
else:
    _SLEEP_STATE = _ORIGINAL_EFFECT_SLEEP._state
    _dispatch_effect_sleep = _ORIGINAL_EFFECT_SLEEP


@contextmanager
def _interruptible_sleep(stop_event: threading.Event):
    """Make pixelfx effect sleeps abort promptly for this worker thread only."""

    def sleep(seconds):
        if not seconds or seconds <= 0:
            return
        deadline = time.monotonic() + max(0.0, float(seconds))
        while True:
            if stop_event.is_set():
                raise StopEffect()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.02, remaining))

    previous = getattr(_SLEEP_STATE, "sleep", None)
    _SLEEP_STATE.sleep = sleep
    try:
        yield
    finally:
        _SLEEP_STATE.sleep = previous



class WebStrip(MockStrip):
    """Mock strip that publishes frames to subscribers on show()."""

    def __init__(self, n: int, publish, should_stop=None):
        super().__init__(n, auto_write=False)
        self._publish = publish
        self._should_stop = should_stop or (lambda: False)

    def show(self):
        if self._should_stop():
            raise StopEffect()
        super().show()
        # Push a snapshot of current pixels
        self._publish(self.as_list())

_ROTATION_LOCK = threading.Lock()
_EFFECT_RUNS: dict[tuple[str, str], int] = {}

# Demos that default to the theme's fixed neutral (or to None) would otherwise
# look identical on every run. Give them a rotating palette color by default.
_ROTATING_COLOR_DEFAULTS = {"fade_in", "fade_out", "sparkle", "strobe", "theater_chase"}


def _named_color_cycle(theme: dict) -> list:
    """Return the theme's distinct named colors, in stable order."""
    cycle = []
    for key in ("primary", "secondary", "tertiary", "accent"):
        color = tuple(theme[key][:3])
        if color not in cycle:
            cycle.append(color)
    return cycle or [theme["neutral"]]


def _rotated_theme(theme: dict, step: int) -> dict:
    """Return a view of `theme` with its colors rotated by `step`.

    Named color roles advance along the theme's own distinct named colors and
    the curated palettes rotate by one position. Gradients are derived from the
    rotated palette, so every run picks fresh on-theme colors while `neutral`
    stays fixed.
    """
    named = _named_color_cycle(theme)
    size = len(named)
    pick = lambda offset: named[(step + offset) % size]
    out = dict(theme)
    for offset, key in enumerate(("primary", "secondary", "tertiary", "accent")):
        out[key] = pick(offset)
    for key in ("palette", "palette_alt"):
        values = theme.get(key)
        if values and len(values) > 1:
            k = step % len(values)
            out[key] = list(values[k:]) + list(values[:k])
    gradients = themes.derive_gradients(out["palette"])
    out[themes.THEME_GRADIENTS_KEY] = gradients
    out["gradient"], out["gradient2"] = gradients[0], gradients[1]
    return out


def _next_theme_view(theme_name: str, effect_name: str, theme: dict) -> tuple[int, dict]:
    """Advance the per-effect rotation counter and return (step, rotated theme)."""
    key = (theme_name, effect_name)
    with _ROTATION_LOCK:
        step = _EFFECT_RUNS.get(key, 0) + 1
        _EFFECT_RUNS[key] = step
    return step, _rotated_theme(theme, step)


def run_effect(strip: WebStrip, name: str, theme_name: str = themes.DEFAULT_THEME, params: dict | None = None) -> None:
    """Run a named demo effect on the strip, with optional user parameter overrides.

    Repeated runs of the same effect with the same theme rotate through the
    theme's colors. Explicit color overrides in `params` are left untouched.
    """
    n = len(strip)
    theme = themes.THEMES.get(theme_name, themes.THEMES[themes.DEFAULT_THEME])
    overrides = themes.coerce_effect_params(name, params or {}, theme_name)

    def strip_positional_args(fn, args, effective_overrides):
        """Remove positional args that were overridden by keyword params."""
        if not effective_overrides:
            return args
        try:
            names = [p.name for p in list(inspect.signature(fn).parameters.values())[1:]]
        except (TypeError, ValueError):
            return args
        return [value for i, value in enumerate(args) if i >= len(names) or names[i] not in effective_overrides]

    # Handle a couple of convenience aliases
    if name == "clear":
        effects.clear(strip)
        return

    if name in themes.EXTRA_DEMOS:
        fn = getattr(effects, themes.EXTRA_DEMOS[name]["func"], None)
    else:
        fn = getattr(effects, name, None)
    if not callable(fn):
        effects.clear(strip)
        return

    step, view = _next_theme_view(theme_name, name, theme)
    effective_overrides = dict(overrides)
    if name in _ROTATING_COLOR_DEFAULTS and "color" not in effective_overrides:
        effective_overrides["color"] = view["primary"]

    # Extras
    if name in themes.EXTRA_DEMOS:
        spec = themes.EXTRA_DEMOS[name]
        spec = themes.apply_theme_to_spec(spec, theme_name, fn, theme=view)
        args = strip_positional_args(fn, list(spec.get("args", [])), effective_overrides)
        kwargs = dict(spec.get("kwargs", {}))
        kwargs.update(effective_overrides)
        with colors.use_theme(view.get("palette_alt") or view["palette"], neutral=theme["neutral"]):
            fn(strip, *args, **kwargs)
        return

    base_spec = themes.DEMO_OVERRIDES.get(name, {})
    spec = themes.apply_theme_to_spec(base_spec, theme_name, fn, theme=view)
    args = strip_positional_args(fn, list(spec.get("args", [])), effective_overrides)
    kwargs = dict(spec.get("kwargs", {}))
    kwargs.update(effective_overrides)

    # Fill in some common required args if not provided
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        sig = None

    if sig is not None:
        params = list(sig.parameters.values())
        # skip first param (pixels)
        params = params[1:]
        for i, p in enumerate(params):
            if p.name in kwargs:
                continue
            if p.default is not inspect._empty:
                continue
            # if already provided positionally
            if i < len(args):
                continue
            # required param without override
            if p.name == "color":
                kwargs["color"] = view["primary"]
            elif p.name == "colors":
                kwargs["colors"] = list(view["palette"])
            elif p.name == "start_color":
                kwargs["start_color"] = view["gradient"][0]
            elif p.name == "end_color":
                kwargs["end_color"] = view["gradient"][1]
            elif p.name == "from_color":
                kwargs["from_color"] = view["gradient"][0]
            elif p.name == "to_color":
                kwargs["to_color"] = view["gradient"][1]
            elif p.name == "color_a":
                kwargs["color_a"] = view["gradient2"][0]
            elif p.name == "color_b":
                kwargs["color_b"] = view["gradient2"][1]
            elif p.name == "every_n":
                kwargs["every_n"] = 2
            elif p.name in ("duration_ms",):
                kwargs["duration_ms"] = 1000
            elif p.name in ("duration", "duration_s"):
                kwargs["duration_s"] = 2.0

    # Small special-case: comet/scanner look better with tail sized to strip
    if name == "comet" and "tail" not in kwargs:
        kwargs["tail"] = max(3, n // 4)
    if name == "scanner" and "tail" not in kwargs:
        kwargs["tail"] = max(2, n // 6)

    with colors.use_theme(view.get("palette_alt") or view["palette"], neutral=theme["neutral"]):
        fn(strip, *args, **kwargs)

    # Leave some effects visible briefly / clear some that end messy
    if name in {"sparkle", "twinkle", "chase_range", "theater_chase", "theater_chase_rainbow"}:
        if name not in {"sparkle", "twinkle"}:
            effects._sleep(0.2)
        effects.clear(strip)



class MirroredStrip(WebStrip):
    """WebStrip that also writes every frame to a HardwareOutput."""

    def __init__(self, n: int, publish, should_stop, hardware: HardwareOutput):
        super().__init__(n, publish=publish, should_stop=should_stop)
        self.hardware = hardware

    def __setitem__(self, index, value):
        super().__setitem__(index, value)
        if 0 <= index < len(self.hardware):
            self.hardware[index] = value

    def fill(self, color):
        super().fill(color)
        self.hardware.fill(color)

    def show(self):
        super().show()
        self.hardware.show()

    def close_hardware(self):
        self.hardware.close()


class MultiMirroredStrip(WebStrip):
    """WebStrip that mirrors frames to multiple physical outputs for synchronized playback."""

    def __init__(self, n: int, publish, should_stop, hardwares: list[HardwareOutput]):
        super().__init__(n, publish=publish, should_stop=should_stop)
        self.hardwares = hardwares

    def __setitem__(self, index, value):
        super().__setitem__(index, value)
        for hw in self.hardwares:
            if 0 <= index < len(hw):
                hw[index] = value

    def fill(self, color):
        super().fill(color)
        for hw in self.hardwares:
            hw.fill(color)

    def show(self):
        super().show()
        for hw in self.hardwares:
            hw.show()

    def close_hardware(self):
        for hw in self.hardwares:
            try:
                hw.close()
            except Exception:
                pass


