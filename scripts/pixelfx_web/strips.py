"""Virtual strip, effect execution, and interruptible sleep dispatch."""

from __future__ import annotations

import inspect
import threading
import time
from contextlib import contextmanager

from pixelfx import effects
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

def run_effect(strip: WebStrip, name: str, theme_name: str = themes.DEFAULT_THEME, params: dict | None = None) -> None:
    """Run a named demo effect on the strip, with optional user parameter overrides."""
    n = len(strip)
    theme = themes.THEMES.get(theme_name, themes.THEMES[themes.DEFAULT_THEME])
    overrides = themes.coerce_effect_params(name, params or {}, theme_name)

    def strip_positional_args(fn, args):
        """Remove positional args that were overridden by keyword params."""
        if not overrides:
            return args
        try:
            names = [p.name for p in list(inspect.signature(fn).parameters.values())[1:]]
        except (TypeError, ValueError):
            return args
        return [value for i, value in enumerate(args) if i >= len(names) or names[i] not in overrides]

    # Handle a couple of convenience aliases
    if name == "clear":
        effects.clear(strip)
        return

    # Extras
    if name in themes.EXTRA_DEMOS:
        spec = themes.EXTRA_DEMOS[name]
        fn = getattr(effects, spec["func"])
        spec = themes.apply_theme_to_spec(spec, theme_name, fn)
        args = strip_positional_args(fn, list(spec.get("args", [])))
        kwargs = dict(spec.get("kwargs", {}))
        kwargs.update(overrides)
        fn(strip, *args, **kwargs)
        return

    fn = getattr(effects, name, None)
    if not callable(fn):
        effects.clear(strip)
        return

    base_spec = themes.DEMO_OVERRIDES.get(name, {})
    spec = themes.apply_theme_to_spec(base_spec, theme_name, fn)
    args = strip_positional_args(fn, list(spec.get("args", [])))
    kwargs = dict(spec.get("kwargs", {}))
    kwargs.update(overrides)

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
                kwargs["color"] = theme["primary"]
            elif p.name == "colors":
                kwargs["colors"] = list(theme["palette"])
            elif p.name == "start_color":
                kwargs["start_color"] = theme["gradient"][0]
            elif p.name == "end_color":
                kwargs["end_color"] = theme["gradient"][1]
            elif p.name == "from_color":
                kwargs["from_color"] = theme["gradient"][0]
            elif p.name == "to_color":
                kwargs["to_color"] = theme["gradient"][1]
            elif p.name == "color_a":
                kwargs["color_a"] = theme["gradient2"][0]
            elif p.name == "color_b":
                kwargs["color_b"] = theme["gradient2"][1]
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


