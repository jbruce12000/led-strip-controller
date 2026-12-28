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

