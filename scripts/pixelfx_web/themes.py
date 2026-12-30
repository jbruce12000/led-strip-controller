"""Theme presets, demo presets, and effect parameter discovery/coercion."""

from __future__ import annotations

import inspect
import re

from pixelfx import colors, effects

from .random_palette import (
    HARMONY_HUE_OFFSETS,
    RANDOM_HARMONIES,
    color_distance,
    normalize_harmony,
    random_palette,
    random_theme_config,
)

# Functions to hide from the auto-discovered demo list
_HIDDEN_EFFECTS = {
    "set_pixel", "set_range", "set_all", "fill", "clear", "show",
}

# Optional demo overrides for functions that need specific args or nicer demos.
# Keys are function names from pixelfx.effects.
DEMO_OVERRIDES: dict[str, dict] = {
    "color_wipe": {"args": [colors.RED], "kwargs": {"duration_ms": 800}},
    "color_wipe_clear": {"args": [colors.BLUE], "kwargs": {"duration_ms": 800}},
    "blink": {"args": [colors.RED], "kwargs": {"times": 4, "on_time": 0.2, "off_time": 0.2}},
    "strobe": {"args": [colors.WHITE], "kwargs": {"flashes": 15}},
    "pulse": {"args": [colors.PURPLE], "kwargs": {"steps": 40, "wait": 0.01, "cycles": 2}},
    "breathe": {"args": [colors.TEAL], "kwargs": {"steps": 40, "wait": 0.01, "cycles": 2}},
    "theater_chase": {"args": [colors.WHITE], "kwargs": {"duration_ms": 800, "iterations": 10}},
    "theater_chase_rainbow": {"kwargs": {"duration_ms": 800, "iterations": 10}},
    "bounce": {"kwargs": {"colors": [colors.RED, colors.CYAN, colors.YELLOW], "count": 3, "size": 1, "duration_ms": 3000, "iterations": 4, "tail": 8}},
    "breathing_rainbow": {"kwargs": {"duration_s": 6.0, "steps": 180, "cycles": 2}},
    "color_morph": {"kwargs": {"duration_s": 4.0, "steps": 120, "cycles": 2}},
    "dual_gradient_sweep": {"kwargs": {"duration_ms": 1500, "iterations": 2, "meet_in_middle": True, "hold_ms": 250, "clear_after": True}},
    "lava_lamp": {"kwargs": {"blobs": 5, "duration_s": 12.0, "steps": 240, "background": (10, 0, 0)}},
    "sunset": {"kwargs": {"duration_s": 5.0, "steps": 150, "cycles": 1}},
    "candy_cane": {"kwargs": {"colors": [colors.RED, colors.WHITE], "group_size": 10, "duration_ms": 8000, "iterations": 2, "direction": "out"}},
    "chase": {"kwargs": {"direction": "out_in", "color": colors.GREEN, "brightness": 1.0, "duration_ms": 1000}},
    "chase_range": {"kwargs": {"direction": "out", "start_color": colors.RED, "end_color": colors.BLUE, "brightness": 1.0, "duration_ms": 1000}},
    "comet": {"args": [colors.CYAN], "kwargs": {"duration_ms": 1000, "iterations": 2}},
    "comets_explode": {"kwargs": {"color": colors.WHITE, "explode_colors": [colors.RED, colors.GREEN], "tail": 6, "duration_ms": 1200, "burst_ms": 900, "burst_steps": 30}},
    "comets_explode_flashy": {"kwargs": {"color": colors.WHITE, "explode_colors": [colors.RED, colors.GREEN], "tail": 6, "duration_ms": 1200, "flash_count": 4, "flash_pixels": 6, "flash_on": 0.04, "flash_off": 0.05, "repeats": 4}},
    "scanner": {"args": [colors.MAGENTA], "kwargs": {"duration_ms": 1000, "iterations": 3}},
    "rainbow_cycle": {"kwargs": {"wait": 0.01, "iterations": 1}},
    "rainbow": {"kwargs": {"wait": 0.01, "iterations": 1}},
    "rainbow_chase": {"kwargs": {"duration_ms": 6000, "iterations": 2}},
    "wave": {"kwargs": {"width": 9, "duration_ms": 4000, "iterations": 2, "direction": "out"}},
    "ripple": {"kwargs": {"color": colors.CYAN, "duration_ms": 1200, "waves": 4, "fade": 0.85}},
    "running_lights": {"kwargs": {"color": colors.RED, "duration_ms": 1200, "iterations": 3, "waves": 2}},
    "sparkle": {"kwargs": {"color": colors.WHITE, "wait": 0.04, "iterations": 60, "density": 0.12}},
    "twinkle": {"kwargs": {"density": 0.05, "decay": 0.90, "iterations": 150, "wait": 0.03}},
    "cylon_multi": {"kwargs": {"colors": [colors.RED, colors.CYAN, colors.GREEN], "duration_ms": 3000, "iterations": 2, "tail": 10}},
    "alternating": {"args": [[colors.RED, colors.GREEN, colors.BLUE]]},
    "gradient": {"args": [colors.RED, colors.BLUE]},
    "color_cycle": {"args": [[colors.RED, colors.ORANGE, colors.YELLOW, colors.GREEN, colors.BLUE, colors.PURPLE]], "kwargs": {"wait": 0.25, "iterations": 1}},
    "fade_in": {"args": [colors.WHITE], "kwargs": {"steps": 40, "wait": 0.01}},
    "fade_out": {"args": [None], "kwargs": {"steps": 40, "wait": 0.01}},
    "crossfade": {"args": [colors.RED, colors.BLUE], "kwargs": {"steps": 50, "wait": 0.01}},
    "color_drops": {"kwargs": {"duration": 1.0, "steps": 40}},
    "color_drops_every_n": {"kwargs": {"every_n": 23, "width": 3, "duration": 1.0, "steps": 40}},
    "splat": {"kwargs": {"width": 20, "colors": [colors.RED, colors.GREEN, colors.GOLD, colors.BLUE], "duration_ms": 50, "count": 100, "gap_ms": 200, "steps": 20}},
    "firework": {"kwargs": {"flash_pixels": 3, "repeats": 3}},
    "firecrackers": {"kwargs": {"start_color": colors.RED, "end_color": (255, 200, 0), "max_jump": 10, "flashes": 3, "flash_at_once": 6, "flash_on": 0.03, "flash_off": 0.03, "direction": "out"}},
    "surge": {"kwargs": {"every_n": 1, "duration": 2.0, "steps": 50, "color": colors.BLUE}},
    "flick": {"kwargs": {"every_n": 1, "duration_ms": 180}},
    "slow_color_change": {"kwargs": {"start_color": colors.RED, "end_color": colors.GREEN, "brightness": 1.0, "duration_s": 60.0, "steps": 240, "cycles": 1}},
    "halves": {"kwargs": {"color_a": colors.RED, "color_b": colors.GREEN, "cycle_s": 30.0, "steps": 60}},
    "split_sweep": {"kwargs": {"parts": 4, "color": colors.TEAL, "direction": "right", "duration_ms": 1000}},
    "slinky": {"kwargs": {"coils": 9, "stretch": 0.6, "steps": 360, "wait": 0.03, "cycles": 3, "direction": "right"}},
    "clear_random": {"kwargs": {"duration_ms": 5000}},
    "clear_sweep": {"kwargs": {"duration_ms": 5000, "direction": "random"}},
    "clear_accordian": {"kwargs": {"width": 19, "duration_ms": 2000}},
    "clear_push": {"kwargs": {"duration_ms": 5000, "direction": "random"}},
    "clear_fade": {"kwargs": {"duration_ms": 2000, "steps": 40}},
    "clear_center": {"kwargs": {"duration_ms": 2000, "direction": "out"}},
    "clear_sparkle_fade": {"kwargs": {"duration_ms": 3000}},
    "clear_flicker": {"kwargs": {"duration_ms": 2000, "flickers": 3}},
    "clear_split_push": {"kwargs": {"duration_ms": 3000}},
    "clear_crt": {"kwargs": {"duration_ms": 1500}},
}

