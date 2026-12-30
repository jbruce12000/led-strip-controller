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
      } catch (err) {
        statusEl.textContent = 'Failed to load effects: ' + err;
      }
    }
