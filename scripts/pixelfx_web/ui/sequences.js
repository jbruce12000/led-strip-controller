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

