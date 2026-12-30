    const THEME_COLOR_FIELDS = [
      ['primary', 'Primary'], ['secondary', 'Secondary'], ['tertiary', 'Tertiary'],
      ['accent', 'Accent'], ['neutral', 'Neutral'],
    ];
    let currentThemeId = null;
    let paletteTouched = false;
    let paletteColors = [];
    let paletteLocked = [];
    let themeColorCircles = {};
    let randomShortcutBound = false;

    function rgbHex(rgb) {
      return wheelRgbHex(rgb);
    }

    function hexRgb(hex) {
      return wheelHexRgb(hex);
    }

    function themeColorValue(key) {
      const circle = themeColorCircles['thColor-' + key];
      return hexRgb(circle ? circle.getColor() : '#ff0000');
    }

    function setThemeColorValue(key, rgb) {
      const hex = rgbHex(rgb);
      const circle = themeColorCircles['thColor-' + key];
      if (circle) circle.setColor(hex);
      const text = document.getElementById('thText-' + key);
      if (text) text.value = hex.toUpperCase();
    }

    function renderThemeColorRows() {
      const el = document.getElementById('thColorRows');
      if (!el || el.dataset.ready) return;
      el.dataset.ready = '1';
      THEME_COLOR_FIELDS.forEach(([key, label]) => {
        const wrap = document.createElement('label');
        wrap.className = 'theme-color-field';
        wrap.append(document.createTextNode(label + ' '));
        const picker = document.createElement('button');
        picker.type = 'button';
        picker.className = 'color-circle';
        picker.id = 'thColor-' + key;
        const text = document.createElement('input');
        text.type = 'text';
        text.className = 'theme-hex';
        text.id = 'thText-' + key;
        text.value = '#FF0000';
        themeColorCircles[picker.id] = createColorCircle(picker, '#ff0000', hex => {
          text.value = hex.toUpperCase();
          onThemeNamedColorChange();
        });
        text.onchange = () => {
          setThemeColorValue(key, hexRgb(text.value));
          onThemeNamedColorChange();
        };
        wrap.append(picker, text);
        el.appendChild(wrap);
      });
    }

    function onThemeNamedColorChange() {
      if (!paletteTouched) {
        paletteColors = ['primary', 'secondary', 'tertiary'].map(themeColorValue);
        renderPaletteEditor();
      }
      renderThemePreview();
    }

    function syncPaletteLocks() {
      while (paletteLocked.length < paletteColors.length) paletteLocked.push(false);
      paletteLocked.length = paletteColors.length;
    }

    function renderPaletteEditor() {
      const el = document.getElementById('thPalette');
      if (!el) return;
      if (colorWheelState && el.contains(colorWheelState.anchor)) wheelClose();
      syncPaletteLocks();
      el.innerHTML = '';
      paletteColors.forEach((rgb, idx) => {
        const wrap = document.createElement('span');
        wrap.className = 'theme-palette-item';
        const picker = document.createElement('button');
        picker.type = 'button';
        picker.className = 'color-circle palette-circle';
        createColorCircle(picker, rgbHex(rgb), hex => {
          paletteColors[idx] = hexRgb(hex);
          paletteTouched = true;
          renderThemePreview();
        });
        wrap.appendChild(picker);
        const lock = document.createElement('button');
        lock.type = 'button';
        lock.className = 'small palette-lock' + (paletteLocked[idx] ? ' locked' : '');
        lock.title = paletteLocked[idx] ? 'Unlock color' : 'Lock color';
        lock.textContent = paletteLocked[idx] ? 'Locked' : 'Lock';
        lock.onclick = () => {
          paletteLocked[idx] = !paletteLocked[idx];
          renderPaletteEditor();
        };
        wrap.appendChild(lock);
        if (paletteColors.length > 1) {
          const del = document.createElement('button');
          del.className = 'small';
          del.textContent = '×';
          del.title = 'Remove color';
          del.onclick = () => {
            paletteColors.splice(idx, 1);
            paletteLocked.splice(idx, 1);
            paletteTouched = true;
            renderPaletteEditor();
            renderThemePreview();
          };
          wrap.appendChild(del);
        }
        el.appendChild(wrap);
      });
    }

    function addPaletteColor() {
      paletteColors.push(themeColorValue('accent'));
      paletteLocked.push(false);
      paletteTouched = true;
      renderPaletteEditor();
      renderThemePreview();
    }

    function derivePalette() {
      paletteColors = ['primary', 'secondary', 'tertiary', 'accent'].map(themeColorValue);
      syncPaletteLocks();
      paletteTouched = false;
      renderPaletteEditor();
      renderThemePreview();
    }

    function deriveGradients(palette) {
      const stops = (palette && palette.length ? palette : [[255, 255, 255]]).map(rgbHex);
      const count = stops.length;
      const at = i => stops[((i % count) + count) % count];
      const gradients = [];
      for (let i = 0; i < Math.max(2, count); i++) gradients.push([at(i), at(i + 1)]);
      if (count >= 3) {
        for (let i = 0; i < count; i++) gradients.push([at(i), at(i + 1), at(i + 2)]);
      }
      gradients.push(count > 1 ? stops.concat([stops[0]]) : [stops[0], stops[0]]);
      return gradients;
    }

    function renderThemePreview() {
      const el = document.getElementById('thPreview');
      if (!el) return;
      el.innerHTML = '';
      const swatches = paletteColors.length ? paletteColors : ['primary', 'secondary', 'tertiary'].map(themeColorValue);
      swatches.forEach(rgb => {
        const sw = document.createElement('span');
        sw.style.background = rgbHex(rgb);
        el.appendChild(sw);
      });
      deriveGradients(swatches).forEach(gradient => {
        const bar = document.createElement('div');
        bar.className = 'theme-gradient-bar';
        bar.style.background = 'linear-gradient(90deg, ' + gradient.join(', ') + ')';
        el.appendChild(bar);
      });
    }

    function collectThemePayload() {
      const palette = paletteColors.length
        ? paletteColors.map(rgb => hexRgb(rgbHex(rgb)))
        : [themeColorValue('primary')];
      const paletteAlt = [];
      for (let i = 0; i < Math.max(6, palette.length); i++) paletteAlt.push(palette[i % palette.length]);
      const payload = { label: document.getElementById('thName').value.trim() || 'Custom theme' };
      THEME_COLOR_FIELDS.forEach(([key]) => { payload[key] = themeColorValue(key); });
      payload.palette = palette;
      payload.palette_alt = paletteAlt;
      return payload;
    }

    function loadThemeIntoEditor(theme) {
      currentThemeId = theme.id || null;
      paletteLocked = [];
      document.getElementById('thName').value = theme.label || '';
      THEME_COLOR_FIELDS.forEach(([key]) => setThemeColorValue(key, theme[key] || [255, 255, 255]));
      paletteColors = Array.isArray(theme.palette) ? theme.palette.map(rgb => hexRgb(rgbHex(rgb))) : [];
      paletteTouched = true;
      renderPaletteEditor();
      renderThemePreview();
      document.getElementById('thMeta').textContent = currentThemeId
        ? `Editing ${theme.is_builtin ? 'built-in' : 'custom'} theme "${theme.label}" (${currentThemeId})`
        : 'Unsaved theme';
    }

    function newTheme() {
      currentThemeId = null;
      paletteLocked = [];
      document.getElementById('thName').value = 'New theme';
      setThemeColorValue('primary', [140, 30, 210]);
      setThemeColorValue('secondary', [255, 215, 0]);
      setThemeColorValue('tertiary', [0, 210, 90]);
      setThemeColorValue('accent', [255, 240, 160]);
      setThemeColorValue('neutral', [255, 255, 255]);
      paletteTouched = false;
      onThemeNamedColorChange();
      document.getElementById('thMeta').textContent = 'Unsaved theme';
    }

    function renderSavedThemes() {
      const el = document.getElementById('savedThemes');
      el.innerHTML = '';
      if (!THEME_RECORDS.length) {
        el.innerHTML = '<div class="muted">No themes saved.</div>';
        return;
      }
      THEME_RECORDS.forEach(theme => {
        const item = document.createElement('div');
        item.className = 'saved-item';
        const left = document.createElement('div');
        const title = document.createElement('div');
        title.textContent = theme.label + (theme.is_builtin ? ' (built-in)' : '');
        const swatches = document.createElement('div');
        swatches.className = 'theme-swatches';
        (theme.palette || []).forEach(c => {
          const sw = document.createElement('span');
          sw.className = 'theme-swatch';
          sw.style.background = `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
          swatches.appendChild(sw);
        });
        const meta = document.createElement('div');
        meta.className = 'saved-meta';
        meta.textContent = theme.id;
        left.append(title, swatches, meta);

        const actions = document.createElement('div');
        actions.className = 'saved-actions';
        const useBtn = document.createElement('button');
        useBtn.className = 'small primary';
        useBtn.textContent = 'Use';
        useBtn.onclick = () => useTheme(theme.id);
        const editBtn = document.createElement('button');
        editBtn.className = 'small';
        editBtn.textContent = 'Edit';
        editBtn.onclick = () => loadThemeIntoEditor(theme);
        actions.append(useBtn, editBtn);
        if (theme.is_builtin) {
          const resetBtn = document.createElement('button');
          resetBtn.className = 'small';
          resetBtn.textContent = 'Reset';
          resetBtn.onclick = () => resetTheme(theme.id);
          actions.appendChild(resetBtn);
        } else {
          const delBtn = document.createElement('button');
          delBtn.className = 'small danger';
          delBtn.textContent = 'Delete';
          delBtn.onclick = () => deleteTheme(theme.id);
          actions.appendChild(delBtn);
        }
        item.append(left, actions);
        el.appendChild(item);
      });
    }

    async function loadSavedThemes() {
      await loadThemes();
      renderSavedThemes();
    }

    function useTheme(id) {
      themeEl.value = id;
      localStorage.setItem('pixelfx-theme', id);
      if (seqThemeEl && !seqThemeEl.dataset.touched) seqThemeEl.value = id;
      const found = THEME_RECORDS.find(t => t.id === id);
      statusEl.textContent = `Selected theme "${found ? found.label : id}"`;
    }

    async function saveTheme() {
      const payload = collectThemePayload();
      try {
        const url = currentThemeId ? `/themes?id=${encodeURIComponent(currentThemeId)}` : '/themes';
        const method = currentThemeId ? 'PUT' : 'POST';
        const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Save failed');
        loadThemeIntoEditor(data.theme);
        await loadSavedThemes();
        statusEl.textContent = `Saved theme "${data.theme.label}"`;
      } catch (err) {
        statusEl.textContent = 'Theme save error: ' + err.message;
      }
    }

    async function deleteTheme(id) {
      if (!confirm('Delete this theme?')) return;
      try {
        const res = await fetch(`/themes?id=${encodeURIComponent(id)}`, { method: 'DELETE' });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Delete failed');
        if (currentThemeId === id) newTheme();
        await loadSavedThemes();
        statusEl.textContent = 'Theme deleted';
      } catch (err) {
        statusEl.textContent = 'Theme delete error: ' + err.message;
      }
    }

    async function resetTheme(id) {
      try {
        const res = await fetch('/themes/reset', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id }),
        });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Reset failed');
        if (currentThemeId === id) loadThemeIntoEditor(data.theme);
        await loadSavedThemes();
        statusEl.textContent = `Reset built-in theme "${data.theme.label}"`;
      } catch (err) {
        statusEl.textContent = 'Theme reset error: ' + err.message;
      }
    }

    async function previewTheme() {
      if (!currentThemeId) await saveTheme();
      if (!currentThemeId) return;
      themeEl.value = currentThemeId;
      localStorage.setItem('pixelfx-theme', currentThemeId);
      if (seqThemeEl && !seqThemeEl.dataset.touched) seqThemeEl.value = currentThemeId;
      await runEffect('rainbow');
    }

    function randomHarmony() {
      const el = document.getElementById('thRandomHarmony');
      return el ? el.value || 'auto' : 'auto';
    }

    function randomPaletteRequest() {
      syncPaletteLocks();
      const count = Math.max(5, paletteColors.length);
      const locked = Array.from({ length: count }, (_, idx) =>
        idx < paletteColors.length && paletteLocked[idx] ? rgbHex(paletteColors[idx]) : null);
      return { method: randomHarmony(), locked, count };
    }

    function applyRandomThemeConfig(theme) {
      THEME_COLOR_FIELDS.forEach(([key]) => setThemeColorValue(key, theme[key] || [255, 255, 255]));
      paletteColors = Array.isArray(theme.palette) ? theme.palette.map(rgb => hexRgb(rgbHex(rgb))) : [];
      paletteTouched = true;
      syncPaletteLocks();
      renderPaletteEditor();
      renderThemePreview();
    }

    async function shuffleRandomPalette() {
      const req = randomPaletteRequest();
      try {
        const res = await fetch('/themes/random', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ...req, save: false,
            label: document.getElementById('thName').value.trim() || 'New theme',
          }),
        });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Shuffle failed');
        applyRandomThemeConfig(data.theme);
        statusEl.textContent = `Shuffled ${req.method.replace(/_/g, ' ')} palette (${req.locked.filter(Boolean).length} locked)`;
      } catch (err) {
        statusEl.textContent = 'Shuffle error: ' + err.message;
      }
    }

    async function createRandomTheme() {
      const req = randomPaletteRequest();
      try {
        const res = await fetch('/themes/random', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(req),
        });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || 'Generate failed');
        paletteLocked = [];
        loadThemeIntoEditor(data.theme);
        useTheme(data.theme.id);
        await loadSavedThemes();
        statusEl.textContent = `Created random theme "${data.theme.label}" (${req.method.replace(/_/g, ' ')})`;
      } catch (err) {
        statusEl.textContent = 'Random theme error: ' + err.message;
      }
    }

    function bindRandomShortcut() {
      if (randomShortcutBound) return;
      randomShortcutBound = true;
      document.addEventListener('keydown', e => {
        if (e.key !== ' ' || e.code !== 'Space' || e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;
        const tag = (e.target && e.target.tagName || '').toLowerCase();
        if (['input', 'select', 'textarea', 'button'].includes(tag) ||
            (e.target && e.target.isContentEditable)) return;
        const tab = document.getElementById('themesTab');
        if (!tab || !tab.classList.contains('active')) return;
        e.preventDefault();
        shuffleRandomPalette();
      });
    }

    function initThemeEditor() {
      renderThemeColorRows();
      bindRandomShortcut();
      newTheme();
      return loadSavedThemes();
    }
