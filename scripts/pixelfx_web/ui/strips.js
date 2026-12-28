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
