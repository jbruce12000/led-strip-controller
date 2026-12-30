    // Circular HSV color wheel picker: 360 hues x continuous saturation x brightness
    // (~16.7 million RGB colors), with exact hex entry. No external dependencies.

    const COLOR_WHEEL_SIZE = 240;
    const COLOR_WHEEL_CENTER = 120;
    const COLOR_WHEEL_OUTER = 112;
    const COLOR_WHEEL_INNER = 78;
    const COLOR_WHEEL_DISC = 74;
    let colorWheelPopup = null;
    let colorWheelState = null;

    function wheelHexRgb(hex) {
      const raw = String(hex || '').replace('#', '').trim();
      if (!/^[0-9a-fA-F]{6}$/.test(raw)) return [255, 255, 255];
      return [0, 2, 4].map(i => parseInt(raw.slice(i, i + 2), 16));
    }

    function wheelRgbHex(rgb) {
      return '#' + (rgb || [0, 0, 0]).slice(0, 3)
        .map(v => Math.max(0, Math.min(255, Math.round(Number(v) || 0))).toString(16).padStart(2, '0')).join('');
    }

    function wheelHsvToRgb(h, s, v) {
      const c = v * s;
      const hp = (((h % 360) + 360) % 360) / 60;
      const x = c * (1 - Math.abs((hp % 2) - 1));
      let r = 0, g = 0, b = 0;
      if (hp < 1) { r = c; g = x; }
      else if (hp < 2) { r = x; g = c; }
      else if (hp < 3) { g = c; b = x; }
      else if (hp < 4) { g = x; b = c; }
      else if (hp < 5) { r = x; b = c; }
      else { r = c; b = x; }
      const m = v - c;
      return [Math.round((r + m) * 255), Math.round((g + m) * 255), Math.round((b + m) * 255)];
    }

    function wheelRgbToHsv(rgb) {
      const [r, g, b] = wheelHexRgb(wheelRgbHex(rgb)).map(v => v / 255);
      const max = Math.max(r, g, b);
      const min = Math.min(r, g, b);
      const d = max - min;
      let h = 0;
      if (d > 0) {
        if (max === r) h = 60 * (((g - b) / d) % 6);
        else if (max === g) h = 60 * ((b - r) / d + 2);
        else h = 60 * ((r - g) / d + 4);
      }
      return { h: (h + 360) % 360, s: max === 0 ? 0 : d / max, v: max };
    }

    function wheelEnsurePopup() {
      if (colorWheelPopup) return colorWheelPopup;
      const popup = document.createElement('div');
      popup.className = 'color-wheel-popup';
      popup.style.display = 'none';
      popup.innerHTML =
        '<canvas id="cwCanvas" width="' + COLOR_WHEEL_SIZE + '" height="' + COLOR_WHEEL_SIZE + '" title="Click or drag to pick a color"></canvas>' +
        '<div class="cw-row"><span class="muted">Brightness</span>' +
        '<input id="cwValue" class="cw-value" type="range" min="0" max="100" value="100" />' +
        '<button type="button" class="small" id="cwDone">Done</button></div>' +
        '<div class="cw-row"><span class="muted">Hex</span>' +
        '<input id="cwHex" class="cw-hex" type="text" maxlength="7" spellcheck="false" />' +
        '<span id="cwRgb" class="muted cw-rgb"></span></div>';
      document.body.appendChild(popup);

      const canvas = popup.querySelector('#cwCanvas');
      const valueEl = popup.querySelector('#cwValue');
      const hexEl = popup.querySelector('#cwHex');
      const rgbEl = popup.querySelector('#cwRgb');
      const doneEl = popup.querySelector('#cwDone');
      const disc = document.createElement('canvas');
      disc.width = COLOR_WHEEL_DISC * 2;
      disc.height = COLOR_WHEEL_DISC * 2;

      const draw = () => {
        if (!colorWheelState) return;
        const { h, s, v } = colorWheelState.hsv;
        const ctx = canvas.getContext('2d');
        const cx = COLOR_WHEEL_CENTER;
        const cy = COLOR_WHEEL_CENTER;
        ctx.clearRect(0, 0, COLOR_WHEEL_SIZE, COLOR_WHEEL_SIZE);

        // Hue ring (one degree per segment, clockwise with red at the top).
        for (let deg = 0; deg < 360; deg++) {
          const a0 = (deg - 90) * Math.PI / 180;
          const a1 = (deg + 1.6 - 90) * Math.PI / 180;
          ctx.beginPath();
          ctx.arc(cx, cy, COLOR_WHEEL_OUTER, a0, a1);
          ctx.arc(cx, cy, COLOR_WHEEL_INNER, a1, a0, true);
          ctx.closePath();
          ctx.fillStyle = 'hsl(' + deg + ', 100%, 50%)';
          ctx.fill();
        }

        // Inner saturation disc at the current hue and brightness.
        const dctx = disc.getContext('2d');
        const img = dctx.createImageData(disc.width, disc.height);
        for (let y = 0; y < disc.height; y++) {
          for (let x = 0; x < disc.width; x++) {
            const dx = x - COLOR_WHEEL_DISC + 0.5;
            const dy = y - COLOR_WHEEL_DISC + 0.5;
            const dist = Math.hypot(dx, dy);
            const idx = (y * disc.width + x) * 4;
            if (dist <= COLOR_WHEEL_DISC) {
              const rgb = wheelHsvToRgb(h, Math.min(1, dist / COLOR_WHEEL_DISC), v);
              img.data[idx] = rgb[0];
              img.data[idx + 1] = rgb[1];
              img.data[idx + 2] = rgb[2];
              img.data[idx + 3] = 255;
            }
          }
        }
        dctx.putImageData(img, 0, 0);
        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, COLOR_WHEEL_DISC, 0, Math.PI * 2);
        ctx.clip();
        ctx.drawImage(disc, cx - COLOR_WHEEL_DISC, cy - COLOR_WHEEL_DISC);
        ctx.restore();

        // Hue marker on the ring.
        const ha = (h - 90) * Math.PI / 180;
        const hr = (COLOR_WHEEL_INNER + COLOR_WHEEL_OUTER) / 2;
        const hx = cx + Math.cos(ha) * hr;
        const hy = cy + Math.sin(ha) * hr;
        ctx.beginPath();
        ctx.arc(hx, hy, 7, 0, Math.PI * 2);
        ctx.fillStyle = wheelRgbHex(wheelHsvToRgb(h, 1, 1));
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = '#fff';
        ctx.stroke();

        // Saturation marker inside the disc.
        const sx = cx + Math.min(1, s) * COLOR_WHEEL_DISC;
        const currentHex = wheelRgbHex(wheelHsvToRgb(h, s, v));
        ctx.beginPath();
        ctx.arc(sx, cy, 7, 0, Math.PI * 2);
        ctx.fillStyle = currentHex;
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = '#fff';
        ctx.stroke();
        ctx.lineWidth = 1;
        ctx.strokeStyle = '#000';
        ctx.stroke();

        valueEl.value = String(Math.round(v * 100));
        valueEl.style.background = 'linear-gradient(90deg, #000, ' +
          wheelRgbHex(wheelHsvToRgb(h, 1, 1)) + ')';
        if (document.activeElement !== hexEl) hexEl.value = currentHex.toUpperCase();
        rgbEl.textContent = 'rgb(' + wheelHexRgb(currentHex).join(', ') + ')';
      };

      const emit = () => {
        draw();
        if (colorWheelState && colorWheelState.onChange) {
          const { h, s, v } = colorWheelState.hsv;
          colorWheelState.onChange(wheelRgbHex(wheelHsvToRgb(h, s, v)));
        }
      };

      const handlePointer = e => {
        if (!colorWheelState) return;
        const rect = canvas.getBoundingClientRect();
        const scale = COLOR_WHEEL_SIZE / rect.width;
        const x = (e.clientX - rect.left) * scale - COLOR_WHEEL_CENTER;
        const y = (e.clientY - rect.top) * scale - COLOR_WHEEL_CENTER;
        const dist = Math.hypot(x, y);
        const hsv = colorWheelState.hsv;
        if (dist >= COLOR_WHEEL_INNER - 2) {
          hsv.h = (Math.atan2(y, x) * 180 / Math.PI + 90 + 360) % 360;
        } else {
          hsv.s = Math.max(0, Math.min(1, dist / COLOR_WHEEL_DISC));
        }
        emit();
      };

      canvas.addEventListener('pointerdown', e => {
        if (!colorWheelState) return;
        colorWheelState.dragging = true;
        if (canvas.setPointerCapture) canvas.setPointerCapture(e.pointerId);
        handlePointer(e);
      });
      canvas.addEventListener('pointermove', e => {
        if (colorWheelState && colorWheelState.dragging) handlePointer(e);
      });
      const endDrag = () => {
        if (colorWheelState) colorWheelState.dragging = false;
      };
      canvas.addEventListener('pointerup', endDrag);
      canvas.addEventListener('pointercancel', endDrag);

      valueEl.addEventListener('input', () => {
        if (!colorWheelState) return;
        colorWheelState.hsv.v = Number(valueEl.value) / 100;
        emit();
      });
      hexEl.addEventListener('input', () => {
        if (!colorWheelState || !/^#?[0-9a-fA-F]{6}$/.test(hexEl.value.trim())) return;
        colorWheelState.hsv = wheelRgbToHsv(wheelHexRgb(hexEl.value));
        emit();
      });
      hexEl.addEventListener('change', () => {
        if (!colorWheelState) return;
        colorWheelState.hsv = wheelRgbToHsv(wheelHexRgb(hexEl.value));
        emit();
      });
      doneEl.addEventListener('click', wheelClose);

      document.addEventListener('pointerdown', e => {
        if (!colorWheelState || colorWheelPopup.style.display === 'none') return;
        const target = e.target;
        if (colorWheelPopup.contains(target) || target === colorWheelState.anchor ||
            (colorWheelState.anchor && colorWheelState.anchor.contains(target))) return;
        wheelClose();
      });
      document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && colorWheelState) wheelClose();
      });

      popup.wheelDraw = draw;
      popup.wheelEmit = emit;
      popup.wheelSync = () => {
        valueEl.value = String(Math.round(colorWheelState.hsv.v * 100));
        hexEl.value = wheelRgbHex(wheelHsvToRgb(
          colorWheelState.hsv.h, colorWheelState.hsv.s, colorWheelState.hsv.v)).toUpperCase();
      };
      colorWheelPopup = popup;
      return popup;
    }

    function wheelClose() {
      if (!colorWheelState) return;
      colorWheelState = null;
      if (colorWheelPopup) colorWheelPopup.style.display = 'none';
    }

    function openColorWheel(anchor, hex, onChange) {
      const popup = wheelEnsurePopup();
      colorWheelState = {
        anchor: anchor,
        hsv: wheelRgbToHsv(wheelHexRgb(hex)),
        onChange: onChange,
        dragging: false,
      };
      popup.wheelSync();
      popup.wheelDraw();
      popup.style.display = 'flex';
      const rect = anchor.getBoundingClientRect();
      const width = popup.offsetWidth || 280;
      const height = popup.offsetHeight || 320;
      const left = Math.max(8, Math.min(window.innerWidth - width - 8, rect.left));
      const top = Math.max(8, Math.min(window.innerHeight - height - 8, rect.bottom + 6));
      popup.style.left = left + 'px';
      popup.style.top = top + 'px';
    }

    function createColorCircle(button, hex, onChange) {
      const api = {
        getColor: () => button.dataset.color || '#ffffff',
        setColor: (value, notify) => {
          const normalized = wheelRgbHex(wheelHexRgb(value));
          button.dataset.color = normalized;
          button.style.background = normalized;
          button.title = normalized.toUpperCase() + ' — click to pick a color';
          if (notify && onChange) onChange(normalized);
        },
      };
      button.type = 'button';
      button.classList.add('color-circle');
      api.setColor(hex, false);
      button.onclick = () => {
        if (colorWheelState && colorWheelState.anchor === button) {
          wheelClose();
          return;
        }
        openColorWheel(button, api.getColor(), value => api.setColor(value, true));
      };
      return api;
    }