# Extra demo variants (not 1:1 function names) can be added here if desired.
EXTRA_DEMOS: dict[str, dict] = {}


BUILTIN_THEMES: dict[str, dict] = {
    "classic": {
        "label": "Classic",
        "primary": colors.CYAN,
        "secondary": colors.RED,
        "tertiary": colors.GREEN,
        "accent": colors.GOLD,
        "neutral": colors.WHITE,
        "palette": [colors.RED, colors.GREEN, colors.BLUE],
        "palette_alt": [colors.RED, colors.ORANGE, colors.YELLOW, colors.GREEN, colors.BLUE, colors.PURPLE],
    },
    "christmas": {
        "label": "Christmas",
        "primary": colors.RED,
        "secondary": colors.GREEN,
        "tertiary": colors.WHITE,
        "accent": colors.GOLD,
        "neutral": colors.WHITE,
        "palette": [colors.RED, colors.GREEN, colors.WHITE, colors.GOLD],
        "palette_alt": [colors.RED, colors.GREEN, colors.GOLD, colors.WHITE, colors.RED, colors.GREEN],
    },
    "halloween": {
        "label": "Halloween",
        "primary": colors.ORANGE,
        "secondary": colors.PURPLE,
        "tertiary": (50, 255, 50),
        "accent": colors.AMBER,
        "neutral": colors.WHITE,
        "palette": [colors.ORANGE, colors.PURPLE, (50, 255, 50), colors.AMBER],
        "palette_alt": [colors.ORANGE, colors.PURPLE, (50, 255, 50), colors.ORANGE, colors.PURPLE, colors.AMBER],
    },
    "ocean": {
        "label": "Ocean",
        "primary": colors.CYAN,
        "secondary": colors.BLUE,
        "tertiary": colors.TURQUOISE,
        "accent": colors.WHITE,
        "neutral": colors.WHITE,
        "palette": [colors.BLUE, colors.CYAN, colors.TURQUOISE, colors.WHITE],
        "palette_alt": [colors.BLUE, colors.TEAL, colors.CYAN, colors.TURQUOISE, (0, 80, 255), colors.WHITE],
    },
    "fire": {
        "label": "Fire",
        "primary": colors.ORANGE,
        "secondary": colors.RED,
        "tertiary": colors.YELLOW,
        "accent": colors.WARM_WHITE,
        "neutral": colors.WARM_WHITE,
        "palette": [colors.RED, colors.ORANGE, colors.YELLOW, colors.WARM_WHITE],
        "palette_alt": [colors.RED, colors.ORANGE, colors.AMBER, colors.YELLOW, colors.RED, colors.WARM_WHITE],
    },
    "pastel": {
        "label": "Pastel",
        "primary": (255, 179, 186),
        "secondary": (186, 225, 255),
        "tertiary": (186, 255, 201),
        "accent": (255, 223, 186),
        "neutral": (255, 255, 240),
        "palette": [(255, 179, 186), (186, 225, 255), (186, 255, 201), (255, 223, 186)],
        "palette_alt": [(255, 179, 186), (255, 223, 186), (255, 255, 186), (186, 255, 201), (186, 225, 255), (219, 186, 255)],
    },
    "patriotic": {
        "label": "Patriotic",
        "primary": colors.RED,
        "secondary": colors.BLUE,
        "tertiary": colors.WHITE,
        "accent": colors.WHITE,
        "neutral": colors.WHITE,
        "palette": [colors.RED, colors.WHITE, colors.BLUE],
        "palette_alt": [colors.RED, colors.WHITE, colors.BLUE, colors.RED, colors.WHITE, colors.BLUE],
    },
    "the_blues": {
        "label": "The Blues",
        "primary": colors.BLUE,
        "secondary": colors.CYAN,
        "tertiary": colors.INDIGO,
        "accent": colors.COOL_WHITE,
        "neutral": colors.COOL_WHITE,
        "palette": [colors.BLUE, colors.CYAN, colors.TURQUOISE, colors.INDIGO],
        "palette_alt": [colors.BLUE, (0, 80, 200), colors.CYAN, colors.TURQUOISE, colors.INDIGO, colors.COOL_WHITE],
    },
    "mardi_gras": {
        "label": "Mardi Gras",
        "primary": (140, 30, 210),       # purple
        "secondary": colors.GOLD,        # gold
        "tertiary": (0, 210, 90),        # green
        "accent": (255, 240, 160),       # pale gold
        "neutral": colors.WHITE,
        "palette": [(140, 30, 210), colors.GOLD, (0, 210, 90)],
        "palette_alt": [(140, 30, 210), colors.GOLD, (0, 210, 90),
                        (140, 30, 210), colors.GOLD, (0, 210, 90)],
    },
}
DEFAULT_THEME = "classic"


