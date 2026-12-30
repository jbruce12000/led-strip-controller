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
    let THEME_RECORDS = [];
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

    // SSE stream for frames. Coalesce frames to the browser's paint rate so a
    // slow client can never fall behind the server's frame stream.
    let pendingFrame = null;
    let framePending = false;
    function scheduleFrame(pixels) {
      if (!Array.isArray(pixels)) return;
      pendingFrame = pixels;
      if (framePending) return;
      framePending = true;
      requestAnimationFrame(() => {
        framePending = false;
        const frame = pendingFrame;
        pendingFrame = null;
        if (frame) {
          try { render(frame); } catch (err) { console.error('Frame render failed:', err); }
        }
      });
    }

    const evt = new EventSource('/events');
    evt.onmessage = (e) => {
      let msg;
      try { msg = JSON.parse(e.data); } catch (err) { return; }
      if (msg.type === 'frame') scheduleFrame(msg.pixels);
      if (msg.frame) scheduleFrame(msg.frame);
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
      const selected = themeEl.value || localStorage.getItem('pixelfx-theme') || 'classic';
      const selectedSeq = seqThemeEl.dataset.touched ? seqThemeEl.value : selected;
      try {
        const res = await fetch('/themes');
        const data = await res.json();
        THEME_RECORDS = data.themes || [];
        THEMES = THEME_RECORDS.map(t => ({ value: t.id, label: t.label }));
        fillSelect(themeEl, THEMES, selected);
        fillSelect(seqThemeEl, THEMES, selectedSeq);
      } catch (err) {
        console.error('Failed to load themes:', err);
        THEME_RECORDS = [{ id: 'classic', label: 'Classic' }];
        THEMES = [{ value: 'classic', label: 'Classic' }];
        fillSelect(themeEl, THEMES, 'classic');
        fillSelect(seqThemeEl, THEMES, 'classic');
      }
      if (!themeEl.dataset.themeListeners) {
        themeEl.dataset.themeListeners = '1';
        themeEl.addEventListener('change', () => {
          localStorage.setItem('pixelfx-theme', themeEl.value);
          if (seqThemeEl && !seqThemeEl.dataset.touched) seqThemeEl.value = themeEl.value;
        });
        seqThemeEl.addEventListener('change', () => { seqThemeEl.dataset.touched = '1'; });
      }
    }

