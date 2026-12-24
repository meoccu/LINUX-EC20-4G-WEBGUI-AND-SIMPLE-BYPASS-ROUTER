/* DJI 4G settings switch */
(() => {
  'use strict';

  const clamp = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
  const lerp = (a, b, t) => a + (b - a) * t;
  const smoothstep = (a, b, x) => {
    const u = clamp((x - a) / Math.max(1e-9, b - a), 0, 1);
    return u * u * (3 - 2 * u);
  };
  const easeOutCubic = (x) => {
    const u = clamp(x);
    return 1 - (1 - u) ** 3;
  };

  function springEval(dt, stiffness = 380, damping = 25, mass = 1.0) {
    if (dt <= 0) return 0;
    const w0 = Math.sqrt(stiffness / mass);
    const zeta = damping / (2 * Math.sqrt(stiffness * mass));
    if (zeta < 1) {
      const wd = w0 * Math.sqrt(1 - zeta * zeta);
      const env = Math.exp(-zeta * w0 * dt);
      return 1 - env * (Math.cos(wd * dt) + ((zeta * w0) / wd) * Math.sin(wd * dt));
    }
    const env = Math.exp(-w0 * dt);
    return 1 - env * (1 + w0 * dt);
  }

  function mixColor(c1, c2, t) {
    const u = clamp(t);
    return `rgb(${Math.round(lerp(c1[0], c2[0], u))},${Math.round(lerp(c1[1], c2[1], u))},${Math.round(lerp(c1[2], c2[2], u))})`;
  }

  function roundRect(c, x, y, w, h, r) {
    const rr = Math.min(r, w * 0.5, h * 0.5);
    c.beginPath();
    c.moveTo(x + rr, y);
    c.arcTo(x + w, y, x + w, y + h, rr);
    c.arcTo(x + w, y + h, x, y + h, rr);
    c.arcTo(x, y + h, x, y, rr);
    c.arcTo(x, y, x + w, y, rr);
    c.closePath();
  }

  // ---------- Offline Web Audio Apple Switch Tactile Synthesizer (from sound.js) ----------
  const AppleSwitchAudio = (() => {
    let ctx = null;
    let noiseBuf = null;
    let enabled = true;
    let haptic = true;

    function createNoiseBuffer(c, durSec) {
      const len = Math.max(1, Math.floor(c.sampleRate * durSec));
      const buf = c.createBuffer(1, len, c.sampleRate);
      const data = buf.getChannelData(0);
      let seed = 1337;
      for (let i = 0; i < len; i++) {
        seed = (seed * 16807) % 2147483647;
        data[i] = ((seed - 1) / 2147483646) * 2 - 1;
      }
      return buf;
    }

    function ensureCtx() {
      if (!ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        ctx = new AC();
        noiseBuf = createNoiseBuffer(ctx, 0.2);
      }
      if (ctx.state === 'suspended') {
        ctx.resume().catch(() => {});
      }
      return ctx;
    }

    function play(isOn) {
      if (haptic && navigator.vibrate) {
        try {
          navigator.vibrate(isOn ? 10 : 7);
        } catch {}
      }
      if (!enabled) return;
      const c = ensureCtx();
      if (!c) return;

      const t0 = c.currentTime + 0.002;
      const out = c.createGain();
      out.gain.value = 0.22;
      if (c.createStereoPanner) {
        const pan = c.createStereoPanner();
        pan.pan.value = isOn ? 0.16 : -0.16;
        out.connect(pan);
        pan.connect(c.destination);
      } else {
        out.connect(c.destination);
      }

      // Crisp mechanical micro-click burst
      if (noiseBuf) {
        const src = c.createBufferSource();
        src.buffer = noiseBuf;
        const f = c.createBiquadFilter();
        f.type = 'bandpass';
        f.frequency.setValueAtTime(isOn ? 2400 : 1700, t0);
        f.Q.value = 2.2;
        const g = c.createGain();
        g.gain.setValueAtTime(0.0001, t0);
        g.gain.linearRampToValueAtTime(0.42, t0 + 0.003);
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.028);
        src.connect(f);
        f.connect(g);
        g.connect(out);
        src.start(t0);
        src.stop(t0 + 0.04);
      }

      // Warm damped body tone
      const osc = c.createOscillator();
      const og = c.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(isOn ? 520 : 390, t0);
      osc.frequency.exponentialRampToValueAtTime(isOn ? 220 : 165, t0 + 0.055);
      og.gain.setValueAtTime(0.0001, t0);
      og.gain.linearRampToValueAtTime(0.34, t0 + 0.005);
      og.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.055);
      osc.connect(og);
      og.connect(out);
      osc.start(t0);
      osc.stop(t0 + 0.065);
    }

    return {
      play,
      setEnabled(v) { enabled = !!v; },
      setHaptic(v) { haptic = !!v; },
      get enabled() { return enabled; },
    };
  })();

  window.AppleSwitchAudio = AppleSwitchAudio;

  // ---------- <apple-switch> Web Component ----------
  class AppleSwitchElement extends HTMLElement {
    static get observedAttributes() {
      return ['checked', 'disabled', 'loading', 'size', 'accent'];
    }

    constructor() {
      super();
      this._checked = false;
      this._disabled = false;
      this._loading = false;
      this._size = 'md'; // 'sm' | 'md' | 'lg'
      this._accent = 'green'; // 'green' | 'blue' | 'red'

      // Linear superposition spring timeline
      this._t = 0;
      this._lastNow = 0;
      this._events = []; // [{ press, snap, to }]
      this._pending = null;
      this._pointerId = null;
      this._raf = 0;
      this._initialized = false;

      this._canvas = document.createElement('canvas');
      this._ctx = this._canvas.getContext('2d');
    }

    connectedCallback() {
      if (!this._initialized) {
        this._initialized = true;
        this.setAttribute('role', 'switch');
        this.setAttribute('tabindex', '0');
        this.style.display = 'inline-flex';
        this.style.alignItems = 'center';
        this.style.justifyContent = 'center';
        this.style.verticalAlign = 'middle';
        this.style.userSelect = 'none';
        this.style.webkitUserSelect = 'none';
        this.style.touchAction = 'manipulation';
        this.style.cursor = 'pointer';
        this.style.flexShrink = '0';
        this.appendChild(this._canvas);

        this._bindEvents();
      }
      this._syncAttrs();
      this._resizeCanvas();
      this._drawFrame(performance.now());
    }

    disconnectedCallback() {
      if (this._raf) {
        cancelAnimationFrame(this._raf);
        this._raf = 0;
      }
    }

    attributeChangedCallback(name, oldVal, newVal) {
      if (oldVal === newVal) return;
      if (name === 'checked') {
        const next = newVal !== null && newVal !== 'false';
        if (next !== this._checked) {
          this.setChecked(next, { animate: this._initialized, silent: true });
        }
      } else if (name === 'disabled') {
        this._disabled = newVal !== null && newVal !== 'false';
        this.style.cursor = this._disabled ? 'not-allowed' : 'pointer';
        this.setAttribute('aria-disabled', String(this._disabled));
        this._requestDraw();
      } else if (name === 'loading') {
        this._loading = newVal !== null && newVal !== 'false';
        this._requestDraw();
      } else if (name === 'size') {
        this._size = newVal || 'md';
        this._resizeCanvas();
        this._requestDraw();
      } else if (name === 'accent') {
        this._accent = newVal || 'green';
        this._requestDraw();
      }
    }

    get checked() {
      return this._checked;
    }

    set checked(val) {
      const next = !!val;
      if (next !== this._checked) {
        this.setChecked(next, { animate: true, silent: true });
      }
    }

    get loading() {
      return this._loading;
    }

    set loading(val) {
      const next = !!val;
      if (next !== this._loading) {
        this._loading = next;
        if (next) this.setAttribute('loading', '');
        else this.removeAttribute('loading');
        this._requestDraw();
      }
    }

    get disabled() {
      return this._disabled;
    }

    set disabled(val) {
      const next = !!val;
      if (next !== this._disabled) {
        this._disabled = next;
        if (next) this.setAttribute('disabled', '');
        else this.removeAttribute('disabled');
        this._requestDraw();
      }
    }

    _syncAttrs() {
      this._checked = this.hasAttribute('checked') && this.getAttribute('checked') !== 'false';
      this._disabled = this.hasAttribute('disabled') && this.getAttribute('disabled') !== 'false';
      this._loading = this.hasAttribute('loading') && this.getAttribute('loading') !== 'false';
      this._size = this.getAttribute('size') || 'md';
      this._accent = this.getAttribute('accent') || 'green';
      this.setAttribute('aria-checked', String(this._checked));
      this.setAttribute('aria-disabled', String(this._disabled));
      if (this._checked) {
        this._events = [{ press: -10, snap: -10, to: 1 }];
      } else {
        this._events = [];
      }
    }

    _dims() {
      if (this._size === 'sm') return { cssW: 54, cssH: 34, pad: 5 };
      if (this._size === 'lg') return { cssW: 72, cssH: 44, pad: 6 };
      return { cssW: 62, cssH: 38, pad: 6 };
    }

    _resizeCanvas() {
      const { cssW, cssH } = this._dims();
      const dpr = Math.min(3, Math.max(1, window.devicePixelRatio || 1));
      this._canvas.style.width = `${cssW}px`;
      this._canvas.style.height = `${cssH}px`;
      this._canvas.width = Math.round(cssW * dpr);
      this._canvas.height = Math.round(cssH * dpr);
      this._dpr = dpr;
    }

    setChecked(next, { animate = true, silent = false } = {}) {
      this._checked = !!next;
      this.setAttribute('aria-checked', String(this._checked));
      if (this._checked) {
        if (!this.hasAttribute('checked')) this.setAttribute('checked', '');
      } else {
        if (this.hasAttribute('checked')) this.removeAttribute('checked');
      }

      if (!animate) {
        this._events = this._checked ? [{ press: -10, snap: -10, to: 1 }] : [];
        this._requestDraw();
        return;
      }

      const now = performance.now();
      if (!this._lastNow) this._lastNow = now;
      this._events.push({ press: this._t - 0.05, snap: this._t, to: this._checked ? 1 : 0 });
      this._pruneEvents();
      if (!silent) {
        AppleSwitchAudio.play(this._checked);
        this.dispatchEvent(new CustomEvent('change', { detail: { checked: this._checked }, bubbles: true }));
      }
      this._requestDraw();
    }

    _pruneEvents() {
      while (
        this._events.length >= 4 &&
        this._events[0].to === 1 &&
        this._events[1].to === 0 &&
        this._t - this._events[1].snap > 2.0
      ) {
        this._events.splice(0, 2);
      }
    }

    _bindEvents() {
      this.addEventListener('pointerdown', (e) => {
        if (this._disabled || this._loading) return;
        if (e.button !== undefined && e.button !== 0) return;
        e.stopPropagation();
        this._pointerId = e.pointerId;
        if (this.setPointerCapture) {
          try { this.setPointerCapture(e.pointerId); } catch {}
        }
        this._lastNow = performance.now();
        this._pending = { press: this._t, snap: this._t + 0.12, to: this._checked ? 0 : 1 };
        this._requestDraw();
      });

      const release = (commit) => (e) => {
        if (this._pointerId === null) return;
        if (e && e.pointerId !== undefined && e.pointerId !== this._pointerId) return;
        this._pointerId = null;
        const ev = this._pending;
        this._pending = null;
        if (commit && ev && !this._disabled && !this._loading) {
          ev.snap = this._t;
          this._checked = ev.to === 1;
          this.setAttribute('aria-checked', String(this._checked));
          if (this._checked) this.setAttribute('checked', '');
          else this.removeAttribute('checked');
          this._events.push(ev);
          this._pruneEvents();
          AppleSwitchAudio.play(this._checked);
          this.dispatchEvent(new CustomEvent('change', { detail: { checked: this._checked }, bubbles: true }));
        }
        this._requestDraw();
      };

      this.addEventListener('pointerup', release(true));
      this.addEventListener('pointercancel', release(false));

      this.addEventListener('keydown', (e) => {
        if (this._disabled || this._loading) return;
        if (e.key === ' ' || e.key === 'Enter') {
          e.preventDefault();
          this.setChecked(!this._checked, { animate: true, silent: false });
        }
      });
    }

    _evalSpringPos(events, t) {
      let pos = 0;
      for (let i = 0; i < events.length; i++) {
        const ev = events[i];
        if (t >= ev.snap) {
          pos += (ev.to === 1 ? 1 : -1) * springEval(t - ev.snap, 380, 25);
        }
      }
      return pos;
    }

    _requestDraw() {
      if (!this._raf) {
        this._lastNow = performance.now();
        this._raf = requestAnimationFrame((now) => this._tick(now));
      }
    }

    _tick(now) {
      this._raf = 0;
      const dt = Math.min(0.05, Math.max(0, (now - this._lastNow) / 1000));
      this._lastNow = now;
      this._t += dt;

      if (this._pending) {
        this._pending.snap = Math.max(this._pending.press + 0.11, this._t + 0.001);
      }

      const needsMore = this._drawFrame(now);
      if (needsMore) {
        this._raf = requestAnimationFrame((n) => this._tick(n));
      }
    }

    _drawFrame(now) {
      const c = this._ctx;
      if (!c) return false;
      const { cssW, cssH, pad } = this._dims();
      const dark = document.body.classList.contains('theme-dark');
      const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
      const position = reduced ? Number(this._checked) : clamp(this._evalSpringPos(this._events, this._t));
      const radius = cssH / 2 - pad;
      const x = cssH / 2 + (cssW - cssH) * position;
      c.save();
      c.scale(this._dpr || 1, this._dpr || 1);
      c.clearRect(0, 0, cssW, cssH);
      c.globalAlpha = this._disabled ? 0.5 : 1;
      c.fillStyle = this._checked ? (this.getAttribute('accent') === 'blue' ? '#0672da' : '#168347') : (dark ? '#626267' : '#ababaf');
      c.beginPath();
      c.roundRect(pad, pad, cssW - pad * 2, radius * 2, radius);
      c.fill();
      c.fillStyle = '#fff';
      c.beginPath();
      c.arc(x, cssH / 2, radius - 2, 0, Math.PI * 2);
      c.fill();
      if (this._loading) {
        const angle = reduced ? 0 : now / 150;
        c.strokeStyle = '#55555a';
        c.lineWidth = 2;
        c.beginPath();
        c.arc(x, cssH / 2, radius / 2, angle, angle + 4.5);
        c.stroke();
      }
      c.restore();
      const last = this._events.at(-1);
      return !reduced && (this._loading || (last && this._t - last.snap < 0.8));
    }
  }

  if (!customElements.get('apple-switch')) {
    customElements.define('apple-switch', AppleSwitchElement);
  }

  // Re-render switches when dark mode toggles
  window.refreshAllAppleSwitches = () => {
    document.querySelectorAll('apple-switch').forEach((el) => {
      if (typeof el._requestDraw === 'function') el._requestDraw();
    });
  };
})();