def derive_gradients(palette) -> list[tuple[tuple, ...]]:
    """Derive multiple gradients from a palette (2-color, 3-color, and all colors).

    Gradients are not authored separately: stops are taken from the palette in
    order and wrap around. The result starts with adjacent 2-color pairs (at
    least two, for two-stop effect arguments), followed by consecutive 3-color
    triples when the palette has three or more colors, and finishes with one
    full-palette gradient that loops back to the first color.
    """
    stops = [tuple(c[:3]) for c in (palette or [])]
    if not stops:
        stops = [colors.WHITE]
    count = len(stops)
    at = lambda i: stops[i % count]
    gradients = [(at(i), at(i + 1)) for i in range(max(2, count))]
    if count >= 3:
        gradients.extend((at(i), at(i + 1), at(i + 2)) for i in range(count))
    gradients.append(tuple(stops + [stops[0]]))
    return gradients


# Gradients are always derived from each theme's palette, not hand-authored.
for _cfg in BUILTIN_THEMES.values():
    _gradients = derive_gradients(_cfg["palette"])
    _cfg["gradients"] = _gradients
    _cfg["gradient"], _cfg["gradient2"] = _gradients[0], _gradients[1]

# Active theme catalog. Seeded from BUILTIN_THEMES and synchronized with the
# `themes` table whenever the DB is initialized or a theme is edited/created.
THEMES: dict[str, dict] = {key: dict(val) for key, val in BUILTIN_THEMES.items()}

