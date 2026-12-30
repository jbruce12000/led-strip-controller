"""Regression tests for web simulator client-side startup and color picker.

All JS modules are concatenated into a single <script> tag. Calling init()
before every top-level let/const declaration has been evaluated causes a TDZ
ReferenceError inside an async function; the rejected promise leaves effects
and themes unloaded (only the static <option value="classic"> remains).
"""

import json
import re
from pathlib import Path

import pytest

from scripts.pixelfx_web import ui, themes

UI_DIR = Path(ui.__file__).resolve().parent


def _script_body():
    html = ui.HTML
    assert html.count("<script>") == 1
    return html.split("<script>", 1)[1].split("</script>", 1)[0]


def _init_calls(script):
    return [m.start() for m in re.finditer(r"^\s*init\(\);\s*$", script, re.M)]


def _default_responses():
    effects = themes.discover_effects()
    theme_records = [
        {"id": key, "label": cfg["label"], **{k: list(v) if isinstance(v, tuple) else v for k, v in cfg.items()}}
        for key, cfg in themes.BUILTIN_THEMES.items()
    ]
    return {
        "/themes": {"themes": theme_records, "default": themes.DEFAULT_THEME},
        "/effects": {"effects": effects},
        "/effect-params?effect=" + effects[0]: {"effect": effects[0], "params": {}},
        "/strips": {"strips": [], "active": None},
        "/groups": {"groups": []},
        "/sequences": {"sequences": []},
        "/controllers/status": {"controllers": []},
    }


def _browser_context(script, responses):
    """Execute the exact assembled page JS against a small DOM/canvas stub."""
    quickjs = pytest.importorskip("quickjs")
    calls = _init_calls(script)
    assert len(calls) == 1
    # Capture an unhandled rejection from init() instead of letting it vanish.
    script = script.replace("    init();", '    init().catch(e => __logs.push("INIT ERROR: " + (e && e.stack || e)));', 1)

    ids = sorted(set(re.findall(r'id="([^"]+)"', ui.HTML)))
    stub = r"""
globalThis.__logs = [];
const console = {
  log: (...a) => __logs.push('LOG ' + a.join(' ')),
  error: (...a) => __logs.push('ERR ' + a.join(' ')),
};
function URLSearchParams(q) { this.get = (k) => { const m = (q || '').match(new RegExp(k + '=([^&]+)')); return m ? m[1] : null; }; }
function ctx2d() { return {
  clearRect(){}, beginPath(){}, arc(){}, closePath(){}, fill(){}, save(){}, restore(){},
  clip(){}, drawImage(){}, putImageData(){},
  createImageData(w, h) { return { data: new Uint8ClampedArray(w * h * 4) }; },
  stroke(){}, strokeRect(){}, moveTo(){}, lineTo(){},
}; }
function El(id) {
  this.id = id; this.value = ''; this.textContent = ''; this._html = '';
  this.dataset = {}; this.style = {}; this.checked = false; this.children = [];
  this._byId = {}; this._listeners = {};
  this.classList = { toggle(){}, contains(){ return !!this._active; }, add(){ this._active = true; }, remove(){} };
  this.append = function(...a) {
    this.children.push(...a);
    a.forEach(c => { if (c && c.id) this._byId[c.id] = c; });
  };
  this.appendChild = function(c) {
    this.children.push(c);
    if (c && c.id) this._byId[c.id] = c;
    return c;
  };
  this.addEventListener = function(type, fn) { this._listeners[type] = fn; };
  Object.defineProperty(this, 'innerHTML', {
    get() { return this._html; },
    set(v) {
      this._html = v;
      this._byId = {};
      this.children = [];
      const re = /<([a-zA-Z][\w]*)([^>]*)>/g;
      let m;
      while ((m = re.exec(v))) {
        const attrs = m[2];
        const idMatch = attrs.match(/id="([^"]+)"/);
        const classMatch = attrs.match(/class="([^"]+)"/);
        if (!idMatch && !classMatch) continue;
        const el = new El(idMatch ? idMatch[1] : '');
        if (classMatch) el.className = classMatch[1];
        const w = attrs.match(/width="(\d+)"/);
        const h = attrs.match(/height="(\d+)"/);
        if (w) el.width = Number(w[1]);
        if (h) el.height = Number(h[1]);
        if (idMatch) this._byId[idMatch[1]] = el;
        this.children.push(el);
      }
    },
  });
  this.querySelector = function(sel) {
    if (sel[0] === '#') return this._byId[sel.slice(1)] || null;
    if (sel[0] === '.') return this.children.find(c => c.className === sel.slice(1)) || null;
    return this._byId[sel.replace('#', '')] || null;
  };
  this.querySelectorAll = function(sel) {
    if (sel[0] === '.') return this.children.filter(c => c.className === sel.slice(1));
    return [];
  };
  this.contains = function(node) {
    if (node === this) return true;
    return this.children.some(c => c.contains && c.contains(node));
  };
  this.getBoundingClientRect = function() { return { left: 0, top: 0, width: 240, height: 240, bottom: 240 }; };
  this.getContext = ctx2d;
}
function findById(root, id) {
  if (!root) return null;
  if (root.id === id) return root;
  if (root._byId && root._byId[id]) return root._byId[id];
  for (const child of (root.children || [])) {
    const found = findById(child, id);
    if (found) return found;
  }
  return null;
}
const ELEMENTS = {};
const document = {
  getElementById: id => ELEMENTS[id] || null,
  querySelectorAll: () => [],
  querySelector: () => null,
  createElement: tag => new El(tag),
  createTextNode: t => ({ textContent: t }),
  addEventListener: function(type, fn) { (this._listeners || (this._listeners = {}))[type] = fn; },
  body: new El('body'),
  documentElement: new El('html'),
  activeElement: null,
};
const window = { innerWidth: 1000, innerHeight: 800 };
const localStorage = { getItem: () => null, setItem: () => {} };
const location = { search: '' };
function EventSource() {}
function setInterval() {}
function requestAnimationFrame(fn) {}
const __RESPONSES = __RESPONSES_JSON__;
const fetch = async (url) => {
  __logs.push('FETCH ' + url);
  const data = __RESPONSES[url] || {};
  return { ok: true, json: async () => data };
};
"""
    stub = stub.replace("__RESPONSES_JSON__", json.dumps(responses))
    setup = "\n".join(f"ELEMENTS[{name!r}] = new El({name!r});" for name in ids)
    setup += "\nELEMENTS['n'].value = '100';"

    ctx = quickjs.Context()
    ctx.eval(stub + "\n" + setup + "\n" + script)
    for _ in range(100):
        if not ctx.execute_pending_job():
            break
    return ctx


