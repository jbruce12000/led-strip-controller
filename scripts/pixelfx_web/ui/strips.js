    function getStripPayload() {
      const mbRaw = parseFloat(document.getElementById('cfgMaxBrightness').value);
      const maxBrightness = Number.isFinite(mbRaw) ? Math.max(0, Math.min(1, mbRaw)) : 1.0;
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
        max_brightness: maxBrightness,
      };
    }

    function updateHardwareBackendUI() {
      const backendEl = document.getElementById('cfgHardwareBackend');
      const pinEl = document.getElementById('cfgPin');
      const orderEl = document.getElementById('cfgOrder');
      const pixelsEl = document.getElementById('cfgPixels');
      const freqEl = document.getElementById('cfgFrequency');
      const dmaEl = document.getElementById('cfgDma');
      const invertEl = document.getElementById('cfgInvert');
      const noteEl = document.getElementById('cfgBackendNote');
      if (!backendEl || !noteEl) return;

      const backend = backendEl.value || 'auto';
      const isNeoPixel = backend === 'neopixel';
      if (freqEl) freqEl.disabled = isNeoPixel;
      if (dmaEl) dmaEl.disabled = isNeoPixel;
      if (invertEl) invertEl.disabled = isNeoPixel;

      const notes = [];
      const pin = pinEl ? pinEl.value : 'D18';
      const channel = (pin === 'D13' || pin === 'D19') ? 1 : 0;
      if (pin === 'D18' || pin === 'D12' || pin === 'D13' || pin === 'D19') {
        notes.push(`PWM channel ${channel} auto-selected for ${pin}.`);
      }
      if (isNeoPixel) {
        notes.push('Frequency, DMA, and Invert only apply to rpi_ws281x (Blinka hardcodes 800 kHz, DMA 10, non-inverted) and Blinka supports one strip per Pi.');
      } else if (backend === 'auto') {
        notes.push('Auto tries neopixel first, then falls back to rpi_ws281x.');
      }
      const order = orderEl ? orderEl.value : 'GRB';
      const n = pixelsEl ? parseInt(pixelsEl.value || '0', 10) : 0;
      if (order === 'BRG' && backend !== 'rpi_ws281x') {
        notes.push('BRG is only supported by rpi_ws281x.');
      }
      if ((order === 'RGBW' || order === 'GRBW') && n > 0 && n % 3 === 0 && backend !== 'rpi_ws281x') {
        notes.push(`${order} with ${n} pixels (multiple of 3) triggers a Blinka RGB/RGBW bug; use rpi_ws281x.`);
      }
      noteEl.textContent = notes.join(' ');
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
      document.getElementById('cfgMaxBrightness').value = strip.max_brightness ?? 1.0;
      cfgMetaEl.textContent = `Editing saved strip #${strip.id}`;
      updateHardwareBackendUI();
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
      document.getElementById('cfgMaxBrightness').value = '1';
      cfgMetaEl.textContent = 'Unsaved strip';
      updateHardwareBackendUI();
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
        return data.strip;
      } catch (err) {
        statusEl.textContent = 'Strip save error: ' + err.message;
        return null;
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
      const saved = await saveStrip();
      if (!saved) return;
      const payload = { id: saved.id };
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
          const hardware = strip.hardware_enabled
            ? ` • hardware on (${strip.hardware_backend}, max ${Math.round((strip.max_brightness ?? 1) * 100)}%)`
            : '';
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
      await initThemeEditor();
      await loadEffects();
      toggleStepKind();
      renderSequenceItems();
      await loadStrips();
      await loadGroups();
      await loadSavedSequences();
      toggleGroupHoursInputs();
      updateHardwareBackendUI();
    }