THEME_COLOR_KEYS = ("primary", "secondary", "tertiary", "accent", "neutral")
THEME_LIST_KEYS = ("palette", "palette_alt")
THEME_GRADIENT_KEYS = ("gradient", "gradient2")
THEME_GRADIENTS_KEY = "gradients"
THEME_CONFIG_KEYS = ("label",) + THEME_COLOR_KEYS + THEME_LIST_KEYS + THEME_GRADIENT_KEYS + (THEME_GRADIENTS_KEY,)


def _parse_color(value):
    """Parse '#rrggbb', 'r,g,b', or a 3/4-item sequence into an (R,G,B) tuple."""
    if isinstance(value, str):
        raw = value.strip().lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}", raw):
            return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
        if re.fullmatch(r"\d{1,3}(,\s*\d{1,3}){2}", raw):
            return tuple(max(0, min(255, int(part))) for part in raw.split(","))
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return colors.normalize_color(value[:3])[:3]
        except (TypeError, ValueError):
            return None
    return None


def theme_slug(label: str) -> str:
    """Turn a theme label into a safe ID."""
    slug = re.sub(r"[^a-z0-9]+", "_", str(label or "").lower()).strip("_")
    return slug or "custom_theme"


def normalize_theme(data: dict, base: dict | None = None) -> dict:
    """Validate and complete a theme's color configuration."""
    data = data or {}
    src = dict(base or {})
    label = str(data.get("label") or src.get("label") or "Custom theme").strip() or "Custom theme"
    out = {"label": label}
    defaults = BUILTIN_THEMES[DEFAULT_THEME]

    for key in THEME_COLOR_KEYS:
        parsed = _parse_color(data.get(key)) if data.get(key) is not None else None
        out[key] = parsed or src.get(key) or defaults[key]

    default_palette = [out[k] for k in ("primary", "secondary", "tertiary", "accent")]
    raw = data.get("palette")
    parsed = [_parse_color(x) for x in raw] if isinstance(raw, (list, tuple)) else None
    if parsed and all(parsed):
        out["palette"] = parsed
    elif raw is None and src.get("palette"):
        out["palette"] = [tuple(c) for c in src["palette"]]
    else:
        out["palette"] = list(default_palette)

    raw = data.get("palette_alt")
    parsed = [_parse_color(x) for x in raw] if isinstance(raw, (list, tuple)) else None
    if parsed and all(parsed):
        out["palette_alt"] = parsed
    elif raw is None and src.get("palette_alt"):
        out["palette_alt"] = [tuple(c) for c in src["palette_alt"]]
    else:
        base_pal = out["palette"]
        out["palette_alt"] = list((base_pal * 2)[:max(6, len(base_pal))])

    gradients = derive_gradients(out["palette"])
    out[THEME_GRADIENTS_KEY] = gradients
    out["gradient"], out["gradient2"] = gradients[0], gradients[1]
    return out


