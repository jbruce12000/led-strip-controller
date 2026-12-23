"""
Simple web simulator for pixelfx effects using a MockStrip-like in-memory strip.

Run:
    ./venv/bin/python scripts/controller.py

Then open:
    http://localhost:8765

Set PORT=<port> to override the default port.
Set HOST=<ip> to override the bind address (defaults to 0.0.0.0, auto-detected for display).
Physical LED output is opt-in per controller ("Enable physical hardware output") and safely
falls back to the browser preview when drivers or hardware are unavailable.
Saved sequences are stored in a local SQLite database at ./db/lights.db.
Set PIXELFX_DB=<path> to override the database location.
"""

from __future__ import annotations

import inspect
import json
import os
import queue
import re
import socket
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# Allow running from project root without installing the package
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pixelfx import colors, effects
from pixelfx.utils import MockStrip


NUM_PIXELS = 100


class StopEffect(Exception):
    """Raised to interrupt a running effect."""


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


HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>pixelfx simulator</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #111; color: #eee; margin: 24px; }
    h1 { margin: 0 0 8px; font-size: 20px; }
    p { color: #bbb; margin-top: 0; }
    #strip { display: flex; flex-wrap: nowrap; gap: 2px; margin: 16px 0; padding: 10px; background: #111; border-radius: 10px; max-width: 100%; overflow: hidden; align-items: center; position: sticky; top: 0; z-index: 5; }
    .led { flex: 1 1 0; min-width: 1px; max-width: 18px; aspect-ratio: 1 / 1; height: auto; border-radius: 2px; background: #111; box-shadow: inset 0 0 4px #000; }
    .controls { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
    button { background: #2a2a2a; color: #eee; border: 1px solid #444; padding: 8px 12px; border-radius: 8px; cursor: pointer; }
    button:hover { background: #3a3a3a; }
    button.primary { background: #2f5f2f; border-color: #4a8a4a; }
    button.danger { background: #5a2a2a; border-color: #8a4a4a; }
    button.small { padding: 4px 8px; font-size: 12px; }
    #status { color: #9ad; font-size: 14px; min-height: 20px; flex: 1; }
    .row { margin: 10px 0; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    label { color: #bbb; font-size: 14px; display: inline-flex; gap: 6px; align-items: center; }
    input, select { background: #1a1a1a; color: #eee; border: 1px solid #444; padding: 6px; border-radius: 6px; }
    input[type="number"] { width: 80px; }
    input[type="text"] { width: 220px; }
    select { min-width: 140px; }
    .tabs { display: flex; gap: 8px; margin: 16px 0 0; border-bottom: 1px solid #333; }
    .tab-btn { border-radius: 8px 8px 0 0; border-bottom: none; background: #1d1d1d; color: #bbb; }
    .tab-btn.active { background: #2a2a2a; color: #fff; border-color: #555; }
    .tab-panel { display: none; padding: 14px 0; }
    .tab-panel.active { display: block; }
    .panel { background: #181818; border: 1px solid #333; border-radius: 10px; padding: 12px; margin: 10px 0; }
    .panel h2 { margin: 0 0 10px; font-size: 16px; }
    .muted { color: #aaa; font-size: 13px; }
    .warning { color: #ffcc66; background: #3a2e10; border: 1px solid #7a5a1a; padding: 8px 10px; border-radius: 8px; margin: 8px 0; font-size: 13px; }
    table { width: 100%; border-collapse: collapse; margin-top: 8px; }
    th, td { border-bottom: 1px solid #333; padding: 8px 6px; text-align: left; vertical-align: middle; }
    th { color: #bbb; font-size: 13px; font-weight: 600; }
    .seq-items td select, .seq-items td input { width: 100%; min-width: 0; box-sizing: border-box; }
    .seq-items .actions { white-space: nowrap; width: 1%; }
    .seq-items tr.draggable { cursor: grab; }
    .seq-items tr.dragging { opacity: 0.4; }
    .seq-items tr.drag-over-top td { border-top: 3px solid #7ad; }
    .seq-items tr.drag-over-bottom td { border-bottom: 3px solid #7ad; }
    .seq-items tr.just-created td { animation: rowFlash 1s ease-out; }
    @keyframes rowFlash {
      0% { background: #2d5a3d; }
      100% { background: transparent; }
    }
    .drag-handle { color: #888; cursor: grab; padding: 4px 6px; user-select: none; }
    .saved-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
    .saved-item { display: flex; gap: 8px; align-items: center; justify-content: space-between; padding: 8px; background: #141414; border: 1px solid #2f2f2f; border-radius: 8px; }
    .saved-item.draggable { cursor: grab; }
    .saved-item.dragging { opacity: 0.4; }
    .saved-item.drag-over-top { border-top: 3px solid #7ad; }
    .saved-item.drag-over-bottom { border-bottom: 3px solid #7ad; }
    .saved-meta { color: #bbb; font-size: 12px; }
    .controller-status { color: #aaa; font-size: 12px; }
    .controller-status.running { color: #7ad; }
    .controller-status.closed { color: #d88; }
    .saved-actions { display: flex; gap: 6px; flex-wrap: wrap; }
    .link-grid { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }
    .link-chip { display: inline-flex; align-items: center; gap: 5px; padding: 5px 9px; background: #141414; border: 1px solid #3a3a3a; border-radius: 14px; font-size: 13px; }
    .linked-sequences { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
    .spacer { flex: 1; }
  </style>
</head>
<body>
  <h1>pixelfx mock strip simulator</h1>
  <p>Runs real Python <code>pixelfx</code> effects on a virtual strip and streams frames to this page.</p>

  <div class="row">
    <label>Pixels <input id="n" type="number" value="100" min="1" max="300" /></label>
    <label>Theme
      <select id="theme">
        <option value="classic">Classic</option>
      </select>
    </label>
    <button id="stopBtn" class="danger" onclick="stopAll()">Stop</button>
    <span id="status">Idle</span>
  </div>

  <div id="strip"></div>

  <div class="tabs">
    <button class="tab-btn active" data-tab="effectsTab" onclick="showTab('effectsTab', this)">Effects</button>
    <button class="tab-btn" data-tab="sequenceTab" onclick="showTab('sequenceTab', this)">Sequences</button>
    <button class="tab-btn" data-tab="configTab" onclick="showTab('configTab', this)">Controllers</button>
    <button class="tab-btn" data-tab="groupsTab" onclick="showTab('groupsTab', this)">Groups</button>
  </div>

  <div id="effectsTab" class="tab-panel active">
    <div class="row">
      <span class="muted">Click an effect to run it using the selected theme, or tune parameters below and run it.</span>
    </div>
    <div class="controls" id="controls">
      <button onclick="runEffect('clear')">clear</button>
    </div>
    <div class="panel">
      <h2>Effect parameters</h2>
      <div class="row">
        <label>Effect <select id="paramEffect" onchange="loadEffectParams(this.value)"></select></label>
        <button onclick="runConfiguredEffect()">Run with parameters</button>
        <span class="muted">Colors accept hex (<code>#ff0000</code>) or <code>r,g,b</code>.</span>
      </div>
      <div id="paramFields" class="row"></div>
    </div>
  </div>

  <div id="sequenceTab" class="tab-panel">
    <div class="panel">
      <h2>Sequence builder</h2>
      <div class="row">
        <label>Name <input id="seqName" type="text" value="New sequence" /></label>
        <label>Playlist loops <input id="seqRepeat" type="number" min="0" max="999" value="0" /></label>
        <span class="muted">0 = loop forever. Each item runs for its cycle count before moving to the next. Assign this sequence to a group on the Groups tab to run it.</span>
      </div>

      <div class="row">
        <label>Step type
          <select id="seqKind" onchange="toggleStepKind()">
            <option value="effect">Effect</option>
            <option value="sequence">Saved sequence</option>
          </select>
        </label>
        <label id="seqEffectLabel">Effect <select id="seqEffect"></select></label>
        <label id="seqRefLabel" style="display:none;">Saved sequence <select id="seqRef"></select></label>
        <label>Theme <select id="seqTheme"></select></label>
        <label>Cycles <input id="seqCycles" type="number" min="1" max="100" value="1" /></label>
        <button onclick="addSequenceItem()">Add step</button>
      </div>
      <div id="seqWarning" class="warning" style="display:none;"></div>

      <table class="seq-items">
        <thead>
          <tr>
            <th style="width: 34%">Effect</th>
            <th style="width: 18%">Theme</th>
            <th style="width: 10%">Cycles</th>
            <th style="width: 20%">Parameters</th>
            <th style="width: 8%">Order</th>
            <th style="width: 10%">Actions</th>
          </tr>
        </thead>
        <tbody id="seqItemsBody">
          <tr><td colspan="6" class="muted">No steps yet. Add effects to build a sequence.</td></tr>
        </tbody>
      </table>

      <div class="row" style="margin-top: 12px;">
        <button class="primary" onclick="saveSequence()">Save sequence</button>
        <button onclick="undoSequenceChange()">Undo</button>
        <button onclick="newSequence()">New</button>
        <span class="muted" id="seqMeta">Unsaved sequence</span>
      </div>
    </div>

    <div class="panel">
      <div class="row" style="justify-content: space-between;">
        <h2>Saved sequences</h2>
        <div class="row" style="margin: 0;">
          <button class="small" onclick="exportSequences()">Export JSON</button>
          <button class="small" onclick="document.getElementById('seqImportFile').click()">Import JSON</button>
          <input id="seqImportFile" type="file" accept="application/json,.json" style="display:none;" onchange="importSequencesFile(this)" />
        </div>
      </div>
      <div id="savedSequences" class="saved-list"></div>
    </div>
  </div>

  <div id="configTab" class="tab-panel">
    <div class="panel">
      <h2>Controllers (Raspberry Pi strips)</h2>
      <div class="muted">Settings for physical LED strip controllers. The active strip's pixel count is used by the simulator.</div>
      <div class="row" style="margin-top: 10px;">
        <label>Name <input id="cfgName" type="text" value="Main strip" /></label>
        <label>GPIO pin
          <select id="cfgPin">
            <option value="D18">D18 (GPIO 18)</option>
            <option value="D12">D12 (GPIO 12)</option>
            <option value="D13">D13 (GPIO 13)</option>
            <option value="D19">D19 (GPIO 19)</option>
            <option value="D21">D21 (GPIO 21)</option>
            <option value="D10">D10 (GPIO 10)</option>
            <option value="D4">D4 (GPIO 4)</option>
          </select>
        </label>
        <label>Pixels <input id="cfgPixels" type="number" min="1" max="300" value="100" /></label>
      </div>
      <div class="row">
        <label>Pixel order
          <select id="cfgOrder">
            <option value="GRB">GRB (WS2812 common)</option>
            <option value="RGB">RGB</option>
            <option value="BGR">BGR</option>
            <option value="BRG">BRG</option>
            <option value="RGBW">RGBW</option>
            <option value="GRBW">GRBW</option>
          </select>
        </label>
        <label>Chipset
          <select id="cfgChipset">
            <option value="WS2812B">WS2812B</option>
            <option value="WS2811">WS2811</option>
            <option value="SK6812">SK6812</option>
            <option value="NEOPIXEL">NeoPixel</option>
          </select>
        </label>
        <label>Frequency (Hz) <input id="cfgFrequency" type="number" min="1" value="800000" /></label>
        <label>DMA channel <input id="cfgDma" type="number" min="0" max="15" value="10" /></label>
      </div>
      <div class="row">
        <label><input id="cfgInvert" type="checkbox" /> Invert signal</label>
        <label><input id="cfgActive" type="checkbox" /> Active strip</label>
      </div>
      <div class="row">
        <label><input id="cfgHardwareEnabled" type="checkbox" /> Enable physical hardware output</label>
        <label>Backend
          <select id="cfgHardwareBackend">
            <option value="auto">Auto</option>
            <option value="neopixel">Adafruit NeoPixel (board)</option>
            <option value="rpi_ws281x">rpi_ws281x</option>
          </select>
        </label>
        <button class="small" onclick="testHardware()">Test hardware</button>
        <span class="muted">Requires Raspberry Pi / LED driver support. The browser preview always runs.</span>
      </div>
      <div class="row">
        <button class="primary" onclick="saveStrip()">Save strip</button>
        <button onclick="newStrip()">New</button>
        <span class="muted" id="cfgMeta">Unsaved strip</span>
      </div>
    </div>

    <div class="panel">
      <h2>Configured strips</h2>
      <div id="savedStrips" class="saved-list"></div>
    </div>
  </div>

  <div id="groupsTab" class="tab-panel">
    <div class="panel">
      <h2>Controller groups</h2>
      <div class="muted">A group contains one or more configured strips. Attach a sequence to a group on the Sequences tab to run it synchronized across those strips. A strip can belong to only one group; selecting it here moves it out of any other group.</div>
      <div class="row" style="margin-top: 10px;">
        <label>Group name <input id="grpName" type="text" value="New group" /></label>
        <label>Sequence <select id="grpSequence"><option value="">(no sequence)</option></select></label>
        <button onclick="saveGroup()">Save group</button>
        <button onclick="runCurrentGroup()">Run group</button>
        <button onclick="newGroup()">New</button>
        <span class="muted" id="grpMeta">Unsaved group</span>
      </div>
      <div class="row">
        <label><input id="grpHoursEnabled" type="checkbox" onchange="toggleGroupHoursInputs()" /> Enable hours of operation</label>
        <label>On at <input id="grpHoursStart" type="time" value="00:00" /></label>
        <label>Off at <input id="grpHoursEnd" type="time" value="23:59" /></label>
        <span class="muted">Local time window for all strips in this group.</span>
      </div>
      <div id="grpStrips" class="link-grid"></div>
    </div>

    <div class="panel">
      <h2>Saved groups</h2>
      <div id="savedGroups" class="saved-list"></div>
    </div>
  </div>

  <script>
    const stripEl = document.getElementById('strip');
    const statusEl = document.getElementById('status');
    const nEl = document.getElementById('n');
    const themeEl = document.getElementById('theme');
    const controlsEl = document.getElementById('controls');
    const seqKindEl = document.getElementById('seqKind');
    const seqEffectEl = document.getElementById('seqEffect');
    const seqRefEl = document.getElementById('seqRef');
    const seqThemeEl = document.getElementById('seqTheme');
    const seqItemsBody = document.getElementById('seqItemsBody');
    const savedSequencesEl = document.getElementById('savedSequences');
    const seqMetaEl = document.getElementById('seqMeta');
    const seqWarningEl = document.getElementById('seqWarning');
    const savedStripsEl = document.getElementById('savedStrips');
    const cfgMetaEl = document.getElementById('cfgMeta');

    let THEMES = [];
    let EFFECTS = [];
    let effectParamCache = {};
    let currentSequenceId = null;
    let sequenceItems = [];
    let sequenceHistory = [];
    let savedSequencesCache = [];
    let savedDragIndex = null;
    let currentStripId = null;
    let savedStripsCache = [];
    let savedGroupsCache = [];
    let currentGroupId = null;
    let groupStripIds = new Set();

    function render(frame) {
      stripEl.innerHTML = '';
      const n = frame.length;
      stripEl.style.gap = n > 150 ? '1px' : (n > 60 ? '2px' : '4px');
      frame.forEach(([r,g,b]) => {
        const d = document.createElement('div');
        d.className = 'led';
        d.style.background = `rgb(${r}, ${g}, ${b})`;
        const glow = Math.max(r,g,b);
        d.style.boxShadow = glow > 0 ? `0 0 ${Math.max(2, 4 + glow/40)}px rgba(${r},${g},${b},${0.8})` : 'inset 0 0 2px #000';
        stripEl.appendChild(d);
      });
    }

    function emptyFrame(n) {
      return Array.from({length: n}, () => [0,0,0]);
    }

    render(emptyFrame(parseInt(nEl.value || '100', 10)));
    nEl.addEventListener('change', () => render(emptyFrame(parseInt(nEl.value || '100', 10))));

    // SSE stream for frames
    const evt = new EventSource('/events');
    evt.onmessage = (e) => {
      const msg = JSON.parse(e.data);
      if (msg.type === 'frame') render(msg.pixels);
      if (msg.type === 'status') statusEl.textContent = msg.message;
    };
    evt.onerror = () => { statusEl.textContent = 'Disconnected (is the server running?)'; };

    function showTab(tabId, btn) {
      document.querySelectorAll('.tab-panel').forEach(p => p.classList.toggle('active', p.id === tabId));
      if (!btn) btn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b === btn));
    }

    async function runEffect(name, params) {
      const n = parseInt(nEl.value || '100', 10);
      const theme = themeEl.value || 'classic';
      const body = { effect: name, n, theme, params: params || {} };
      statusEl.textContent = 'Running ' + name + '...';
      try {
        const res = await fetch('/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        const data = await res.json();
        if (!data.started && data.error) statusEl.textContent = 'Error: ' + data.error;
      } catch (err) {
        statusEl.textContent = 'Error: ' + err;
      }
    }

    async function stopAll() {
      try {
        await fetch('/stop');
      } catch (err) {
        statusEl.textContent = 'Error: ' + err;
      }
    }

    function fillSelect(selectEl, options, value) {
      selectEl.innerHTML = '';
      options.forEach(opt => {
        const o = document.createElement('option');
        o.value = opt.value;
        o.textContent = opt.label;
        selectEl.appendChild(o);
      });
      if (value && options.some(o => o.value === value)) selectEl.value = value;
    }

    async function loadThemes() {
      try {
        const res = await fetch('/themes');
        const data = await res.json();
        THEMES = (data.themes || []).map(t => ({ value: t.id, label: t.label }));
        fillSelect(themeEl, THEMES, localStorage.getItem('pixelfx-theme') || data.default || 'classic');
        fillSelect(seqThemeEl, THEMES, themeEl.value || data.default || 'classic');
      } catch (err) {
        console.error('Failed to load themes:', err);
        THEMES = [{value:'classic', label:'Classic'}];
        fillSelect(themeEl, THEMES, 'classic');
        fillSelect(seqThemeEl, THEMES, 'classic');
      }
      themeEl.addEventListener('change', () => {
        localStorage.setItem('pixelfx-theme', themeEl.value);
        if (seqThemeEl && !seqThemeEl.dataset.touched) seqThemeEl.value = themeEl.value;
      });
      seqThemeEl.addEventListener('change', () => { seqThemeEl.dataset.touched = '1'; });
    }

    async function loadEffects() {
      try {
        const res = await fetch('/effects');
        const data = await res.json();
        EFFECTS = (data.effects || []).slice();
        controlsEl.innerHTML = '';
        const clearBtn = document.createElement('button');
        clearBtn.textContent = 'clear';
        clearBtn.onclick = () => runEffect('clear');
        controlsEl.appendChild(clearBtn);
        EFFECTS.forEach(name => {
          const btn = document.createElement('button');
          btn.textContent = name;
          btn.onclick = () => runEffect(name);
          controlsEl.appendChild(btn);
        });
        const options = EFFECTS.map(e => ({ value: e, label: e }));
        fillSelect(seqEffectEl, options, EFFECTS[0] || 'clear');
        fillSelect(document.getElementById('paramEffect'), options, EFFECTS[0] || 'clear');
        await loadEffectParams(document.getElementById('paramEffect').value);
      } catch (err) {
        statusEl.textContent = 'Failed to load effects: ' + err;
      }
    }

    async function loadEffectParams(name) {
      const fieldsEl = document.getElementById('paramFields');
      fieldsEl.innerHTML = '<span class="muted">Loading parameters...</span>';
      try {
        const res = await fetch(`/effect-params?effect=${encodeURIComponent(name || '')}`);
        const data = await res.json();
        effectParamCache = data.params || {};
        renderEffectParams();
      } catch (err) {
        effectParamCache = {};
        fieldsEl.innerHTML = '<span class="muted">No editable parameters for this effect.</span>';
      }
    }

    function paramInputId(name) { return 'param-' + name.replace(/[^A-Za-z0-9_-]/g, '_'); }

    function renderEffectParams() {
      const fieldsEl = document.getElementById('paramFields');
      const effect = document.getElementById('paramEffect').value;
      const fields = (effectParamCache && effectParamCache.fields) || [];
      fieldsEl.innerHTML = '';
      if (!fields.length) {
        fieldsEl.innerHTML = '<span class="muted">No editable parameters for this effect.</span>';
        return;
      }
      fields.forEach(field => {
        const label = document.createElement('label');
        label.textContent = field.name.replace(/_/g, ' ');
        let input;
        if (field.kind === 'boolean') {
          input = document.createElement('input');
          input.type = 'checkbox';
          input.checked = !!field.default;
        } else {
          input = document.createElement('input');
          input.type = 'text';
          if (field.default === null || field.default === undefined) input.value = '';
          else if (Array.isArray(field.default) && field.default.every(v => !Array.isArray(v))) input.value = field.default.join(',');
          else if (Array.isArray(field.default)) input.value = JSON.stringify(field.default);
          else input.value = String(field.default);
        }
        input.id = paramInputId(field.name);
        input.dataset.param = field.name;
        input.dataset.kind = field.kind;
        label.appendChild(input);
        fieldsEl.appendChild(label);
      });
    }

    function collectEffectParams() {
      const fields = (effectParamCache && effectParamCache.fields) || [];
      const params = {};
      fields.forEach(field => {
        const input = document.getElementById(paramInputId(field.name));
        if (!input) return;
        const raw = input.dataset.kind === 'boolean' ? input.checked : input.value.trim();
        if (raw === '' || raw === null) return;
        if (field.kind === 'boolean') params[field.name] = !!raw;
        else if (field.kind === 'number') params[field.name] = Number(raw);
        else if (field.kind === 'color') {
          const trimmed = raw.trim();
          if (trimmed.startsWith('[')) {
            try { params[field.name] = JSON.parse(trimmed); }
            catch (err) { params[field.name] = trimmed; }
          } else {
            params[field.name] = trimmed;
          }
        }
        else params[field.name] = raw;
      });
      return params;
    }

    async function runConfiguredEffect() {
      const effect = document.getElementById('paramEffect').value;
      await runEffect(effect, collectEffectParams());
    }

    let dragIndex = null;

    let highlightIndex = null;

    function clearDropMarkers() {
      seqItemsBody.querySelectorAll('tr').forEach(r => r.classList.remove('drag-over-top', 'drag-over-bottom'));
    }

    function toggleStepKind() {
      const isSequence = seqKindEl.value === 'sequence';
      document.getElementById('seqEffectLabel').style.display = isSequence ? 'none' : 'inline-flex';
      document.getElementById('seqRefLabel').style.display = isSequence ? 'inline-flex' : 'none';
    }

    function sequenceLabel(id) {
      const found = savedSequencesCache.find(s => s.id === Number(id));
      return found ? found.name : `Sequence #${id}`;
    }

    function fillSequenceRefs() {
      const options = savedSequencesCache
        .filter(s => s.id !== currentSequenceId)
        .map(s => ({ value: String(s.id), label: s.name }));
      const previous = seqRefEl.value;
      fillSelect(seqRefEl, options, previous);
    }

    let warningTimer = null;
    function clearSequenceWarning() {
      if (warningTimer) { clearTimeout(warningTimer); warningTimer = null; }
      seqWarningEl.style.display = 'none';
      seqWarningEl.textContent = '';
    }

    function showSequenceWarning(message) {
      if (warningTimer) clearTimeout(warningTimer);
      seqWarningEl.textContent = '⚠ ' + message;
      seqWarningEl.style.display = 'block';
      warningTimer = setTimeout(clearSequenceWarning, 8000);
    }

    function sequenceLoopsForever(seqId, seen) {
      const id = Number(seqId);
      if (!id) return false;
      if (!seen) seen = new Set();
      if (seen.has(id)) return false;
      seen.add(id);
      const seq = savedSequencesCache.find(s => s.id === id);
      if (!seq) return false;
      if (Number(seq.repeat_count) === 0) return true;
      return (seq.items || []).some(it =>
        (it.kind || 'effect') === 'sequence' && sequenceLoopsForever(it.sequence_id, seen)
      );
    }

    function renderSequenceItems() {
      if (!sequenceItems.length) {
        seqItemsBody.innerHTML = '<tr><td colspan="6" class="muted">No steps yet. Add effects to build a sequence.</td></tr>';
        return;
      }
      seqItemsBody.innerHTML = '';
      sequenceItems.forEach((item, idx) => {
        const tr = document.createElement('tr');
        tr.className = 'draggable';
        tr.draggable = true;

        const isSequenceStep = (item.kind || 'effect') === 'sequence';

        const effectTd = document.createElement('td');
        if (isSequenceStep) {
          const refSel = document.createElement('select');
          const options = savedSequencesCache.map(s => ({ value: String(s.id), label: `Sequence: ${s.name}` }));
          fillSelect(refSel, options, String(item.sequence_id));
          refSel.onchange = () => { item.sequence_id = parseInt(refSel.value, 10); };
          effectTd.appendChild(refSel);
        } else {
          const effectSel = document.createElement('select');
          fillSelect(effectSel, EFFECTS.map(e => ({ value: e, label: e })), item.effect);
          effectSel.onchange = () => { item.effect = effectSel.value; };
          effectTd.appendChild(effectSel);
        }

        const themeTd = document.createElement('td');
        if (isSequenceStep) {
          const note = document.createElement('span');
          note.className = 'muted';
          note.textContent = 'uses saved themes';
          note.title = 'This step runs the saved sequence with its own themes';
          themeTd.appendChild(note);
        } else {
          const themeSel = document.createElement('select');
          fillSelect(themeSel, THEMES, item.theme);
          themeSel.onchange = () => { item.theme = themeSel.value; };
          themeTd.appendChild(themeSel);
        }

        const cyclesTd = document.createElement('td');
        const cyclesInput = document.createElement('input');
        cyclesInput.type = 'number'; cyclesInput.min = '1'; cyclesInput.max = '100'; cyclesInput.value = item.cycles || 1;
        cyclesInput.onchange = () => { item.cycles = Math.max(1, Math.min(100, parseInt(cyclesInput.value || '1', 10))); cyclesInput.value = item.cycles; };
        cyclesTd.appendChild(cyclesInput);

        const paramsTd = document.createElement('td');
        if (isSequenceStep) {
          paramsTd.textContent = 'uses saved parameters';
          paramsTd.className = 'muted';
        } else {
          const paramsInput = document.createElement('input');
          paramsInput.type = 'text';
          paramsInput.style.width = '100%';
          paramsInput.placeholder = 'e.g. {"duration_ms":500}';
          paramsInput.value = item.params ? JSON.stringify(item.params) : '';
          paramsInput.title = 'JSON overrides for this effect (same names as effect parameters)';
          paramsInput.onchange = () => {
            try {
              item.params = paramsInput.value.trim() ? JSON.parse(paramsInput.value) : {};
              paramsInput.style.borderColor = '';
            } catch (err) {
              item.params = {};
              paramsInput.style.borderColor = '#d66';
              statusEl.textContent = 'Invalid parameters JSON: ' + err.message;
            }
          };
          paramsTd.appendChild(paramsInput);
        }

        const orderTd = document.createElement('td');
        const handle = document.createElement('span');
        handle.className = 'drag-handle';
        handle.textContent = '☰';
        handle.title = 'Drag to reorder';
        orderTd.appendChild(handle);

        const actionsTd = document.createElement('td');
        actionsTd.className = 'actions';
        const copyBtn = document.createElement('button');
        copyBtn.className = 'small';
        copyBtn.textContent = 'Copy';
        copyBtn.onclick = () => {
          pushSequenceHistory();
          const source = sequenceItems[idx];
          sequenceItems.splice(idx + 1, 0, JSON.parse(JSON.stringify(source)));
          if (source.kind === 'sequence' && sequenceLoopsForever(source.sequence_id)) {
            showSequenceWarning(`The copied step "${sequenceLabel(source.sequence_id)}" loops forever. Later steps may never run.`);
          }
          highlightIndex = idx + 1;
          renderSequenceItems();
          highlightIndex = null;
        };
        const del = document.createElement('button'); del.className='small danger'; del.textContent='Remove'; del.onclick=() => { pushSequenceHistory(); sequenceItems.splice(idx,1); renderSequenceItems(); };
        actionsTd.append(copyBtn, del);

        if (idx === highlightIndex) tr.classList.add('just-created');

        tr.append(effectTd, themeTd, cyclesTd, paramsTd, orderTd, actionsTd);

        tr.addEventListener('dragstart', (e) => {
          dragIndex = idx;
          tr.classList.add('dragging');
          e.dataTransfer.effectAllowed = 'move';
          e.dataTransfer.setData('text/plain', String(idx));
        });
        tr.addEventListener('dragend', () => {
          dragIndex = null;
          tr.classList.remove('dragging');
          clearDropMarkers();
        });
        tr.addEventListener('dragover', (e) => {
          e.preventDefault();
          if (dragIndex === null || dragIndex === idx) return;
          const rect = tr.getBoundingClientRect();
          const before = e.clientY < rect.top + rect.height / 2;
          clearDropMarkers();
          tr.classList.add(before ? 'drag-over-top' : 'drag-over-bottom');
          e.dataTransfer.dropEffect = 'move';
        });
        tr.addEventListener('drop', (e) => {
          e.preventDefault();
          clearDropMarkers();
          if (dragIndex === null || dragIndex === idx) return;
          const rect = tr.getBoundingClientRect();
          const insertAt = e.clientY < rect.top + rect.height / 2 ? idx : idx + 1;
          pushSequenceHistory();
          const moved = sequenceItems[dragIndex];
          sequenceItems.splice(dragIndex, 1);
          const adjusted = insertAt > dragIndex ? insertAt - 1 : insertAt;
          sequenceItems.splice(adjusted, 0, moved);
          dragIndex = null;
          renderSequenceItems();
        });

        seqItemsBody.appendChild(tr);
      });
    }

    function addSequenceItem() {
      pushSequenceHistory();
      const cycles = Math.max(1, Math.min(100, parseInt(document.getElementById('seqCycles').value || '1', 10)));
      if (seqKindEl.value === 'sequence') {
        const ref = parseInt(seqRefEl.value, 10);
        if (!ref) { statusEl.textContent = 'Save another sequence before adding it as a step.'; return; }
        sequenceItems.push({ kind: 'sequence', sequence_id: ref, cycles });
        const saved = savedSequencesCache.find(s => s.id === ref);
        if (sequenceLoopsForever(ref)) {
          const label = saved ? saved.name : `Sequence #${ref}`;
          showSequenceWarning(`"${label}" loops forever. Once this step starts, later steps in this sequence may never run.`);
        } else {
          clearSequenceWarning();
        }
      } else {
        const effect = seqEffectEl.value || (EFFECTS[0] || 'clear');
        const theme = seqThemeEl.value || themeEl.value || 'classic';
        sequenceItems.push({ kind: 'effect', effect, theme, cycles, params: {} });
        clearSequenceWarning();
      }
      renderSequenceItems();
    }

    function getSequencePayload() {
      return {
        name: document.getElementById('seqName').value || 'Untitled sequence',
        repeat_count: Math.min(999, Math.max(0, parseInt(document.getElementById('seqRepeat').value || '0', 10) || 0)),
        items: sequenceItems.map(it => {
          const cycles = Math.min(100, Math.max(1, parseInt(it.cycles || 1, 10) || 1));
          if ((it.kind || 'effect') === 'sequence') {
            return { kind: 'sequence', sequence_id: parseInt(it.sequence_id, 10), cycles };
          }
          return { kind: 'effect', effect: it.effect, theme: it.theme, cycles, params: it.params || {} };
        }),
      };
    }

    function sequenceReferences(id, target, seen = new Set()) {
      const seqId = Number(id);
      if (seqId === Number(target)) return true;
      if (seen.has(seqId)) return false;
      seen.add(seqId);
      const seq = savedSequencesCache.find(s => s.id === seqId);
      if (!seq) return false;
      return (seq.items || []).some(it =>
        (it.kind || 'effect') === 'sequence' && sequenceReferences(it.sequence_id, target, seen)
      );
    }

    function validateSequencePayload(payload) {
      if (!payload.name || !payload.name.trim()) return 'Give the sequence a name.';
      if (!payload.items.length) return 'Add at least one step before saving or running.';
      if (!Number.isInteger(payload.repeat_count) || payload.repeat_count < 0 || payload.repeat_count > 999) {
        return 'Playlist loops must be between 0 and 999.';
      }
      for (let i = 0; i < payload.items.length; i++) {
        const item = payload.items[i];
        const step = i + 1;
        if (!Number.isInteger(item.cycles) || item.cycles < 1 || item.cycles > 100) {
          return `Step ${step}: cycles must be between 1 and 100.`;
        }
        if (item.kind === 'sequence') {
          if (!Number.isInteger(item.sequence_id) || item.sequence_id <= 0) {
            return `Step ${step}: choose a saved sequence.`;
          }
          if (currentSequenceId && item.sequence_id === currentSequenceId) {
            return `Step ${step}: a sequence cannot include itself.`;
          }
          if (!savedSequencesCache.some(s => s.id === item.sequence_id)) {
            return `Step ${step}: the referenced saved sequence no longer exists.`;
          }
          if (currentSequenceId && sequenceReferences(item.sequence_id, currentSequenceId)) {
            return `Step ${step}: this would create a circular sequence reference.`;
          }
        } else {
          if (!EFFECTS.includes(item.effect)) return `Step ${step}: unknown effect "${item.effect}".`;
          if (!THEMES.some(t => t.value === item.theme)) return `Step ${step}: unknown theme "${item.theme}".`;
          if (item.params && (typeof item.params !== 'object' || Array.isArray(item.params))) {
            return `Step ${step}: parameters must be a JSON object.`;
          }
        }
      }
      return null;
    }

    function setSequenceMeta(text) { seqMetaEl.textContent = text; }

    function sequenceSnapshot() {
      return {
        id: currentSequenceId,
        name: document.getElementById('seqName').value,
        repeat_count: document.getElementById('seqRepeat').value,
        items: JSON.parse(JSON.stringify(sequenceItems)),
      };
    }

    function pushSequenceHistory() {
      sequenceHistory.push(sequenceSnapshot());
      if (sequenceHistory.length > 30) sequenceHistory.shift();
    }

    function applySequenceSnapshot(snapshot) {
      currentSequenceId = snapshot.id;
      document.getElementById('seqName').value = snapshot.name;
      document.getElementById('seqRepeat').value = snapshot.repeat_count;
      sequenceItems = JSON.parse(JSON.stringify(snapshot.items || []));
      fillSequenceRefs();
      renderSequenceItems();
      setSequenceMeta(currentSequenceId ? `Editing saved sequence #${currentSequenceId}` : 'Unsaved sequence');
      const foreverRef = sequenceItems.find(it => it.kind === 'sequence' && sequenceLoopsForever(it.sequence_id));
      if (foreverRef) {
        showSequenceWarning(`This sequence contains "${sequenceLabel(foreverRef.sequence_id)}", which loops forever. Later steps may never run.`);
      } else {
        clearSequenceWarning();
      }
    }

    function undoSequenceChange() {
      if (!sequenceHistory.length) { statusEl.textContent = 'Nothing to undo.'; return; }
      applySequenceSnapshot(sequenceHistory.pop());
      statusEl.textContent = 'Undid last sequence edit.';
    }

    function loadSequenceIntoEditor(seq, record = true) {
      if (record) pushSequenceHistory();
      currentSequenceId = seq.id;
      document.getElementById('seqName').value = seq.name || '';
      document.getElementById('seqRepeat').value = seq.repeat_count ?? 0;
      sequenceItems = (seq.items || []).map(it => {
        if ((it.kind || 'effect') === 'sequence') {
          return { kind: 'sequence', sequence_id: it.sequence_id, cycles: it.cycles || 1 };
        }
        return { kind: 'effect', effect: it.effect, theme: it.theme || 'classic', cycles: it.cycles || 1, params: it.params || {} };
      });
      fillSequenceRefs();
      renderSequenceItems();
      setSequenceMeta(`Editing saved sequence #${seq.id}`);
      const foreverRef = sequenceItems.find(it => it.kind === 'sequence' && sequenceLoopsForever(it.sequence_id));
      if (foreverRef) {
        showSequenceWarning(`This sequence contains "${sequenceLabel(foreverRef.sequence_id)}", which loops forever. Later steps may never run.`);
      } else {
        clearSequenceWarning();
      }
    }

    function newSequence() {
      pushSequenceHistory();
      currentSequenceId = null;
      document.getElementById('seqName').value = 'New sequence';
      document.getElementById('seqRepeat').value = 0;
      sequenceItems = [];
      clearSequenceWarning();
      fillSequenceRefs();
      renderSequenceItems();
      setSequenceMeta('Unsaved sequence');
    }

    async function saveSequence() {
      const payload = getSequencePayload();
      const validationError = validateSequencePayload(payload);
      if (validationError) { statusEl.textContent = validationError; return; }
      try {
        const url = currentSequenceId ? `/sequences?id=${currentSequenceId}` : '/sequences';
        const method = currentSequenceId ? 'PUT' : 'POST';
        const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Save failed');
        loadSequenceIntoEditor(data.sequence, false);
        statusEl.textContent = `Saved sequence "${data.sequence.name}"`;
        await loadSavedSequences();
      } catch (err) {
        statusEl.textContent = 'Save error: ' + err.message;
      }
    }

    async function runGroup(groupId) {
      const group = savedGroupsCache.find(g => g.id === groupId);
      if (!group) { statusEl.textContent = 'Group not found.'; return; }
      if (!group.sequence_id) { statusEl.textContent = `Group "${group.name}" has no sequence assigned.`; return; }
      const n = parseInt(nEl.value || '100', 10);
      statusEl.textContent = `Running group "${group.name}"...`;
      try {
        const res = await fetch('/run-sequence', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ group_id: groupId, n }),
        });
        const data = await res.json();
        if (data.error && !data.started) statusEl.textContent = 'Error: ' + data.error;
      } catch (err) {
        statusEl.textContent = 'Error: ' + err.message;
      }
    }

    async function runCurrentGroup() {
      if (!currentGroupId) { statusEl.textContent = 'Save the group first.'; return; }
      await runGroup(currentGroupId);
    }

    async function runSavedSequence(id) {
      const n = parseInt(nEl.value || '100', 10);
      statusEl.textContent = 'Running saved sequence preview...';
      try {
        const res = await fetch('/run-sequence', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id, n }),
        });
        const data = await res.json();
        if (data.error && !data.started) statusEl.textContent = 'Error: ' + data.error;
      } catch (err) {
        statusEl.textContent = 'Error: ' + err.message;
      }
    }

    async function deleteSavedSequence(id) {
      if (!confirm('Delete this sequence?')) return;
      try {
        const res = await fetch(`/sequences?id=${encodeURIComponent(id)}`, { method: 'DELETE' });
        const data = await res.json();
        if (data.error) throw new Error(data.error);
        if (currentSequenceId === id) newSequence();
        statusEl.textContent = 'Sequence deleted';
        await loadSavedSequences();
      } catch (err) {
        statusEl.textContent = 'Delete error: ' + err.message;
      }
    }

    function clearSavedDropMarkers() {
      savedSequencesEl.querySelectorAll('.saved-item').forEach(el => el.classList.remove('drag-over-top', 'drag-over-bottom'));
    }

    function renderSavedSequences() {
      savedSequencesEl.innerHTML = '';
      if (!savedSequencesCache.length) {
        savedSequencesEl.innerHTML = '<div class="muted">No saved sequences yet.</div>';
        return;
      }
      savedSequencesCache.forEach((seq, idx) => {
        const item = document.createElement('div');
        item.className = 'saved-item draggable';
        item.draggable = true;

        const handle = document.createElement('span');
        handle.className = 'drag-handle';
        handle.textContent = '☰';
        handle.title = 'Drag to reorder saved sequences';

        const left = document.createElement('div');
        const title = document.createElement('div');
        title.textContent = seq.name;
        const meta = document.createElement('div');
        meta.className = 'saved-meta';
        const loops = (seq.repeat_count && seq.repeat_count > 0) ? `${seq.repeat_count} loop(s)` : 'loops forever';
        const nestedCount = (seq.items || []).filter(it => (it.kind || 'effect') === 'sequence').length;
        const groups = savedGroupsCache.filter(g => g.sequence_id === seq.id).map(g => g.name);
        const groupText = groups.length ? ` • groups: ${groups.join(', ')}` : '';
        meta.textContent = `${seq.items.length} step(s)${nestedCount ? ` • ${nestedCount} nested` : ''} • ${loops}${groupText}`;
        left.append(handle, title, meta);

        const actions = document.createElement('div');
        actions.className = 'saved-actions';
        const runBtn = document.createElement('button'); runBtn.className='small primary'; runBtn.textContent='Run'; runBtn.onclick=() => runSavedSequence(seq.id);
        const loadBtn = document.createElement('button'); loadBtn.className='small'; loadBtn.textContent='Edit'; loadBtn.onclick=() => loadSequenceIntoEditor(seq);
        const dupBtn = document.createElement('button'); dupBtn.className='small'; dupBtn.textContent='Duplicate'; dupBtn.onclick=() => duplicateSavedSequence(seq);
        const delBtn = document.createElement('button'); delBtn.className='small danger'; delBtn.textContent='Delete'; delBtn.onclick=() => deleteSavedSequence(seq.id);
        actions.append(runBtn, loadBtn, dupBtn, delBtn);

        item.append(left, actions);

        item.addEventListener('dragstart', (e) => {
          savedDragIndex = idx;
          item.classList.add('dragging');
          e.dataTransfer.effectAllowed = 'move';
          e.dataTransfer.setData('text/plain', String(idx));
        });
        item.addEventListener('dragend', () => {
          savedDragIndex = null;
          item.classList.remove('dragging');
          clearSavedDropMarkers();
        });
        item.addEventListener('dragover', (e) => {
          e.preventDefault();
          if (savedDragIndex === null || savedDragIndex === idx) return;
          const rect = item.getBoundingClientRect();
          clearSavedDropMarkers();
          item.classList.add(e.clientY < rect.top + rect.height / 2 ? 'drag-over-top' : 'drag-over-bottom');
          e.dataTransfer.dropEffect = 'move';
        });
        item.addEventListener('drop', (e) => {
          e.preventDefault();
          clearSavedDropMarkers();
          if (savedDragIndex === null || savedDragIndex === idx) return;
          const rect = item.getBoundingClientRect();
          const insertAt = e.clientY < rect.top + rect.height / 2 ? idx : idx + 1;
          const moved = savedSequencesCache[savedDragIndex];
          savedSequencesCache.splice(savedDragIndex, 1);
          savedSequencesCache.splice(insertAt > savedDragIndex ? insertAt - 1 : insertAt, 0, moved);
          savedDragIndex = null;
          persistSavedOrder();
          renderSavedSequences();
        });

        savedSequencesEl.appendChild(item);
      });
    }

    async function persistSavedOrder() {
      try {
        const res = await fetch('/sequences/reorder', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ids: savedSequencesCache.map(s => s.id) }),
        });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Reorder failed');
        savedSequencesCache = data.sequences || savedSequencesCache;
        renderSavedSequences();
        statusEl.textContent = 'Saved sequence order updated.';
      } catch (err) {
        statusEl.textContent = 'Reorder error: ' + err.message;
        await loadSavedSequences();
      }
    }

    async function duplicateSavedSequence(seq) {
      try {
        const payload = {
          name: `${seq.name} (copy)`,
          repeat_count: seq.repeat_count || 0,
          items: JSON.parse(JSON.stringify(seq.items || [])),
        };
        const res = await fetch('/sequences', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Duplicate failed');
        statusEl.textContent = `Duplicated sequence "${seq.name}".`;
        await loadSavedSequences();
      } catch (err) {
        statusEl.textContent = 'Duplicate error: ' + err.message;
      }
    }

    function exportSequences() {
      if (!savedSequencesCache.length) { statusEl.textContent = 'No saved sequences to export.'; return; }
      const payload = { version: 1, exported_at: new Date().toISOString(), sequences: savedSequencesCache };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'pixelfx-sequences.json';
      link.click();
      URL.revokeObjectURL(url);
      statusEl.textContent = `Exported ${savedSequencesCache.length} sequence(s).`;
    }

    async function importSequencesFile(input) {
      const file = input.files && input.files[0];
      if (!file) return;
      try {
        const parsed = JSON.parse(await file.text());
        const payload = Array.isArray(parsed) ? { sequences: parsed } : parsed;
        const res = await fetch('/sequences/import', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Import failed');
        statusEl.textContent = `Imported ${data.imported} sequence(s).`;
        await loadSavedSequences();
      } catch (err) {
        statusEl.textContent = 'Import error: ' + err.message;
      } finally {
        input.value = '';
      }
    }

    async function loadSavedSequences() {
      try {
        const res = await fetch('/sequences');
        const data = await res.json();
        savedSequencesCache = data.sequences || [];
        fillSequenceRefs();
        fillGroupSequenceSelect();
        renderSavedSequences();
        renderSavedGroups();
      } catch (err) {
        savedSequencesEl.innerHTML = '<div class="muted">Failed to load saved sequences.</div>';
      }
    }

    function renderGroupStripPicker() {
      const el = document.getElementById('grpStrips');
      el.innerHTML = '';
      if (!savedStripsCache.length) {
        el.innerHTML = '<span class="muted">No controllers configured yet.</span>';
        return;
      }
      const validIds = new Set(savedStripsCache.map(s => s.id));
      groupStripIds = new Set([...groupStripIds].filter(id => validIds.has(id)));
      savedStripsCache.forEach(strip => {
        const label = document.createElement('label');
        label.className = 'link-chip';
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.value = String(strip.id);
        cb.checked = groupStripIds.has(strip.id);
        cb.onchange = () => {
          if (cb.checked) groupStripIds.add(strip.id); else groupStripIds.delete(strip.id);
        };
        const owner = savedGroupsCache.find(g => (g.strip_ids || []).includes(strip.id));
        const ownerText = owner ? ` • in ${owner.name}` : '';
        label.append(cb, document.createTextNode(`${strip.name} (${strip.num_pixels}px)${ownerText}`));
        el.appendChild(label);
      });
    }

    function fillGroupSelect() {
      // Sequence editor no longer targets groups; groups own sequences.
    }

    function fillGroupSequenceSelect(selectedId) {
      const sel = document.getElementById('grpSequence');
      if (!sel) return;
      const current = selectedId !== undefined ? String(selectedId || '') : sel.value;
      sel.innerHTML = '<option value="">(no sequence)</option>';
      savedSequencesCache.forEach(seq => {
        const opt = document.createElement('option');
        opt.value = String(seq.id);
        opt.textContent = seq.name;
        sel.appendChild(opt);
      });
      sel.value = current;
      if (sel.value !== current) sel.value = '';
    }

    function renderSavedGroups() {
      const el = document.getElementById('savedGroups');
      el.innerHTML = '';
      if (!savedGroupsCache.length) {
        el.innerHTML = '<div class="muted">No groups yet. Create one to synchronize strips.</div>';
        return;
      }
      savedGroupsCache.forEach(group => {
        const item = document.createElement('div');
        item.className = 'saved-item';
        const left = document.createElement('div');
        const title = document.createElement('div');
        title.textContent = group.name;
        const meta = document.createElement('div');
        meta.className = 'saved-meta';
        const names = (group.strip_ids || []).map(id => (savedStripsCache.find(s => s.id === id) || {}).name || `#${id}`);
        const seq = savedSequencesCache.find(s => s.id === group.sequence_id);
        const seqText = seq ? ` • sequence: ${seq.name}` : ' • sequence: (none)';
        const hours = group.hours_enabled ? ` • hours ${group.hours_start}-${group.hours_end}` : '';
        const strips = names.length ? `Strips: ${names.join(', ')}` : 'No strips selected';
        meta.textContent = `${strips}${seqText}${hours}`;
        left.append(title, meta);
        const actions = document.createElement('div');
        actions.className = 'saved-actions';
        const runBtn = document.createElement('button'); runBtn.className='small primary'; runBtn.textContent='Run'; runBtn.onclick = () => runGroup(group.id);
        const editBtn = document.createElement('button'); editBtn.className='small'; editBtn.textContent='Edit';
        editBtn.onclick = () => loadGroupIntoEditor(group);
        const delBtn = document.createElement('button'); delBtn.className='small danger'; delBtn.textContent='Delete';
        delBtn.onclick = () => deleteGroup(group.id);
        actions.append(runBtn, editBtn, delBtn);
        item.append(left, actions);
        el.appendChild(item);
      });
    }

    function toggleGroupHoursInputs() {
      const enabled = document.getElementById('grpHoursEnabled').checked;
      document.getElementById('grpHoursStart').disabled = !enabled;
      document.getElementById('grpHoursEnd').disabled = !enabled;
    }

    function loadGroupIntoEditor(group) {
      currentGroupId = group.id;
      document.getElementById('grpName').value = group.name || '';
      fillGroupSequenceSelect(group.sequence_id || '');
      document.getElementById('grpHoursEnabled').checked = !!group.hours_enabled;
      document.getElementById('grpHoursStart').value = group.hours_start || '00:00';
      document.getElementById('grpHoursEnd').value = group.hours_end || '23:59';
      toggleGroupHoursInputs();
      groupStripIds = new Set(group.strip_ids || []);
      renderGroupStripPicker();
      document.getElementById('grpMeta').textContent = `Editing group #${group.id}`;
    }

    function newGroup() {
      currentGroupId = null;
      document.getElementById('grpName').value = 'New group';
      fillGroupSequenceSelect('');
      document.getElementById('grpHoursEnabled').checked = false;
      document.getElementById('grpHoursStart').value = '00:00';
      document.getElementById('grpHoursEnd').value = '23:59';
      toggleGroupHoursInputs();
      groupStripIds = new Set();
      renderGroupStripPicker();
      document.getElementById('grpMeta').textContent = 'Unsaved group';
    }

    async function loadGroups() {
      try {
        const res = await fetch('/groups');
        const data = await res.json();
        savedGroupsCache = data.groups || [];
        fillGroupSelect();
        fillGroupSequenceSelect();
        renderSavedGroups();
        renderGroupStripPicker();
      } catch (err) {
        document.getElementById('savedGroups').innerHTML = '<div class="muted">Failed to load groups.</div>';
      }
    }

    async function saveGroup() {
      const seqRaw = document.getElementById('grpSequence').value;
      const payload = {
        name: document.getElementById('grpName').value || 'Untitled group',
        strip_ids: [...groupStripIds],
        sequence_id: seqRaw ? parseInt(seqRaw, 10) : null,
        hours_enabled: document.getElementById('grpHoursEnabled').checked,
        hours_start: document.getElementById('grpHoursStart').value || '00:00',
        hours_end: document.getElementById('grpHoursEnd').value || '23:59',
      };
      if (!payload.strip_ids.length) { statusEl.textContent = 'Select at least one strip for the group.'; return; }
      try {
        const url = currentGroupId ? `/groups?id=${currentGroupId}` : '/groups';
        const method = currentGroupId ? 'PUT' : 'POST';
        const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Save failed');
        currentGroupId = data.group.id;
        document.getElementById('grpMeta').textContent = `Editing group #${data.group.id}`;
        statusEl.textContent = `Saved group "${data.group.name}"`;
        await loadGroups();
        await loadSavedSequences();
      } catch (err) {
        statusEl.textContent = 'Group save error: ' + err.message;
      }
    }

    async function deleteGroup(id) {
      if (!confirm('Delete this group? Sequences using it will fall back to the active strip.')) return;
      try {
        const res = await fetch(`/groups?id=${encodeURIComponent(id)}`, { method: 'DELETE' });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Delete failed');
        if (currentGroupId === id) newGroup();
        statusEl.textContent = 'Group deleted';
        await loadGroups();
        await loadSavedSequences();
      } catch (err) {
        statusEl.textContent = 'Group delete error: ' + err.message;
      }
    }

    function getStripPayload() {
      return {
        name: document.getElementById('cfgName').value || 'Untitled strip',
        pin: document.getElementById('cfgPin').value,
        num_pixels: Math.max(1, Math.min(300, parseInt(document.getElementById('cfgPixels').value || '100', 10))),
        pixel_order: document.getElementById('cfgOrder').value,
        chipset: document.getElementById('cfgChipset').value,
        frequency: Math.max(1, parseInt(document.getElementById('cfgFrequency').value || '800000', 10)),
        dma: Math.max(0, Math.min(15, parseInt(document.getElementById('cfgDma').value || '10', 10))),
        invert: document.getElementById('cfgInvert').checked,
        is_active: document.getElementById('cfgActive').checked,
        hardware_enabled: document.getElementById('cfgHardwareEnabled').checked,
        hardware_backend: document.getElementById('cfgHardwareBackend').value,
      };
    }

    function loadStripIntoEditor(strip) {
      currentStripId = strip.id;
      document.getElementById('cfgName').value = strip.name || '';
      document.getElementById('cfgPin').value = strip.pin || 'D18';
      document.getElementById('cfgPixels').value = strip.num_pixels || 100;
      document.getElementById('cfgOrder').value = strip.pixel_order || 'GRB';
      document.getElementById('cfgChipset').value = strip.chipset || 'WS2812B';
      document.getElementById('cfgFrequency').value = strip.frequency || 800000;
      document.getElementById('cfgDma').value = strip.dma ?? 10;
      document.getElementById('cfgInvert').checked = !!strip.invert;
      document.getElementById('cfgActive').checked = !!strip.is_active;
      document.getElementById('cfgHardwareEnabled').checked = !!strip.hardware_enabled;
      document.getElementById('cfgHardwareBackend').value = strip.hardware_backend || 'auto';
      cfgMetaEl.textContent = `Editing saved strip #${strip.id}`;
    }

    function newStrip() {
      currentStripId = null;
      document.getElementById('cfgName').value = 'Main strip';
      document.getElementById('cfgPin').value = 'D18';
      document.getElementById('cfgPixels').value = '100';
      document.getElementById('cfgOrder').value = 'GRB';
      document.getElementById('cfgChipset').value = 'WS2812B';
      document.getElementById('cfgFrequency').value = '800000';
      document.getElementById('cfgDma').value = '10';
      document.getElementById('cfgInvert').checked = false;
      document.getElementById('cfgActive').checked = false;
      document.getElementById('cfgHardwareEnabled').checked = false;
      document.getElementById('cfgHardwareBackend').value = 'auto';
      cfgMetaEl.textContent = 'Unsaved strip';
    }

    function applyActiveStripToSimulator(strip) {
      if (!strip) return;
      const pixels = Math.max(1, Math.min(300, parseInt(strip.num_pixels || '100', 10)));
      nEl.value = pixels;
      render(emptyFrame(pixels));
    }

    async function saveStrip() {
      const payload = getStripPayload();
      try {
        const url = currentStripId ? `/strips?id=${currentStripId}` : '/strips';
        const method = currentStripId ? 'PUT' : 'POST';
        const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Save failed');
        loadStripIntoEditor(data.strip);
        statusEl.textContent = `Saved strip "${data.strip.name}"`;
        if (data.strip.is_active) applyActiveStripToSimulator(data.strip);
        await loadStrips();
      } catch (err) {
        statusEl.textContent = 'Strip save error: ' + err.message;
      }
    }

    async function setActiveStrip(id) {
      try {
        const res = await fetch(`/strips/active?id=${encodeURIComponent(id)}`, { method: 'POST' });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Set active failed');
        statusEl.textContent = `Active strip: "${data.strip.name}"`;
        applyActiveStripToSimulator(data.strip);
        await loadStrips();
      } catch (err) {
        statusEl.textContent = 'Set active error: ' + err.message;
      }
    }

    async function testHardware() {
      const payload = currentStripId ? { id: currentStripId } : {};
      statusEl.textContent = 'Testing physical output...';
      try {
        const res = await fetch('/hardware/test', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Hardware test failed');
        statusEl.textContent = `Hardware test OK (${data.backend}) on ${data.strip} — ${data.pixels} pixels.`;
      } catch (err) {
        statusEl.textContent = 'Hardware test failed: ' + err.message;
      }
    }

    async function deleteStrip(id) {
      if (!confirm('Delete this strip configuration?')) return;
      try {
        const res = await fetch(`/strips?id=${encodeURIComponent(id)}`, { method: 'DELETE' });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Delete failed');
        if (currentStripId === id) newStrip();
        statusEl.textContent = 'Strip deleted';
        await loadStrips();
      } catch (err) {
        statusEl.textContent = 'Strip delete error: ' + err.message;
      }
    }

    async function loadStrips() {
      try {
        const res = await fetch('/strips');
        const data = await res.json();
        const strips = data.strips || [];
        savedStripsCache = strips;
        savedStripsEl.innerHTML = '';
        if (!strips.length) {
          savedStripsEl.innerHTML = '<div class="muted">No strip configurations yet.</div>';
          return;
        }
        strips.forEach(strip => {
          const item = document.createElement('div');
          item.className = 'saved-item';

          const left = document.createElement('div');
          const title = document.createElement('div');
          title.textContent = strip.name + (strip.is_active ? '  (active)' : '');
          const statusBadge = document.createElement('div');
          statusBadge.className = 'controller-status';
          statusBadge.dataset.stripId = strip.id;
          statusBadge.textContent = 'Idle';
          const meta = document.createElement('div');
          meta.className = 'saved-meta';
          const hardware = strip.hardware_enabled ? ` • hardware on (${strip.hardware_backend})` : '';
          meta.textContent = `${strip.pin} • ${strip.num_pixels} px • ${strip.pixel_order} • ${strip.chipset}${hardware}`;
          left.append(title, statusBadge, meta);

          const actions = document.createElement('div');
          actions.className = 'saved-actions';
          const editBtn = document.createElement('button');
          editBtn.className = 'small'; editBtn.textContent = 'Edit';
          editBtn.onclick = () => loadStripIntoEditor(strip);
          const activeBtn = document.createElement('button');
          activeBtn.className = 'small primary'; activeBtn.textContent = 'Set active';
          activeBtn.disabled = !!strip.is_active;
          activeBtn.onclick = () => setActiveStrip(strip.id);
          const delBtn = document.createElement('button');
          delBtn.className = 'small danger'; delBtn.textContent = 'Delete';
          delBtn.onclick = () => deleteStrip(strip.id);
          actions.append(editBtn, activeBtn, delBtn);

          item.append(left, actions);
          savedStripsEl.appendChild(item);
        });
        if (data.active) applyActiveStripToSimulator(data.active);
        renderGroupStripPicker();
        renderSavedGroups();
        fillGroupSelect();
        renderSavedSequences();
        refreshControllerStatus();
      } catch (err) {
        savedStripsEl.innerHTML = '<div class="muted">Failed to load strip configurations.</div>';
      }
    }

    async function refreshControllerStatus() {
      try {
        const res = await fetch('/controllers/status');
        const data = await res.json();
        (data.controllers || []).forEach(info => {
          document.querySelectorAll(`.controller-status[data-strip-id="${info.id}"]`).forEach(el => {
            el.textContent = info.running ? `Running (${info.source})` : (info.hours_open ? 'Idle' : 'Outside hours');
            el.className = 'controller-status' + (info.running ? ' running' : (info.hours_open ? '' : ' closed'));
          });
        });
      } catch (err) {
        // Status polling is best-effort; the strip list still works without it.
      }
    }
    setInterval(refreshControllerStatus, 2000);

    async function init() {
      const requestedTab = new URLSearchParams(location.search).get('tab');
      if (requestedTab) showTab(requestedTab);
      await loadThemes();
      await loadEffects();
      toggleStepKind();
      renderSequenceItems();
      await loadStrips();
      await loadGroups();
      await loadSavedSequences();
      toggleGroupHoursInputs();
    }

    init();
  </script>
</body>
</html>
"""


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
}

# Extra demo variants (not 1:1 function names) can be added here if desired.
EXTRA_DEMOS: dict[str, dict] = {}


THEMES: dict[str, dict] = {
    "classic": {
        "label": "Classic",
        "primary": colors.CYAN,
        "secondary": colors.RED,
        "tertiary": colors.GREEN,
        "accent": colors.GOLD,
        "neutral": colors.WHITE,
        "palette": [colors.RED, colors.GREEN, colors.BLUE],
        "palette_alt": [colors.RED, colors.ORANGE, colors.YELLOW, colors.GREEN, colors.BLUE, colors.PURPLE],
        "gradient": (colors.RED, colors.BLUE),
        "gradient2": (colors.RED, colors.GREEN),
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
        "gradient": (colors.RED, colors.GREEN),
        "gradient2": (colors.GREEN, colors.RED),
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
        "gradient": (colors.ORANGE, colors.PURPLE),
        "gradient2": (colors.PURPLE, (50, 255, 50)),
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
        "gradient": (colors.BLUE, colors.CYAN),
        "gradient2": (colors.TEAL, colors.TURQUOISE),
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
        "gradient": (colors.RED, colors.YELLOW),
        "gradient2": (colors.ORANGE, colors.RED),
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
        "gradient": ((255, 179, 186), (186, 225, 255)),
        "gradient2": ((186, 255, 201), (219, 186, 255)),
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
        "gradient": (colors.RED, colors.BLUE),
        "gradient2": (colors.BLUE, colors.RED),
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
        "gradient": (colors.INDIGO, colors.CYAN),
        "gradient2": (colors.BLUE, colors.TURQUOISE),
    },
}
DEFAULT_THEME = "classic"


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


def apply_theme_to_spec(spec: dict, theme_name: str, fn=None) -> dict:
    """Return a copy of a demo spec with colors remapped for the theme."""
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
        if isinstance(value, str):
            raw = value.strip().lstrip("#")
            if re.fullmatch(r"[0-9a-fA-F]{6}", raw):
                return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
            if re.fullmatch(r"\d{1,3}(,\s*\d{1,3}){2}", raw):
                return tuple(max(0, min(255, int(part))) for part in raw.split(","))
        if isinstance(value, (list, tuple)) and len(value) >= 3:
            try:
                return tuple(max(0, min(255, int(v))) for v in value[:3])
            except (TypeError, ValueError):
                return value
        return value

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


_DEFAULT_DB = Path(__file__).resolve().parent.parent / "db" / "lights.db"
DB_PATH = Path(os.environ.get("PIXELFX_DB", str(_DEFAULT_DB)))

STRIP_DEFAULTS: dict = {
    "name": "Main strip",
    "pin": "D18",
    "num_pixels": 100,
    "pixel_order": "GRB",
    "chipset": "WS2812B",
    "frequency": 800000,
    "dma": 10,
    "invert": False,
    "is_active": False,
    "hardware_enabled": False,
    "hardware_backend": "auto",
}
GROUP_DEFAULTS: dict = {
    "name": "New group",
    "hours_enabled": False,
    "hours_start": "00:00",
    "hours_end": "23:59",
}
GROUP_COLUMNS = "id, name, sequence_id, hours_enabled, hours_start, hours_end, created_at, updated_at"
STRIP_COLUMNS = (
    "id, name, pin, num_pixels, pixel_order, chipset, frequency, dma, invert, is_active, "
    "hardware_enabled, hardware_backend, created_at, updated_at"
)
VALID_PIXEL_ORDERS = {"RGB", "GRB", "BGR", "BRG", "RGBW", "GRBW"}
VALID_CHIPSETS = {"WS2812B", "WS2811", "SK6812", "NEOPIXEL"}
VALID_HARDWARE_BACKENDS = {"auto", "neopixel", "rpi_ws281x"}


def _db_connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _db_connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sequences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                repeat_count INTEGER NOT NULL DEFAULT 0,
                items_json TEXT NOT NULL DEFAULT '[]',
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS strips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                pin TEXT NOT NULL,
                num_pixels INTEGER NOT NULL,
                pixel_order TEXT NOT NULL,
                chipset TEXT NOT NULL,
                frequency INTEGER NOT NULL,
                dma INTEGER NOT NULL,
                invert INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 0,
                hardware_enabled INTEGER NOT NULL DEFAULT 0,
                hardware_backend TEXT NOT NULL DEFAULT 'auto',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS strip_sequences (
                strip_id INTEGER NOT NULL,
                sequence_id INTEGER NOT NULL,
                PRIMARY KEY (strip_id, sequence_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sequence_strips (
                sequence_id INTEGER NOT NULL,
                strip_id INTEGER NOT NULL,
                PRIMARY KEY (sequence_id, strip_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS strip_links (
                strip_id INTEGER NOT NULL,
                linked_strip_id INTEGER NOT NULL,
                PRIMARY KEY (strip_id, linked_strip_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                sequence_id INTEGER,
                hours_enabled INTEGER NOT NULL DEFAULT 0,
                hours_start TEXT NOT NULL DEFAULT '00:00',
                hours_end TEXT NOT NULL DEFAULT '23:59',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS group_strips (
                group_id INTEGER NOT NULL,
                strip_id INTEGER NOT NULL,
                PRIMARY KEY (group_id, strip_id)
            )
            """
        )
        # Older databases included a brightness column; effects now own brightness.
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(strips)").fetchall()}
        if "brightness" in columns:
            conn.execute("ALTER TABLE strips RENAME TO strips_old")
            conn.execute(
                """
                CREATE TABLE strips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    pin TEXT NOT NULL,
                    num_pixels INTEGER NOT NULL,
                    pixel_order TEXT NOT NULL,
                    chipset TEXT NOT NULL,
                    frequency INTEGER NOT NULL,
                    dma INTEGER NOT NULL,
                    invert INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 0,
                    hardware_enabled INTEGER NOT NULL DEFAULT 0,
                    hardware_backend TEXT NOT NULL DEFAULT 'auto',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO strips (id, name, pin, num_pixels, pixel_order, chipset, frequency, dma, invert, is_active, created_at, updated_at) "
                "SELECT id, name, pin, num_pixels, pixel_order, chipset, frequency, dma, invert, is_active, created_at, updated_at FROM strips_old"
            )
            conn.execute("DROP TABLE strips_old")
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(strips)").fetchall()}

        if "hardware_enabled" not in columns:
            conn.execute("ALTER TABLE strips ADD COLUMN hardware_enabled INTEGER NOT NULL DEFAULT 0")
        if "hardware_backend" not in columns:
            conn.execute("ALTER TABLE strips ADD COLUMN hardware_backend TEXT NOT NULL DEFAULT 'auto'")

        # Add group columns for databases created before groups owned sequences/hours.
        group_columns = {row["name"] for row in conn.execute("PRAGMA table_info(groups)").fetchall()}
        if "sequence_id" not in group_columns:
            conn.execute("ALTER TABLE groups ADD COLUMN sequence_id INTEGER")
        if "hours_enabled" not in group_columns:
            conn.execute("ALTER TABLE groups ADD COLUMN hours_enabled INTEGER NOT NULL DEFAULT 0")
        if "hours_start" not in group_columns:
            conn.execute("ALTER TABLE groups ADD COLUMN hours_start TEXT NOT NULL DEFAULT '00:00'")
        if "hours_end" not in group_columns:
            conn.execute("ALTER TABLE groups ADD COLUMN hours_end TEXT NOT NULL DEFAULT '23:59'")

        # Move legacy sequence.group_id attachments to the group they targeted.
        if "group_id" in {row["name"] for row in conn.execute("PRAGMA table_info(sequences)").fetchall()}:
            for row in conn.execute(
                "SELECT id, group_id FROM sequences WHERE group_id IS NOT NULL ORDER BY id"
            ).fetchall():
                conn.execute(
                    "UPDATE groups SET sequence_id = ? WHERE id = ? AND sequence_id IS NULL",
                    (int(row["id"]), int(row["group_id"])),
                )
            conn.execute("UPDATE sequences SET group_id = NULL")

        # A strip may belong to only one group. Keep the oldest membership when
        # migrating databases created before that rule was enforced.
        seen_strips = set()
        for row in conn.execute("SELECT rowid, strip_id FROM group_strips ORDER BY strip_id, group_id").fetchall():
            strip_id = int(row["strip_id"])
            if strip_id in seen_strips:
                conn.execute("DELETE FROM group_strips WHERE rowid = ?", (row["rowid"],))
            else:
                seen_strips.add(strip_id)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_group_strips_strip ON group_strips(strip_id)")

        # Add explicit saved-sequence ordering for databases created before reordering existed.
        seq_columns = {row["name"] for row in conn.execute("PRAGMA table_info(sequences)").fetchall()}
        if "sort_order" not in seq_columns:
            conn.execute("ALTER TABLE sequences ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
            rows = conn.execute("SELECT id FROM sequences ORDER BY updated_at DESC, id DESC").fetchall()
            for position, row in enumerate(rows):
                conn.execute("UPDATE sequences SET sort_order = ? WHERE id = ?", (position, int(row["id"])))
        if "group_id" not in seq_columns:
            conn.execute("ALTER TABLE sequences ADD COLUMN group_id INTEGER")
        conn.commit()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _linked_sequence_ids(conn: sqlite3.Connection, strip_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT sequence_id FROM strip_sequences WHERE strip_id = ? ORDER BY sequence_id",
        (strip_id,),
    ).fetchall()
    return [int(row["sequence_id"]) for row in rows]


def _normalize_linked_sequence_ids(conn: sqlite3.Connection, value) -> list[int]:
    if not isinstance(value, (list, tuple, set)):
        return []
    result = []
    for item in value:
        try:
            seq_id = int(item)
        except (TypeError, ValueError):
            continue
        if seq_id <= 0 or seq_id in result:
            continue
        exists = conn.execute("SELECT 1 FROM sequences WHERE id = ?", (seq_id,)).fetchone()
        if exists:
            result.append(seq_id)
    return result


def _sync_strip_sequences(conn: sqlite3.Connection, strip_id: int, sequence_ids: list[int]) -> None:
    conn.execute("DELETE FROM strip_sequences WHERE strip_id = ?", (strip_id,))
    conn.executemany(
        "INSERT INTO strip_sequences (strip_id, sequence_id) VALUES (?, ?)",
        [(strip_id, seq_id) for seq_id in sequence_ids],
    )


def _linked_strip_ids(conn: sqlite3.Connection, strip_id: int) -> list[int]:
    rows = conn.execute(
        """
        SELECT linked_strip_id AS other_id FROM strip_links WHERE strip_id = ?
        UNION
        SELECT strip_id AS other_id FROM strip_links WHERE linked_strip_id = ?
        ORDER BY other_id
        """,
        (strip_id, strip_id),
    ).fetchall()
    return [int(row["other_id"]) for row in rows if int(row["other_id"]) != strip_id]


def _normalize_linked_strip_ids(conn: sqlite3.Connection, strip_id: int | None, value) -> list[int]:
    if not isinstance(value, (list, tuple, set)):
        return []
    result = []
    for item in value:
        try:
            other_id = int(item)
        except (TypeError, ValueError):
            continue
        if other_id <= 0 or other_id == strip_id or other_id in result:
            continue
        exists = conn.execute("SELECT 1 FROM strips WHERE id = ?", (other_id,)).fetchone()
        if exists:
            result.append(other_id)
    return result


def _sync_strip_links(conn: sqlite3.Connection, strip_id: int, linked_strip_ids: list[int]) -> None:
    conn.execute("DELETE FROM strip_links WHERE strip_id = ? OR linked_strip_id = ?", (strip_id, strip_id))
    conn.executemany(
        "INSERT OR IGNORE INTO strip_links (strip_id, linked_strip_id) VALUES (?, ?)",
        [(strip_id, other_id) for other_id in linked_strip_ids],
    )


def linked_strip_group(strip_id: int) -> list[int]:
    """Return strip_id plus all directly/indirectly linked strips (stable order)."""
    with _db_connect() as conn:
        rows = conn.execute("SELECT strip_id, linked_strip_id FROM strip_links").fetchall()
    adjacency: dict[int, set[int]] = {}
    for row in rows:
        a, b = int(row["strip_id"]), int(row["linked_strip_id"])
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    if strip_id not in adjacency and strip_id > 0:
        return [strip_id]
    seen = set()
    ordered = []
    queue = [strip_id]
    while queue:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        ordered.append(current)
        for nxt in sorted(adjacency.get(current, set())):
            if nxt not in seen:
                queue.append(nxt)
    return ordered or [strip_id]


def _group_strip_ids(conn: sqlite3.Connection, group_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT strip_id FROM group_strips WHERE group_id = ? ORDER BY strip_id",
        (group_id,),
    ).fetchall()
    return [int(row["strip_id"]) for row in rows]


def _strip_group_id(conn: sqlite3.Connection, strip_id: int) -> int | None:
    row = conn.execute(
        "SELECT group_id FROM group_strips WHERE strip_id = ? LIMIT 1",
        (strip_id,),
    ).fetchone()
    return int(row["group_id"]) if row else None


def _normalize_group_strip_ids(conn: sqlite3.Connection, value) -> list[int]:
    if not isinstance(value, (list, tuple, set)):
        return []
    result = []
    for item in value:
        try:
            strip_id = int(item)
        except (TypeError, ValueError):
            continue
        if strip_id <= 0 or strip_id in result:
            continue
        exists = conn.execute("SELECT 1 FROM strips WHERE id = ?", (strip_id,)).fetchone()
        if exists:
            result.append(strip_id)
    return result


def _sync_group_strips(conn: sqlite3.Connection, group_id: int, strip_ids: list[int]) -> None:
    # Moving a strip into this group removes it from whichever group held it.
    if strip_ids:
        placeholders = ", ".join("?" for _ in strip_ids)
        conn.execute(
            f"DELETE FROM group_strips WHERE group_id != ? AND strip_id IN ({placeholders})",
            [group_id, *strip_ids],
        )
    conn.execute("DELETE FROM group_strips WHERE group_id = ?", (group_id,))
    conn.executemany(
        "INSERT INTO group_strips (group_id, strip_id) VALUES (?, ?)",
        [(group_id, strip_id) for strip_id in strip_ids],
    )


def _row_to_group(row: sqlite3.Row, conn: sqlite3.Connection | None = None) -> dict:
    owns_conn = conn is None
    if owns_conn:
        conn = _db_connect()
    try:
        strip_ids = _group_strip_ids(conn, int(row["id"]))
    finally:
        if owns_conn:
            conn.close()
    keys = row.keys()
    sequence_id = row["sequence_id"] if "sequence_id" in keys else None
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "sequence_id": int(sequence_id) if sequence_id not in (None, "") else None,
        "hours_enabled": bool(row["hours_enabled"]) if "hours_enabled" in keys else False,
        "hours_start": (row["hours_start"] if "hours_start" in keys else None) or GROUP_DEFAULTS["hours_start"],
        "hours_end": (row["hours_end"] if "hours_end" in keys else None) or GROUP_DEFAULTS["hours_end"],
        "strip_ids": strip_ids,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def normalize_group(data: dict, base: dict | None = None) -> dict:
    """Validate/coerce a group payload; hours belong to the group, not its strips."""
    src = dict(base or GROUP_DEFAULTS)
    src.update({k: v for k, v in (data or {}).items() if v is not None})
    name = str(src.get("name") or "").strip() or GROUP_DEFAULTS["name"]
    try:
        sequence_id = int(src.get("sequence_id")) if src.get("sequence_id") not in (None, "") else None
    except (TypeError, ValueError):
        sequence_id = None
    return {
        "name": name,
        "sequence_id": sequence_id,
        "hours_enabled": bool(src.get("hours_enabled")),
        "hours_start": _normalize_hhmm(src.get("hours_start"), GROUP_DEFAULTS["hours_start"]),
        "hours_end": _normalize_hhmm(src.get("hours_end"), GROUP_DEFAULTS["hours_end"]),
    }


def list_groups() -> list[dict]:
    with _db_connect() as conn:
        rows = conn.execute(f"SELECT {GROUP_COLUMNS} FROM groups ORDER BY name, id").fetchall()
        return [_row_to_group(row, conn) for row in rows]


def get_group(group_id: int) -> dict | None:
    with _db_connect() as conn:
        row = conn.execute(f"SELECT {GROUP_COLUMNS} FROM groups WHERE id = ?", (group_id,)).fetchone()
        return _row_to_group(row, conn) if row else None


def get_group_for_strip(strip_id: int) -> dict | None:
    """Return the single group containing a strip, if any."""
    with _db_connect() as conn:
        row = conn.execute(
            f"SELECT g.{', g.'.join(GROUP_COLUMNS.split(', '))} "
            "FROM groups g JOIN group_strips gs ON gs.group_id = g.id "
            "WHERE gs.strip_id = ? ORDER BY g.id LIMIT 1",
            (strip_id,),
        ).fetchone()
        return _row_to_group(row, conn) if row else None


def save_group(data: dict, group_id: int | None = None) -> dict:
    base = get_group(group_id) if group_id is not None else None
    group_cfg = normalize_group(data, base)
    now = _now_iso()
    with _db_connect() as conn:
        strip_ids = _normalize_group_strip_ids(conn, (data or {}).get("strip_ids"))
        if group_cfg["sequence_id"] is not None:
            exists = conn.execute("SELECT 1 FROM sequences WHERE id = ?", (group_cfg["sequence_id"],)).fetchone()
            if not exists:
                group_cfg["sequence_id"] = None
        if group_id is None:
            cur = conn.execute(
                "INSERT INTO groups (name, sequence_id, hours_enabled, hours_start, hours_end, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (group_cfg["name"], group_cfg["sequence_id"], int(group_cfg["hours_enabled"]),
                 group_cfg["hours_start"], group_cfg["hours_end"], now, now),
            )
            group_id = int(cur.lastrowid)
        else:
            conn.execute(
                "UPDATE groups SET name = ?, sequence_id = ?, hours_enabled = ?, hours_start = ?, hours_end = ?, updated_at = ? WHERE id = ?",
                (group_cfg["name"], group_cfg["sequence_id"], int(group_cfg["hours_enabled"]),
                 group_cfg["hours_start"], group_cfg["hours_end"], now, group_id),
            )
        _sync_group_strips(conn, int(group_id), strip_ids)
        conn.commit()
        row = conn.execute(f"SELECT {GROUP_COLUMNS} FROM groups WHERE id = ?", (int(group_id),)).fetchone()
        group = _row_to_group(row, conn) if row else None
    if group is None:
        raise RuntimeError("Failed to save group")
    return group


def delete_group(group_id: int) -> bool:
    with _db_connect() as conn:
        cur = conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
        conn.execute("DELETE FROM group_strips WHERE group_id = ?", (group_id,))
        conn.execute("UPDATE sequences SET group_id = NULL WHERE group_id = ?", (group_id,))
        conn.commit()
        return cur.rowcount > 0


def _row_to_sequence(row: sqlite3.Row, conn: sqlite3.Connection | None = None) -> dict:
    try:
        items = json.loads(row["items_json"] or "[]")
    except Exception:
        items = []
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "repeat_count": int(row["repeat_count"] or 0),
        "items": normalize_sequence_items(items),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _sequence_exists(seq_id: int) -> bool:
    with _db_connect() as conn:
        return conn.execute("SELECT 1 FROM sequences WHERE id = ?", (seq_id,)).fetchone() is not None


def _raw_sequence_items(seq_id: int, conn: sqlite3.Connection | None = None) -> list:
    owns_conn = conn is None
    if owns_conn:
        conn = _db_connect()
    try:
        row = conn.execute("SELECT items_json FROM sequences WHERE id = ?", (seq_id,)).fetchone()
    finally:
        if owns_conn:
            conn.close()
    if not row:
        return []
    try:
        items = json.loads(row["items_json"] or "[]")
        return items if isinstance(items, list) else []
    except Exception:
        return []


def _sequence_references_sequence(
    seq_id: int,
    target_id: int,
    seen: set | None = None,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """Return True if seq_id contains target_id anywhere in its nested steps."""
    if seq_id == target_id:
        return True
    if seen is None:
        seen = set()
    if seq_id in seen:
        return False
    seen.add(seq_id)
    for item in _raw_sequence_items(seq_id, conn):
        if not isinstance(item, dict):
            continue
        if str(item.get("kind") or "effect").strip().lower() != "sequence":
            continue
        try:
            ref = int(item.get("sequence_id"))
        except (TypeError, ValueError):
            continue
        if ref == target_id or _sequence_references_sequence(ref, target_id, seen, conn):
            return True
    return False


def normalize_sequence_items(items, valid_sequence_ids: set[int] | None = None) -> list[dict]:
    out = []
    if not isinstance(items, list):
        return out
    valid_effects = set(discover_effects()) | {"clear"}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            cycles = int(item.get("cycles", 1))
        except (TypeError, ValueError):
            cycles = 1
        cycles = max(1, min(100, cycles))

        kind = str(item.get("kind") or "effect").strip().lower()
        if kind == "sequence":
            try:
                ref = int(item.get("sequence_id"))
            except (TypeError, ValueError):
                continue
            if ref <= 0:
                continue
            if valid_sequence_ids is not None:
                if ref not in valid_sequence_ids:
                    continue
            elif not _sequence_exists(ref):
                continue
            out.append({"kind": "sequence", "sequence_id": ref, "cycles": cycles})
            continue

        if kind != "effect":
            continue
        effect = str(item.get("effect") or "").strip()
        if not effect or effect not in valid_effects:
            continue
        theme = str(item.get("theme") or DEFAULT_THEME)
        if theme not in THEMES:
            theme = DEFAULT_THEME
        params = coerce_effect_params(effect, item.get("params") or {}, theme)
        out.append({"kind": "effect", "effect": effect, "theme": theme, "cycles": cycles, "params": params})
    return out


def list_sequences() -> list[dict]:
    with _db_connect() as conn:
        rows = conn.execute(
            "SELECT id, name, repeat_count, items_json, created_at, updated_at FROM sequences ORDER BY sort_order, id"
        ).fetchall()
        return [_row_to_sequence(r, conn) for r in rows]


def get_sequence(seq_id: int) -> dict | None:
    with _db_connect() as conn:
        row = conn.execute(
            "SELECT id, name, repeat_count, items_json, created_at, updated_at FROM sequences WHERE id = ?",
            (seq_id,),
        ).fetchone()
        return _row_to_sequence(row, conn) if row else None


def save_sequence(data: dict, seq_id: int | None = None) -> dict:
    name = str(data.get("name") or "").strip() or "Untitled sequence"
    try:
        repeat_count = int(data.get("repeat_count", 0))
    except (TypeError, ValueError):
        repeat_count = 0
    repeat_count = max(0, repeat_count)
    items = normalize_sequence_items(data.get("items") or [])
    if seq_id is not None:
        for item in items:
            if item.get("kind") == "sequence":
                ref = item["sequence_id"]
                if ref == seq_id or _sequence_references_sequence(ref, seq_id):
                    raise ValueError(f"Sequence #{seq_id} cannot include itself, directly or indirectly")
    items_json = json.dumps(items)
    now = _now_iso()
    with _db_connect() as conn:
        if seq_id is None:
            next_order = int(conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM sequences"
            ).fetchone()[0])
            cur = conn.execute(
                "INSERT INTO sequences (name, repeat_count, items_json, sort_order, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (name, repeat_count, items_json, next_order, now, now),
            )
            seq_id = int(cur.lastrowid)
        else:
            conn.execute(
                "UPDATE sequences SET name = ?, repeat_count = ?, items_json = ?, updated_at = ? WHERE id = ?",
                (name, repeat_count, items_json, now, seq_id),
            )
        conn.commit()
        row = conn.execute(
            "SELECT id, name, repeat_count, items_json, created_at, updated_at FROM sequences WHERE id = ?",
            (int(seq_id),),
        ).fetchone()
        seq = _row_to_sequence(row, conn) if row else None
    if seq is None:
        raise RuntimeError("Failed to save sequence")
    return seq


def delete_sequence(seq_id: int) -> bool:
    with _db_connect() as conn:
        cur = conn.execute("DELETE FROM sequences WHERE id = ?", (seq_id,))
        conn.execute("DELETE FROM strip_sequences WHERE sequence_id = ?", (seq_id,))
        conn.execute("DELETE FROM sequence_strips WHERE sequence_id = ?", (seq_id,))
        conn.execute("UPDATE groups SET sequence_id = NULL WHERE sequence_id = ?", (seq_id,))
        conn.commit()
        return cur.rowcount > 0


def reorder_sequences(ids) -> list[dict]:
    """Persist the saved-sequence order supplied by the UI."""
    with _db_connect() as conn:
        valid = [int(row["id"]) for row in conn.execute(
            "SELECT id FROM sequences ORDER BY sort_order, id"
        ).fetchall()]
        requested = []
        for value in ids if isinstance(ids, (list, tuple)) else []:
            try:
                seq_id = int(value)
            except (TypeError, ValueError):
                continue
            if seq_id in valid and seq_id not in requested:
                requested.append(seq_id)
        ordered = requested + [seq_id for seq_id in valid if seq_id not in requested]
        for position, seq_id in enumerate(ordered):
            conn.execute("UPDATE sequences SET sort_order = ? WHERE id = ?", (position, seq_id))
        conn.commit()
    return list_sequences()


def import_sequences(data: dict) -> list[dict]:
    """Import exported sequences, remapping nested sequence IDs to the new copies."""
    entries = data.get("sequences") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("Expected a JSON object with a sequences list")

    cleaned = []
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        try:
            old_id = int(raw.get("id")) if raw.get("id") is not None else None
        except (TypeError, ValueError):
            old_id = None
        try:
            repeat_count = max(0, int(raw.get("repeat_count", 0)))
        except (TypeError, ValueError):
            repeat_count = 0
        items = raw.get("items") if isinstance(raw.get("items"), list) else []
        cleaned.append({
            "name": str(raw.get("name") or "").strip() or "Imported sequence",
            "repeat_count": repeat_count,
            "items": items,
            "old_id": old_id,
        })
    if not cleaned:
        raise ValueError("No valid sequences found in import")

    now = _now_iso()
    with _db_connect() as conn:
        existing_ids = {int(row["id"]) for row in conn.execute("SELECT id FROM sequences").fetchall()}
        next_order = int(conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM sequences"
        ).fetchone()[0])
        id_map: dict[int, int] = {}
        new_ids: list[int] = []
        for offset, entry in enumerate(cleaned):
            cur = conn.execute(
                "INSERT INTO sequences (name, repeat_count, items_json, sort_order, created_at, updated_at) "
                "VALUES (?, ?, '[]', ?, ?, ?)",
                (entry["name"], entry["repeat_count"], next_order + offset, now, now),
            )
            new_id = int(cur.lastrowid)
            new_ids.append(new_id)
            if entry["old_id"] is not None and entry["old_id"] not in id_map:
                id_map[entry["old_id"]] = new_id


        valid_ids = existing_ids | set(new_ids)
        for new_id, entry in zip(new_ids, cleaned):
            remapped = []
            for item in entry["items"]:
                if not isinstance(item, dict):
                    continue
                copied = dict(item)
                if str(copied.get("kind") or "effect").strip().lower() == "sequence":
                    try:
                        ref = int(copied.get("sequence_id"))
                    except (TypeError, ValueError):
                        continue
                    copied["sequence_id"] = id_map.get(ref, ref)
                remapped.append(copied)
            normalized = normalize_sequence_items(remapped, valid_ids)
            conn.execute(
                "UPDATE sequences SET items_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(normalized), now, new_id),
            )

        for seq_id in new_ids:
            for item in _raw_sequence_items(seq_id, conn):
                if not isinstance(item, dict) or str(item.get("kind") or "effect").strip().lower() != "sequence":
                    continue
                try:
                    ref = int(item.get("sequence_id"))
                except (TypeError, ValueError):
                    continue
                if ref == seq_id or _sequence_references_sequence(ref, seq_id, None, conn):
                    raise ValueError("Imported sequences contain a circular reference")
    imported = [get_sequence(seq_id) for seq_id in new_ids]
    return [seq for seq in imported if seq is not None]


def _row_to_strip(row: sqlite3.Row, conn: sqlite3.Connection | None = None) -> dict:
    owns_conn = conn is None
    if owns_conn:
        conn = _db_connect()
    try:
        linked_strip_ids = _linked_strip_ids(conn, int(row["id"]))
        group_id = _strip_group_id(conn, int(row["id"]))
    finally:
        if owns_conn:
            conn.close()
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "pin": row["pin"],
        "num_pixels": int(row["num_pixels"]),
        "pixel_order": row["pixel_order"],
        "chipset": row["chipset"],
        "frequency": int(row["frequency"]),
        "dma": int(row["dma"]),
        "invert": bool(row["invert"]),
        "is_active": bool(row["is_active"]),
        "hardware_enabled": bool(row["hardware_enabled"]),
        "hardware_backend": str(row["hardware_backend"] or "auto").lower(),
        "group_id": group_id,
        "linked_strip_ids": linked_strip_ids,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _normalize_hhmm(value, default: str) -> str:
    raw = str(value or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", raw)
    if not m:
        return default
    hour = int(m.group(1))
    minute = int(m.group(2))
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        return default
    return f"{hour:02d}:{minute:02d}"


def group_hours_active(cfg: dict, now: datetime | None = None) -> bool:
    """Return True when a group is within its operating window; ungrouped runs are unrestricted."""
    if not cfg or not cfg.get("hours_enabled"):
        return True

    def as_minutes(value):
        hour, minute = _normalize_hhmm(value, "00:00").split(":")
        return int(hour) * 60 + int(minute)

    start = as_minutes(cfg.get("hours_start"))
    end = as_minutes(cfg.get("hours_end"))
    current_dt = now or datetime.now()
    current = current_dt.hour * 60 + current_dt.minute
    if start <= end:
        return start <= current <= end
    # Overnight window, e.g. 22:00-06:00.
    return current >= start or current <= end


def clear_hardware_output(cfg: dict) -> None:
    """Best-effort clear of a physical strip when a controller goes off-hours."""
    if not cfg or not cfg.get("hardware_enabled"):
        return
    try:
        output = HardwareOutput(cfg)
        try:
            output.fill((0, 0, 0))
            output.show()
        finally:
            output.close()
    except Exception:
        pass


def normalize_strip(data: dict, base: dict | None = None) -> dict:
    """Validate/coerce a strip configuration payload."""
    src = dict(base or STRIP_DEFAULTS)
    src.update({k: v for k, v in (data or {}).items() if v is not None})

    def as_int(value, default, lo, hi):
        try:
            return max(lo, min(hi, int(value)))
        except (TypeError, ValueError):
            return default

    pin = str(src.get("pin") or STRIP_DEFAULTS["pin"])
    pixel_order = str(src.get("pixel_order") or STRIP_DEFAULTS["pixel_order"]).upper()
    if pixel_order not in VALID_PIXEL_ORDERS:
        pixel_order = STRIP_DEFAULTS["pixel_order"]
    chipset = str(src.get("chipset") or STRIP_DEFAULTS["chipset"]).upper()
    if chipset not in VALID_CHIPSETS:
        chipset = STRIP_DEFAULTS["chipset"]
    hardware_backend = str(src.get("hardware_backend") or STRIP_DEFAULTS["hardware_backend"]).lower()
    if hardware_backend not in VALID_HARDWARE_BACKENDS:
        hardware_backend = STRIP_DEFAULTS["hardware_backend"]

    return {
        "name": str(src.get("name") or STRIP_DEFAULTS["name"]).strip() or STRIP_DEFAULTS["name"],
        "pin": pin,
        "num_pixels": as_int(src.get("num_pixels"), STRIP_DEFAULTS["num_pixels"], 1, 300),
        "pixel_order": pixel_order,
        "chipset": chipset,
        "frequency": as_int(src.get("frequency"), STRIP_DEFAULTS["frequency"], 1, 10_000_000),
        "dma": as_int(src.get("dma"), STRIP_DEFAULTS["dma"], 0, 15),
        "invert": bool(src.get("invert")),
        "is_active": bool(src.get("is_active")),
        "hardware_enabled": bool(src.get("hardware_enabled")),
        "hardware_backend": hardware_backend,
    }


def list_strips() -> list[dict]:
    with _db_connect() as conn:
        rows = conn.execute(
            f"SELECT {STRIP_COLUMNS} FROM strips ORDER BY is_active DESC, updated_at DESC, id DESC"
        ).fetchall()
        return [_row_to_strip(r, conn) for r in rows]


def get_strip(strip_id: int) -> dict | None:
    with _db_connect() as conn:
        row = conn.execute(
            f"SELECT {STRIP_COLUMNS} FROM strips WHERE id = ?",
            (strip_id,),
        ).fetchone()
        return _row_to_strip(row, conn) if row else None


def get_active_strip() -> dict | None:
    with _db_connect() as conn:
        row = conn.execute(
            f"SELECT {STRIP_COLUMNS} FROM strips WHERE is_active = 1 ORDER BY updated_at DESC, id DESC LIMIT 1"
        ).fetchone()
        return _row_to_strip(row, conn) if row else None


def save_strip(data: dict, strip_id: int | None = None) -> dict:
    base = get_strip(strip_id) if strip_id is not None else None
    cfg = normalize_strip(data, base)
    now = _now_iso()
    with _db_connect() as conn:
        linked_strip_ids = _normalize_linked_strip_ids(conn, strip_id, (data or {}).get("linked_strip_ids"))
        if strip_id is None:
            has_active = conn.execute("SELECT 1 FROM strips WHERE is_active = 1 LIMIT 1").fetchone() is not None
            if cfg["is_active"] or not has_active:
                conn.execute("UPDATE strips SET is_active = 0")
                cfg["is_active"] = True
            cur = conn.execute(
                "INSERT INTO strips (name, pin, num_pixels, pixel_order, chipset, frequency, dma, invert, is_active, hardware_enabled, hardware_backend, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (cfg["name"], cfg["pin"], cfg["num_pixels"], cfg["pixel_order"], cfg["chipset"],
                 cfg["frequency"], cfg["dma"], int(cfg["invert"]), int(cfg["is_active"]),
                 int(cfg["hardware_enabled"]), cfg["hardware_backend"], now, now),
            )
            strip_id = int(cur.lastrowid)
        else:
            if cfg["is_active"]:
                conn.execute("UPDATE strips SET is_active = 0 WHERE id != ?", (strip_id,))
            conn.execute(
                "UPDATE strips SET name = ?, pin = ?, num_pixels = ?, pixel_order = ?, chipset = ?, frequency = ?, dma = ?, "
                "invert = ?, is_active = ?, hardware_enabled = ?, hardware_backend = ?, updated_at = ? WHERE id = ?",
                (cfg["name"], cfg["pin"], cfg["num_pixels"], cfg["pixel_order"], cfg["chipset"],
                 cfg["frequency"], cfg["dma"], int(cfg["invert"]), int(cfg["is_active"]),
                 int(cfg["hardware_enabled"]), cfg["hardware_backend"], now, strip_id),
            )
        _sync_strip_links(conn, int(strip_id), linked_strip_ids)
        conn.commit()
        row = conn.execute(
            f"SELECT {STRIP_COLUMNS} FROM strips WHERE id = ?",
            (strip_id,),
        ).fetchone()
        strip = _row_to_strip(row, conn) if row else None
    if strip is None:
        raise RuntimeError("Failed to save strip")
    return strip


def set_active_strip(strip_id: int) -> dict | None:
    with _db_connect() as conn:
        exists = conn.execute("SELECT 1 FROM strips WHERE id = ?", (strip_id,)).fetchone()
        if not exists:
            return None
        conn.execute("UPDATE strips SET is_active = 0")
        conn.execute("UPDATE strips SET is_active = 1, updated_at = ? WHERE id = ?", (_now_iso(), strip_id))
        conn.commit()
    return get_strip(strip_id)


def delete_strip(strip_id: int) -> bool:
    with _db_connect() as conn:
        was_active = conn.execute("SELECT is_active FROM strips WHERE id = ?", (strip_id,)).fetchone()
        cur = conn.execute("DELETE FROM strips WHERE id = ?", (strip_id,))
        conn.execute("DELETE FROM strip_sequences WHERE strip_id = ?", (strip_id,))
        conn.execute("DELETE FROM sequence_strips WHERE strip_id = ?", (strip_id,))
        conn.execute("DELETE FROM strip_links WHERE strip_id = ? OR linked_strip_id = ?", (strip_id, strip_id))
        conn.execute("DELETE FROM group_strips WHERE strip_id = ?", (strip_id,))
        if cur.rowcount and was_active and was_active["is_active"]:
            next_row = conn.execute("SELECT id FROM strips ORDER BY updated_at DESC, id DESC LIMIT 1").fetchone()
            if next_row:
                conn.execute("UPDATE strips SET is_active = 1 WHERE id = ?", (next_row["id"],))
        conn.commit()
        return cur.rowcount > 0


def run_effect(strip: WebStrip, name: str, theme_name: str = DEFAULT_THEME, params: dict | None = None) -> None:
    """Run a named demo effect on the strip, with optional user parameter overrides."""
    n = len(strip)
    theme = THEMES.get(theme_name, THEMES[DEFAULT_THEME])
    overrides = coerce_effect_params(name, params or {}, theme_name)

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
    if name in EXTRA_DEMOS:
        spec = EXTRA_DEMOS[name]
        fn = getattr(effects, spec["func"])
        spec = apply_theme_to_spec(spec, theme_name, fn)
        args = strip_positional_args(fn, list(spec.get("args", [])))
        kwargs = dict(spec.get("kwargs", {}))
        kwargs.update(overrides)
        fn(strip, *args, **kwargs)
        return

    fn = getattr(effects, name, None)
    if not callable(fn):
        effects.clear(strip)
        return

    base_spec = DEMO_OVERRIDES.get(name, {})
    spec = apply_theme_to_spec(base_spec, theme_name, fn)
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


def _neopixel_pin(name):
    """Resolve a configured pin name (D18/GPIO18/18) to a board pin object."""
    import board

    raw = str(name or "").strip()
    candidates = [raw.upper(), raw.lower()]
    digits = re.search(r"\d+", raw)
    if digits:
        candidates.extend([f"D{digits.group()}", f"GPIO{digits.group()}"])
    for candidate in candidates:
        pin = getattr(board, candidate, None)
        if pin is not None:
            return pin
    raise RuntimeError(f"Board pin {raw!r} is not available on this device")


def _make_neopixel_driver(cfg: dict):
    import neopixel

    order_names = {
        "RGB": "RGB", "GRB": "GRB", "BGR": "BGR", "BRG": "BRG",
        "RGBW": "RGBW", "GRBW": "GRBW",
    }
    order = getattr(neopixel, order_names.get(cfg["pixel_order"], "GRB"))
    return neopixel.NeoPixel(
        _neopixel_pin(cfg["pin"]),
        int(cfg["num_pixels"]),
        brightness=1.0,
        auto_write=False,
        pixel_order=order,
    )


def _make_ws281x_driver(cfg: dict):
    import rpi_ws281x

    digits = re.search(r"\d+", str(cfg["pin"] or ""))
    if not digits:
        raise RuntimeError("rpi_ws281x needs a numeric GPIO pin (for example D18)")
    chipset = str(cfg["chipset"] or "").upper()
    order = str(cfg["pixel_order"] or "").upper()
    type_candidates = []
    if chipset == "SK6812" and order in ("RGBW", "GRBW"):
        type_candidates.append(f"SK6812_STRIP_{order}")
    if order in ("RGB", "GRB", "BGR", "BRG", "RGBW", "GRBW"):
        type_candidates.append(f"WS2811_STRIP_{order}")
    type_candidates.append("WS2812_STRIP")
    strip_type = None
    for candidate in type_candidates:
        strip_type = getattr(rpi_ws281x, candidate, None)
        if strip_type is not None:
            break
    if strip_type is None:
        raise RuntimeError("Unsupported chipset/pixel-order combination for rpi_ws281x")

    strip = rpi_ws281x.PixelStrip(
        int(cfg["num_pixels"]), int(digits.group()), int(cfg["frequency"]),
        int(cfg["dma"]), bool(cfg["invert"]), 255, strip_type,
    )
    strip.begin()
    return strip


class HardwareOutput:
    """Adapter that mirrors a pixelfx strip onto physical LEDs."""

    def __init__(self, cfg: dict):
        self.cfg = dict(cfg)
        backend = str(self.cfg.get("hardware_backend") or "auto").lower()
        candidates = ["neopixel", "rpi_ws281x"] if backend == "auto" else [backend]
        errors = []
        self.driver = None
        self.backend = backend
        for candidate in candidates:
            try:
                if candidate == "neopixel":
                    driver = _make_neopixel_driver(self.cfg)
                elif candidate == "rpi_ws281x":
                    driver = _make_ws281x_driver(self.cfg)
                else:
                    raise RuntimeError(f"Unknown hardware backend {candidate!r}")
                self.driver = driver
                self.backend = candidate
                break
            except Exception as e:
                errors.append(f"{candidate}: {e}")
        if self.driver is None:
            raise RuntimeError("Hardware output unavailable (" + "; ".join(errors) + ")")
        self.n = len(self.driver)
        self._cache = [(0, 0, 0)] * self.n

    def __len__(self):
        return self.n

    def __getitem__(self, index):
        return self._cache[index]

    def __setitem__(self, index, value):
        color = colors.normalize_color(value)
        self._cache[index] = color
        self.driver[index] = color

    def fill(self, color):
        normalized = colors.normalize_color(color)
        self._cache = [normalized] * self.n
        self.driver.fill(normalized)

    def show(self):
        self.driver.show()

    def as_list(self):
        return list(self._cache)

    def close(self):
        cleanup = getattr(self.driver, "deinit", None) or getattr(self.driver, "cleanup", None)
        if callable(cleanup):
            try:
                cleanup()
            except Exception:
                pass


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


def test_hardware(strip_id: int | None = None) -> dict:
    """Briefly light the configured physical strip red/green/blue, then clear it."""
    cfg = get_strip(strip_id) if strip_id is not None else get_active_strip()
    if not cfg:
        raise ValueError("No controller/strip is configured")
    if not cfg.get("hardware_enabled"):
        raise ValueError("Hardware output is disabled for this controller")
    output = HardwareOutput(cfg)
    try:
        for color in ((255, 0, 0), (0, 255, 0), (0, 0, 255)):
            output.fill(color)
            output.show()
            time.sleep(0.25)
        output.fill((0, 0, 0))
        output.show()
    finally:
        output.close()
    return {
        "ok": True,
        "backend": getattr(output, "backend", "unknown"),
        "strip": cfg["name"],
        "pixels": output.n,
    }


class Simulator:
    def __init__(self):
        self.lock = threading.Lock()
        self.start_lock = threading.Lock()
        self.running = False
        self.status = "Idle"
        self.clients: list[queue.Queue] = []
        self.clients_lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.last_frame: list[tuple[int, int, int]] | None = None
        self.run_strip_id: int | None = None
        self.run_strip_ids: list[int] = []
        self.run_source: str = "manual"

    def broadcast(self, msg: dict) -> None:
        with self.clients_lock:
            dead = []
            for q in self.clients:
                try:
                    q.put_nowait(msg)
                except Exception:
                    dead.append(q)
            for q in dead:
                try:
                    self.clients.remove(q)
                except ValueError:
                    pass

    def broadcast_status(self, message: str) -> None:
        with self.lock:
            strip_id = self.run_strip_id
            source = self.run_source
        self.broadcast({
            "type": "status",
            "message": message,
            "strip_id": strip_id,
            "source": source,
        })

    def controller_status(self) -> list[dict]:
        with self.lock:
            running = self.running
            active_ids = set(self.run_strip_ids or ([] if self.run_strip_id is None else [self.run_strip_id]))
            source = self.run_source
            message = self.status
        groups_by_strip = {}
        for group in list_groups():
            for strip_id in group.get("strip_ids") or []:
                groups_by_strip[int(strip_id)] = group
        out = []
        for strip in list_strips():
            strip_id = int(strip["id"])
            is_running = running and strip_id in active_ids
            out.append({
                "id": strip_id,
                "name": strip["name"],
                "running": is_running,
                "source": source if is_running else None,
                "message": message if is_running else "Idle",
                "hours_open": group_hours_active(groups_by_strip.get(strip_id)),
            })
        return out

    def add_client(self) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self.clients_lock:
            self.clients.append(q)
        return q

    def remove_client(self, q: queue.Queue) -> None:
        with self.clients_lock:
            try:
                self.clients.remove(q)
            except ValueError:
                pass

    def _prepare_run(self, status: str):
        with self.start_lock:
            with self.lock:
                if self.running and self.thread is not None:
                    # interrupt current effect
                    self.stop_event.set()
                    t = self.thread
                else:
                    t = None
            if t is not None:
                t.join(timeout=2.0)

            with self.lock:
                self.stop_event = threading.Event()
                self.running = True
                self.status = status
                stop_event = self.stop_event

            self.broadcast_status(self.status)
            return stop_event

    def stop_current(self) -> None:
        with self.lock:
            self.stop_event.set()
            t = self.thread
            self.running = False
            self.status = "Stopped"
        if t is not None and t is not threading.current_thread():
            t.join(timeout=2.0)
        self.broadcast_status(self.status)

    def _make_strip(self, n: int, stop_event: threading.Event, cfg: dict | None = None, cfgs: list[dict] | None = None) -> WebStrip:
        configs = [c for c in (cfgs or ([cfg] if cfg else [])) if c]
        hardwares: list[HardwareOutput] = []
        for item in configs:
            if not item.get("hardware_enabled"):
                continue
            try:
                hardwares.append(HardwareOutput(item))
            except Exception as e:
                name = item.get("name") or f"strip {item.get('id')}"
                self.broadcast_status(f"Hardware output unavailable for {name}: {e}")

        primary = configs[0] if configs else None
        if primary and primary.get("num_pixels"):
            strip_n = max(1, min(300, int(primary["num_pixels"])))
        elif hardwares:
            strip_n = hardwares[0].n
        else:
            strip_n = n

        def publish(frame):
            if stop_event.is_set():
                raise StopEffect()
            self.broadcast({"type": "frame", "pixels": frame})

        if len(hardwares) == 1:
            strip = MirroredStrip(strip_n, publish=publish, should_stop=stop_event.is_set, hardware=hardwares[0])
        elif len(hardwares) > 1:
            strip = MultiMirroredStrip(strip_n, publish=publish, should_stop=stop_event.is_set, hardwares=hardwares)
        else:
            strip = WebStrip(strip_n, publish=publish, should_stop=stop_event.is_set)
        # Preserve previous strip state so effects like fade_out can act on current pixels
        if self.last_frame is not None and len(self.last_frame) == strip_n:
            for i, px in enumerate(self.last_frame):
                strip[i] = px
        return strip

    def start_effect(
        self,
        name: str,
        n: int,
        theme_name: str = DEFAULT_THEME,
        params: dict | None = None,
        strip_id: int | None = None,
        source: str = "manual",
    ) -> bool:
        theme_label = THEMES.get(theme_name, THEMES[DEFAULT_THEME])["label"]
        cfg = get_strip(strip_id) if strip_id is not None else get_active_strip()
        if cfg:
            group = get_group_for_strip(int(cfg["id"]))
            if not group_hours_active(group):
                self.status = (
                    f"Outside operating hours for group '{group['name']}' "
                    f"({group['hours_start']}-{group['hours_end']})"
                )
                self.broadcast_status(self.status)
                return False
        cfgs = [cfg] if cfg else []
        primary = cfg
        hardware_note = ""
        if primary and primary.get("num_pixels"):
            n = int(primary["num_pixels"])
        if primary:
            hardware_note = f" on {primary['name']}"
        with self.lock:
            self.run_strip_id = int(primary["id"]) if primary else None
            self.run_strip_ids = [int(primary["id"])] if primary else []
            self.run_source = source
        stop_event = self._prepare_run(f"Running {name} ({theme_label}){hardware_note}...")

        def worker():
            original_sleep = effects._sleep

            def interruptible_sleep(seconds):
                end = time.time() + max(0.0, float(seconds))
                while True:
                    if stop_event.is_set():
                        raise StopEffect()
                    remaining = end - time.time()
                    if remaining <= 0:
                        return
                    time.sleep(min(0.02, remaining))

            effects._sleep = interruptible_sleep
            try:
                strip = self._make_strip(n, stop_event, primary, cfgs)
                try:
                    run_effect(strip, name, theme_name=theme_name, params=params)
                finally:
                    self.last_frame = strip.as_list()
                    if isinstance(strip, (MirroredStrip, MultiMirroredStrip)):
                        strip.close_hardware()
                if not stop_event.is_set():
                    self.status = f"Done: {name} ({theme_label}){hardware_note}"
                    self.broadcast_status(self.status)
            except StopEffect:
                # interrupted by a new button press; new worker will update status
                pass
            except Exception as e:
                if not stop_event.is_set():
                    self.status = f"Error: {e}"
                    self.broadcast_status(self.status)
            finally:
                effects._sleep = original_sleep
                with self.lock:
                    # only clear running if this is still the active worker
                    if self.thread is threading.current_thread():
                        self.running = False
                        self.thread = None

        th = threading.Thread(target=worker, daemon=True)
        with self.lock:
            self.thread = th
        th.start()
        return True

    def _run_sequence_worker(self, name, items, repeat_count, n, primary, cfgs, hardware_note, stop_event):
        def worker():
            original_sleep = effects._sleep

            def interruptible_sleep(seconds):
                end = time.time() + max(0.0, float(seconds))
                while True:
                    if stop_event.is_set():
                        raise StopEffect()
                    remaining = end - time.time()
                    if remaining <= 0:
                        return
                    time.sleep(min(0.02, remaining))

            effects._sleep = interruptible_sleep
            max_depth = 8

            def run_sequence_body(seq, strip, prefix, depth):
                if depth > max_depth:
                    raise RuntimeError("Sequence nesting is too deep")
                seq_name = str(seq.get("name") or "Sequence")
                body_items = normalize_sequence_items(seq.get("items") or [])
                if not body_items:
                    return
                try:
                    body_repeat = max(0, int(seq.get("repeat_count", 0)))
                except (TypeError, ValueError):
                    body_repeat = 0

                loop = 0
                while True:
                    if stop_event.is_set():
                        raise StopEffect()
                    if body_repeat > 0 and loop >= body_repeat:
                        break
                    loop += 1
                    loop_label = f"loop {loop}/{body_repeat}" if body_repeat > 0 else f"loop {loop}"
                    for item in body_items:
                        if stop_event.is_set():
                            raise StopEffect()
                        cycles = max(1, int(item.get("cycles", 1)))
                        if item.get("kind") == "sequence":
                            ref = item["sequence_id"]
                            nested = get_sequence(ref)
                            if not nested:
                                self.status = f"{prefix}{seq_name}: missing saved sequence #{ref}"
                                self.broadcast_status(self.status)
                                continue
                            nested_name = str(nested.get("name") or f"Sequence #{ref}")
                            for c in range(1, cycles + 1):
                                if stop_event.is_set():
                                    raise StopEffect()
                                self.status = f"{prefix}{seq_name} -> {nested_name} [{c}/{cycles}, {loop_label}]"
                                self.broadcast_status(self.status)
                                run_sequence_body(nested, strip, f"{prefix}{seq_name} -> ", depth + 1)
                                self.last_frame = strip.as_list()
                        else:
                            effect_name = item["effect"]
                            theme_name = item.get("theme", DEFAULT_THEME)
                            theme_label = THEMES.get(theme_name, THEMES[DEFAULT_THEME])["label"]
                            for c in range(1, cycles + 1):
                                if stop_event.is_set():
                                    raise StopEffect()
                                self.status = f"{prefix}{seq_name}: {effect_name} ({theme_label}) [{c}/{cycles}, {loop_label}]"
                                self.broadcast_status(self.status)
                                run_effect(strip, effect_name, theme_name=theme_name, params=item.get("params"))
                                self.last_frame = strip.as_list()
                    if body_repeat == 0:
                        continue  # infinite
                    # finite: handled by while condition
                if depth == 0 and not stop_event.is_set():
                    self.status = f"Done sequence: {seq_name}{hardware_note}"
                    self.broadcast_status(self.status)

            try:
                strip = self._make_strip(n, stop_event, primary, cfgs)
                try:
                    run_sequence_body(
                        {"name": name, "items": items, "repeat_count": repeat_count},
                        strip, "", 0,
                    )
                finally:
                    if isinstance(strip, (MirroredStrip, MultiMirroredStrip)):
                        strip.close_hardware()
            except StopEffect:
                pass
            except Exception as e:
                if not stop_event.is_set():
                    self.status = f"Error: {e}"
                    self.broadcast_status(self.status)
            finally:
                effects._sleep = original_sleep
                with self.lock:
                    if self.thread is threading.current_thread():
                        self.running = False
                        self.thread = None

        th = threading.Thread(target=worker, daemon=True)
        with self.lock:
            self.thread = th
        th.start()
        return True

    def start_sequence_preview(self, sequence: dict, n: int, source: str = "preview") -> bool:
        """Run a saved sequence on the active strip for preview (no group ownership)."""
        name = str(sequence.get("name") or "Sequence")
        items = normalize_sequence_items(sequence.get("items") or [])
        try:
            repeat_count = int(sequence.get("repeat_count", 0))
        except (TypeError, ValueError):
            repeat_count = 0
        repeat_count = max(0, repeat_count)
        if not items:
            self.status = f"Sequence '{name}' has no effects"
            self.broadcast_status(self.status)
            return False

        cfg = get_active_strip()
        cfgs = [cfg] if cfg else []
        if cfg:
            group = get_group_for_strip(int(cfg["id"]))
            if not group_hours_active(group):
                self.status = (
                    f"Outside operating hours for group '{group['name']}' "
                    f"({group['hours_start']}-{group['hours_end']})"
                )
                self.broadcast_status(self.status)
                return False
        primary = cfg
        if primary and primary.get("num_pixels"):
            n = int(primary["num_pixels"])
        hardware_note = f" on {primary['name']}" if primary else " (preview)"
        with self.lock:
            self.run_strip_id = int(primary["id"]) if primary else None
            self.run_strip_ids = [int(primary["id"])] if primary else []
            self.run_source = source
        stop_event = self._prepare_run(f"Running sequence preview: {name}{hardware_note}...")
        return self._run_sequence_worker(name, items, repeat_count, n, primary, cfgs, hardware_note, stop_event)

    def start_sequence(
        self,
        group_id: int,
        n: int,
        source: str = "manual",
    ) -> bool:
        group = get_group(int(group_id))
        if not group:
            self.status = "Group not found"
            self.broadcast_status(self.status)
            return False

        sequence_id = group.get("sequence_id")
        sequence = get_sequence(int(sequence_id)) if sequence_id not in (None, "") else None
        if not sequence:
            self.status = f"Group '{group['name']}' has no sequence assigned"
            self.broadcast_status(self.status)
            return False

        name = str(sequence.get("name") or "Sequence")
        items = normalize_sequence_items(sequence.get("items") or [])
        try:
            repeat_count = int(sequence.get("repeat_count", 0))
        except (TypeError, ValueError):
            repeat_count = 0
        repeat_count = max(0, repeat_count)

        if not items:
            self.status = f"Sequence '{name}' has no effects"
            self.broadcast_status(self.status)
            return False

        cfgs = []
        for sid in group.get("strip_ids") or []:
            cfg = get_strip(int(sid))
            if cfg:
                cfgs.append(cfg)
        if not cfgs:
            self.status = f"Group '{group['name']}' has no strips"
            self.broadcast_status(self.status)
            return False

        # Hours belong to groups. A group run is all-or-nothing.
        if not group_hours_active(group):
            self.status = (
                f"Outside operating hours for group '{group['name']}' "
                f"({group['hours_start']}-{group['hours_end']})"
            )
            self.broadcast_status(self.status)
            return False

        primary = cfgs[0]
        if primary and primary.get("num_pixels"):
            n = int(primary["num_pixels"])
        hardware_note = f" on {primary['name']}" if len(cfgs) == 1 else f" on group '{group['name']}' ({len(cfgs)} strips)"
        with self.lock:
            self.run_strip_id = int(primary["id"])
            self.run_strip_ids = [int(cfg["id"]) for cfg in cfgs]
            self.run_source = source
        stop_event = self._prepare_run(f"Running sequence: {name}{hardware_note}...")
        return self._run_sequence_worker(name, items, repeat_count, n, primary, cfgs, hardware_note, stop_event)


SIM = Simulator()


class ScheduleManager:
    """Enforce group operating hours and stop/clear strips when a group closes."""

    def __init__(self, interval: float = 5.0):
        self.interval = max(1.0, float(interval))
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.state: dict[int, bool] = {}

    def start(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                self.tick()
            except Exception as e:
                SIM.status = f"Schedule error: {e}"
                SIM.broadcast_status(SIM.status)
            self.stop_event.wait(self.interval)

    def tick(self) -> None:
        now = datetime.now()
        groups = [group for group in list_groups() if group.get("hours_enabled")]
        current_ids = set()
        for group in groups:
            group_id = int(group["id"])
            current_ids.add(group_id)
            is_open = group_hours_active(group, now)
            previous = self.state.get(group_id)

            if previous is None:
                self.state[group_id] = is_open
                if is_open:
                    SIM.broadcast_status(
                        f"Operating hours open for group '{group['name']}' "
                        f"({group['hours_start']}-{group['hours_end']})"
                    )
            elif is_open != previous:
                self.state[group_id] = is_open
                if is_open:
                    SIM.broadcast_status(
                        f"Operating hours open for group '{group['name']}' "
                        f"({group['hours_start']}-{group['hours_end']})"
                    )
                else:
                    strip_ids = {int(sid) for sid in group.get("strip_ids") or []}
                    with SIM.lock:
                        active_ids = set(SIM.run_strip_ids)
                        if SIM.run_strip_id is not None:
                            active_ids.add(int(SIM.run_strip_id))
                    if strip_ids & active_ids:
                        SIM.stop_current()
                    for strip_id in sorted(strip_ids):
                        strip = get_strip(strip_id)
                        if strip:
                            clear_hardware_output(strip)
                    SIM.broadcast_status(
                        f"Operating hours closed for group '{group['name']}' "
                        f"({group['hours_start']}-{group['hours_end']})"
                    )

        for stale_id in set(self.state) - current_ids:
            self.state.pop(stale_id, None)


SCHEDULER = ScheduleManager()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # quieter logs
        sys.stderr.write(fmt % args + "\n")

    def _send(self, code: int, content_type: str, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, payload: dict):
        self._send(code, "application/json", json.dumps(payload).encode("utf-8"))

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def _handle_sequences(self, method: str, parsed):
        params = parse_qs(parsed.query)
        id_raw = (params.get("id") or [None])[0]

        if method == "GET" and id_raw is None:
            self._send_json(200, {"sequences": list_sequences()})
            return True

        if method == "GET" and id_raw is not None:
            try:
                seq_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            seq = get_sequence(seq_id)
            if not seq:
                self._send_json(404, {"error": "Sequence not found"})
                return True
            self._send_json(200, {"sequence": seq})
            return True

        if method == "POST" and id_raw is None:
            data = self._read_json_body()
            try:
                seq = save_sequence(data, seq_id=None)
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return True
            self._send_json(200, {"sequence": seq})
            return True

        if method in ("PUT", "POST") and id_raw is not None:
            try:
                seq_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            if not get_sequence(seq_id):
                self._send_json(404, {"error": "Sequence not found"})
                return True
            data = self._read_json_body()
            try:
                seq = save_sequence(data, seq_id=seq_id)
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return True
            self._send_json(200, {"sequence": seq})
            return True

        if method == "DELETE" and id_raw is not None:
            try:
                seq_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            deleted = delete_sequence(seq_id)
            if not deleted:
                self._send_json(404, {"error": "Sequence not found"})
                return True
            self._send_json(200, {"deleted": True, "id": seq_id})
            return True

        return False

    def _handle_groups(self, method: str, parsed):
        params = parse_qs(parsed.query)
        id_raw = (params.get("id") or [None])[0]

        if method == "GET" and id_raw is None:
            self._send_json(200, {"groups": list_groups()})
            return True
        if method == "GET" and id_raw is not None:
            try:
                group_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            group = get_group(group_id)
            if not group:
                self._send_json(404, {"error": "Group not found"})
                return True
            self._send_json(200, {"group": group})
            return True
        if method == "POST" and id_raw is None:
            group = save_group(self._read_json_body(), group_id=None)
            self._send_json(200, {"group": group})
            return True
        if method in ("PUT", "POST") and id_raw is not None:
            try:
                group_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            if not get_group(group_id):
                self._send_json(404, {"error": "Group not found"})
                return True
            group = save_group(self._read_json_body(), group_id=group_id)
            self._send_json(200, {"group": group})
            return True
        if method == "DELETE" and id_raw is not None:
            try:
                group_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            if not delete_group(group_id):
                self._send_json(404, {"error": "Group not found"})
                return True
            self._send_json(200, {"deleted": True, "id": group_id})
            return True
        return False

    def _handle_strips(self, method: str, parsed):
        params = parse_qs(parsed.query)
        id_raw = (params.get("id") or [None])[0]

        if method == "GET" and id_raw is None:
            active = get_active_strip()
            self._send_json(200, {"strips": list_strips(), "active": active})
            return True

        if method == "GET" and id_raw is not None:
            try:
                strip_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            strip = get_strip(strip_id)
            if not strip:
                self._send_json(404, {"error": "Strip not found"})
                return True
            self._send_json(200, {"strip": strip})
            return True

        if method == "POST" and id_raw is None:
            strip = save_strip(self._read_json_body(), strip_id=None)
            self._send_json(200, {"strip": strip})
            return True

        if method in ("PUT", "POST") and id_raw is not None:
            try:
                strip_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            if not get_strip(strip_id):
                self._send_json(404, {"error": "Strip not found"})
                return True
            strip = save_strip(self._read_json_body(), strip_id=strip_id)
            self._send_json(200, {"strip": strip})
            return True

        if method == "DELETE" and id_raw is not None:
            try:
                strip_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            deleted = delete_strip(strip_id)
            if not deleted:
                self._send_json(404, {"error": "Strip not found"})
                return True
            self._send_json(200, {"deleted": True, "id": strip_id})
            return True

        return False

    def _route(self, method: str):
        parsed = urlparse(self.path)
        if method == "GET" and parsed.path == "/":
            self._send(200, "text/html; charset=utf-8", HTML.encode("utf-8"))
            return

        if method == "GET" and parsed.path == "/effects":
            names = discover_effects()
            self._send_json(200, {"effects": names})
            return

        if method == "GET" and parsed.path == "/effect-params":
            name = (parse_qs(parsed.query).get("effect") or [""])[0]
            self._send_json(200, {"effect": name, "params": effect_param_schema(name)})
            return

        if method == "GET" and parsed.path == "/themes":
            theme_list = [{"id": key, "label": val["label"]} for key, val in THEMES.items()]
            self._send_json(200, {"themes": theme_list, "default": DEFAULT_THEME})
            return

        if method == "GET" and parsed.path in ("/health", "/healthz", "/api/health"):
            self._send_json(200, {"status": "ok"})
            return

        if method == "GET" and parsed.path in ("/controllers/status", "/strips/status"):
            self._send_json(200, {"controllers": SIM.controller_status()})
            return

        if method == "GET" and parsed.path == "/sequences/export":
            self._send_json(200, {"sequences": list_sequences()})
            return

        if method == "POST" and parsed.path == "/sequences/import":
            try:
                imported = import_sequences(self._read_json_body())
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return
            self._send_json(200, {"imported": len(imported), "sequences": imported})
            return

        if method == "POST" and parsed.path == "/sequences/reorder":
            body = self._read_json_body()
            sequences = reorder_sequences(body.get("ids") or [])
            self._send_json(200, {"sequences": sequences})
            return

        if parsed.path in ("/sequences", "/sequence"):
            if self._handle_sequences(method, parsed):
                return

        if parsed.path in ("/groups", "/group"):
            if self._handle_groups(method, parsed):
                return

        if method == "POST" and parsed.path == "/strips/active":
            params = parse_qs(parsed.query)
            body = self._read_json_body()
            id_raw = (params.get("id") or [body.get("id")])[0]
            try:
                strip_id = int(id_raw)
            except (TypeError, ValueError):
                self._send_json(400, {"error": "Invalid id"})
                return
            strip = set_active_strip(strip_id)
            if not strip:
                self._send_json(404, {"error": "Strip not found"})
                return
            self._send_json(200, {"strip": strip})
            return

        if parsed.path in ("/strips", "/strip"):
            if self._handle_strips(method, parsed):
                return

        if method == "POST" and parsed.path == "/hardware/test":
            body = self._read_json_body()
            id_raw = body.get("id") or (parse_qs(parsed.query).get("id") or [None])[0]
            try:
                strip_id = int(id_raw) if id_raw not in (None, "") else None
            except (TypeError, ValueError):
                self._send_json(400, {"error": "Invalid strip id"})
                return
            try:
                result = test_hardware(strip_id)
            except Exception as e:
                self._send_json(400, {"error": str(e)})
                return
            self._send_json(200, result)
            return

        if method in ("GET", "POST") and parsed.path == "/run":
            params = parse_qs(parsed.query)
            body = self._read_json_body() if method == "POST" else {}
            name = str(body.get("effect") or (params.get("effect") or ["clear"])[0])
            theme_name = str(body.get("theme") or (params.get("theme") or [DEFAULT_THEME])[0])
            if theme_name not in THEMES:
                theme_name = DEFAULT_THEME
            try:
                n = int(body.get("n") if body.get("n") is not None else (params.get("n") or [str(NUM_PIXELS)])[0])
            except (TypeError, ValueError):
                n = NUM_PIXELS
            n = max(1, min(300, n))
            effect_params = body.get("params") if isinstance(body.get("params"), dict) else None
            strip_raw = body.get("strip_id") if body.get("strip_id") is not None else (params.get("strip_id") or [None])[0]
            try:
                strip_id = int(strip_raw) if strip_raw not in (None, "") else None
            except (TypeError, ValueError):
                strip_id = None
            started = SIM.start_effect(
                name, n, theme_name=theme_name, params=effect_params, strip_id=strip_id
            )
            msg = {"started": started, "effect": name, "n": n, "theme": theme_name}
            if not started:
                msg["error"] = SIM.status or "An effect is already running"
            self._send_json(200, msg)
            return

        if method in ("GET", "POST") and parsed.path == "/run-sequence":
            params = parse_qs(parsed.query)
            body = self._read_json_body() if method == "POST" else {}
            try:
                n = int(body.get("n") if body.get("n") is not None else (params.get("n") or [str(NUM_PIXELS)])[0])
            except (TypeError, ValueError):
                n = NUM_PIXELS
            n = max(1, min(300, n))

            group_raw = body.get("group_id") if body.get("group_id") is not None else (params.get("group_id") or [None])[0]
            try:
                group_id = int(group_raw) if group_raw not in (None, "") else None
            except (TypeError, ValueError):
                group_id = None

            if group_id is not None:
                group = get_group(group_id)
                if not group:
                    self._send_json(404, {"error": "Group not found"})
                    return
                seq = get_sequence(int(group["sequence_id"])) if group.get("sequence_id") not in (None, "") else None
                started = SIM.start_sequence(group_id, n)
                msg = {"started": started, "group": group.get("name"), "sequence": (seq or {}).get("name"), "n": n}
                if not started:
                    msg["error"] = SIM.status or "Sequence could not be started"
                self._send_json(200, msg)
                return

            # Preview path: run a saved sequence (or inline payload) on the active strip.
            seq = None
            seq_id = body.get("id") if body.get("id") is not None else (params.get("id") or [None])[0]
            if body.get("items") is not None or body.get("name") is not None:
                seq = {
                    "name": body.get("name") or "Sequence",
                    "repeat_count": body.get("repeat_count", 0),
                    "items": body.get("items") or [],
                }
            if seq is None and seq_id is not None:
                try:
                    seq = get_sequence(int(seq_id))
                except (TypeError, ValueError):
                    seq = None
                if seq is None:
                    self._send_json(404, {"error": "Sequence not found"})
                    return
            if seq is None:
                self._send_json(400, {"error": "group_id or sequence id is required"})
                return

            started = SIM.start_sequence_preview(seq, n)
            msg = {"started": started, "sequence": seq.get("name"), "n": n, "preview": True}
            if not started:
                msg["error"] = SIM.status or "Sequence could not be started"
            self._send_json(200, msg)
            return

        if method in ("GET", "POST") and parsed.path == "/stop":
            SIM.stop_current()
            self._send_json(200, {"stopped": True})
            return

        if method == "GET" and parsed.path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            client_q = SIM.add_client()
            try:
                # initial status
                initial = {
                    "type": "status",
                    "message": SIM.status,
                    "strip_id": SIM.run_strip_id,
                    "source": SIM.run_source,
                }
                self.wfile.write(f"data: {json.dumps(initial)}\n\n".encode())
                self.wfile.flush()
                while True:
                    try:
                        msg = client_q.get(timeout=15)
                        payload = json.dumps(msg)
                        self.wfile.write(f"data: {payload}\n\n".encode())
                        self.wfile.flush()
                    except queue.Empty:
                        # keepalive comment
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                SIM.remove_client(client_q)
            return

        self._send(404, "text/plain; charset=utf-8", b"Not found")

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_DELETE(self):
        self._route("DELETE")


def _detect_local_ip() -> str:
    """Best-effort LAN IP detection without sending data."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip:
                return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def main():
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST")
    if not host:
        # Auto-configure: bind to all interfaces so the UI is reachable locally and on LAN.
        host = "0.0.0.0"
    init_db()
    SCHEDULER.start()
    server = ThreadingHTTPServer((host, port), Handler)
    display_host = _detect_local_ip() if host == "0.0.0.0" else host
    print(f"pixelfx web simulator running at http://{display_host}:{port}")
    if host == "0.0.0.0":
        print(f"Local access: http://127.0.0.1:{port}")
    print(f"Saved sequences database: {DB_PATH.resolve()}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        SCHEDULER.stop()
        server.server_close()


if __name__ == "__main__":
    main()
