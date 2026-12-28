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