def sync_from_records(records) -> None:
    """Replace THEMES in place from DB theme records, keeping built-in order first."""
    by_id = {str(rec["id"]): rec for rec in records}
    ordered = {}
    for key, builtin in BUILTIN_THEMES.items():
        rec = by_id.pop(key, None)
        ordered[key] = ({k: rec[k] for k in THEME_CONFIG_KEYS} if rec else dict(builtin))
    for key, rec in sorted(by_id.items(), key=lambda kv: (str(kv[1].get("label") or kv[0]).lower(), kv[0])):
        ordered[key] = {k: rec[k] for k in THEME_CONFIG_KEYS if k in rec}
    THEMES.clear()
    THEMES.update(ordered)


def _is_white_like(value) -> bool:
    try:
        r, g, b = value[:3]
        return int(r) >= 240 and int(g) >= 240 and int(b) >= 240
    except Exception:
        return False


def _is_dark_like(value) -> bool:
    try:
        r, g, b = value[:3]
        return max(int(r), int(g), int(b)) <= 15
    except Exception:
        return False


def _themed_color_value(name: str, value, theme: dict):
    """Map a single color-ish value to the active theme."""
    if not isinstance(value, (tuple, list)) or len(value) < 3:
        return value
    if name in ("bg", "background"):
        return value
    if _is_dark_like(value):
        return value
    if name in ("color",):
        return theme["neutral"] if _is_white_like(value) else theme["primary"]
    if name in ("start_color", "from_color"):
        return theme["gradient"][0]
    if name in ("end_color", "to_color"):
        return theme["gradient"][1]
    if name in ("color_a",):
        return theme["gradient2"][0]
    if name in ("color_b",):
        return theme["gradient2"][1]
    # Generic fallback: keep white-ish as neutral, otherwise primary
    return theme["neutral"] if _is_white_like(value) else theme["primary"]


def _themed_colors_list(name: str, value, theme: dict):
    """Map a list of colors to the active theme palette."""
    if not isinstance(value, (list, tuple)):
        return value
    original = list(value)
    if name == "explode_colors":
        base = [theme["secondary"], theme["tertiary"], theme["accent"], theme["primary"]]
        return [base[i % len(base)] for i in range(len(original))]
    if name == "colors":
        # Preserve intended list size; use wider palette for longer lists.
        source = theme["palette_alt"] if len(original) > 4 else theme["palette"]
        if len(original) <= len(source):
            return list(source[:len(original)])
        return [source[i % len(source)] for i in range(len(original))]
    # Fallback: theme palette
    source = theme["palette"]
    return [source[i % len(source)] for i in range(len(original))]


def apply_theme_to_spec(spec: dict, theme_name: str, fn=None, *, theme: dict | None = None) -> dict:
    """Return a copy of a demo spec with colors remapped for the theme.

    Callers may pass an explicit ``theme`` (such as a rotated view of the
    active palette) to override the catalog lookup for this run.
    """
    if theme is None:
        theme = THEMES.get(theme_name, THEMES[DEFAULT_THEME])
        if theme_name == DEFAULT_THEME:
            return {"args": list(spec.get("args", [])), "kwargs": dict(spec.get("kwargs", {}))}

    args = list(spec.get("args", []))
    kwargs = dict(spec.get("kwargs", {}))

    # Map positional args using function signature when available.
    if fn is not None and args:
        try:
            sig = inspect.signature(fn)
            params = list(sig.parameters.values())[1:]  # skip pixels
        except (TypeError, ValueError):
            params = []
        for i, arg in enumerate(args):
            if i >= len(params):
                break
            pname = params[i].name
            if pname in ("colors", "explode_colors"):
                args[i] = _themed_colors_list(pname, arg, theme)
            elif isinstance(arg, (list, tuple)) and arg and isinstance(arg[0], (list, tuple, int)) and pname == "colors":
                args[i] = _themed_colors_list(pname, arg, theme)
            elif isinstance(arg, (tuple, list)) and len(arg) >= 3 and all(isinstance(x, (int, float)) for x in arg[:3]):
                # Single color tuple
                args[i] = _themed_color_value(pname, arg, theme)
            elif isinstance(arg, list) and arg and isinstance(arg[0], (tuple, list)):
                # List of colors passed positionally
                args[i] = _themed_colors_list(pname, arg, theme)

    # Map keyword args
    for key, value in list(kwargs.items()):
        if key in ("colors", "explode_colors"):
            kwargs[key] = _themed_colors_list(key, value, theme)
        elif isinstance(value, (tuple, list)) and len(value) >= 3 and all(isinstance(x, (int, float)) for x in value[:3]):
            kwargs[key] = _themed_color_value(key, value, theme)
        elif isinstance(value, list) and value and isinstance(value[0], (tuple, list)):
            kwargs[key] = _themed_colors_list(key, value, theme)

    return {"args": args, "kwargs": kwargs}


