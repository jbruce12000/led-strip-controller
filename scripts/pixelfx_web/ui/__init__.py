"""Assemble the self-contained HTML page from static assets."""

from pathlib import Path

_DIR = Path(__file__).resolve().parent
_CSS = (_DIR / "style.css").read_text(encoding="utf-8")
_JS_FILES = ("core.js", "effects.js", "sequences.js", "groups.js", "strips.js", "color_picker.js", "themes.js")
_JS = "\n".join((_DIR / name).read_text(encoding="utf-8") for name in _JS_FILES)
_TEMPLATE = (_DIR / "template.html").read_text(encoding="utf-8")

HTML = _TEMPLATE.replace("__CSS__", _CSS).replace("__JS__", _JS)