def test_every_js_asset_is_assembled():
    files = {p.name for p in UI_DIR.glob("*.js")}
    assert files == set(ui._JS_FILES)
    for name in ui._JS_FILES:
        assert (UI_DIR / name).read_text(encoding="utf-8") in ui.HTML


def test_init_runs_after_all_js_modules_are_initialized():
    script = _script_body()
    calls = _init_calls(script)
    assert len(calls) == 1, "init() must be called exactly once from the assembled page"
    bootstrap_pos = calls[0]

    # No individual module may start the bootstrap before later modules load.
    for name in ui._JS_FILES:
        source = (UI_DIR / name).read_text(encoding="utf-8")
        assert not _init_calls(source), f"{name} must not call init() itself"
        body = source.strip()
        assert script.find(body) + len(body) <= bootstrap_pos, (
            f"init() runs before {name} finishes evaluating"
        )

    # Every top-level lexical binding must be initialized before init() runs,
    # otherwise initThemeEditor() throws a TDZ ReferenceError.
    for match in re.finditer(r"^    (?:const|let|var)\s+([A-Za-z_$][\w$]*)", script, re.M):
        assert match.start() < bootstrap_pos, (
            f"init() runs before '{match.group(1)}' is initialized"
        )

    assert "await initThemeEditor();" in script
    assert "await loadEffects();" in script


def test_startup_loads_effects_and_themes_in_browser_runtime():
    """Execute the exact assembled page JS with a DOM stub and fake endpoints."""
    responses = _default_responses()
    ctx = _browser_context(_script_body(), responses)

    logs = ctx.eval("__logs.join('\\n')")
    assert "INIT ERROR:" not in logs, logs
    assert "ERR " not in logs, logs
    assert "FETCH /themes" in logs, logs
    assert "FETCH /effects" in logs, logs

    theme_ids = json.loads(ctx.eval("JSON.stringify(ELEMENTS['theme'].children.map(c => c.value))"))
    assert set(theme_ids) == set(themes.BUILTIN_THEMES), theme_ids

    effects = themes.discover_effects()
    button_labels = json.loads(ctx.eval("JSON.stringify(ELEMENTS['controls'].children.map(c => c.textContent))"))
    assert set(effects) <= set(button_labels), button_labels


def test_clicking_theme_color_circle_opens_circular_wheel_popup():
    """Clicking a color circle must show the HSV wheel with a live hex/RGB readout."""
    ctx = _browser_context(_script_body(), _default_responses())
    logs = ctx.eval("__logs.join('\\n')")
    assert "INIT ERROR:" not in logs, logs
    assert "ERR " not in logs, logs

    popup_selector = "document.body.children.filter(c => c.className === 'color-wheel-popup')"
    assert json.loads(ctx.eval(f"JSON.stringify({popup_selector}.length)")) == 0

    # The theme editor creates its color circles at startup; the first field
    # (Primary) is seeded from the default Mardi Gras palette (140, 30, 210).
    ctx.eval("findById(ELEMENTS['thColorRows'], 'thColor-primary').onclick()")

    assert json.loads(ctx.eval(f"JSON.stringify({popup_selector}.length)")) == 1
    assert ctx.eval(f"{popup_selector}[0].style.display") == "flex"
    popup = f"{popup_selector}[0]"
    assert ctx.eval(f"{popup}.querySelector('#cwCanvas').width") == 240
    assert ctx.eval(f"{popup}.querySelector('#cwHex').value") == "#8C1ED2"
    assert ctx.eval(f"{popup}.querySelector('#cwRgb').textContent") == "rgb(140, 30, 210)"

    # Done closes the wheel; reopening a palette circle shows the wheel again.
    ctx.eval(f"{popup}.querySelector('#cwDone')._listeners.click()")
    assert ctx.eval(f"{popup}.style.display") == "none"
    ctx.eval("ELEMENTS['thPalette'].children[0].children[0].onclick()")
    assert ctx.eval(f"{popup}.style.display") == "flex"

    logs = ctx.eval("__logs.join('\\n')")
    assert "INIT ERROR:" not in logs, logs
    assert "ERR " not in logs, logs