def discover_effects() -> list[str]:
    """Discover runnable effect function names from pixelfx.effects."""
    names = []
    for name in sorted(dir(effects)):
        if name.startswith("_") or name in _HIDDEN_EFFECTS:
            continue
        fn = getattr(effects, name, None)
        if not callable(fn):
            continue
        # Only include functions defined in the effects module (skip imported helpers)
        mod = getattr(fn, "__module__", "")
        if mod != effects.__name__:
            continue
        names.append(name)
    # include any extras
    for name in EXTRA_DEMOS:
        if name not in names:
            names.append(name)
    return names


def effect_param_schema(name: str = "") -> dict:
    """Return editable parameter metadata for one effect or all effects."""
    def build(effect_name: str) -> dict:
        if effect_name == "clear":
            return {}
        if effect_name in EXTRA_DEMOS:
            spec = EXTRA_DEMOS[effect_name]
            fn = getattr(effects, spec["func"], None)
        else:
            fn = getattr(effects, effect_name, None)
            spec = DEMO_OVERRIDES.get(effect_name, {})
        if not callable(fn):
            return {}
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            return {}
        base_kwargs = dict(spec.get("kwargs", {}))
        args = list(spec.get("args", []))
        params = list(sig.parameters.values())[1:]
        fields = []
        for i, p in enumerate(params):
            if p.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                continue
            default = None if p.default is inspect._empty else p.default
            if p.name in base_kwargs:
                default = base_kwargs[p.name]
            elif i < len(args):
                default = args[i]
            if isinstance(default, bool):
                kind = "boolean"
            elif isinstance(default, (int, float)):
                kind = "number"
            elif isinstance(default, str) or p.name in {"direction", "mode"}:
                kind = "text"
            elif default is None or isinstance(default, (tuple, list)):
                kind = "color"
            else:
                kind = "text"
            fields.append({"name": p.name, "kind": kind, "default": default})
        return {"fields": fields}

    if name:
        return build(name)
    return {effect: build(effect)["fields"] for effect in discover_effects()}


def coerce_effect_params(name: str, params, theme_name: str = DEFAULT_THEME) -> dict:
    """Coerce user-supplied effect kwargs to values the effect can accept."""
    if not isinstance(params, dict):
        return {}
    fn = getattr(effects, name, None)
    if name in EXTRA_DEMOS:
        fn = getattr(effects, EXTRA_DEMOS[name]["func"], None)
    if not callable(fn):
        return {}
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return {}
    allowed = {p.name: p for p in list(sig.parameters.values())[1:]}

    def coerce_color(value):
        parsed = _parse_color(value)
        return value if parsed is None else parsed

    out = {}
    for key, value in params.items():
        if key not in allowed or value is None:
            continue
        p = allowed[key]
        default = None if p.default is inspect._empty else p.default
        try:
            if isinstance(default, bool):
                out[key] = str(value).strip().lower() in ("1", "true", "yes", "on")
            elif isinstance(default, int) and not isinstance(default, bool):
                out[key] = int(value)
            elif isinstance(default, float):
                out[key] = float(value)
            elif isinstance(default, str):
                out[key] = str(value)
            elif isinstance(default, (tuple, list)) or (default is None and key in {"color", "start_color", "end_color", "bg", "background"}):
                out[key] = coerce_color(value)
                if isinstance(out[key], list) and out[key] and isinstance(out[key][0], (list, tuple)):
                    out[key] = [coerce_color(v) for v in out[key]]
            else:
                out[key] = value
        except (TypeError, ValueError):
            continue
    return out
