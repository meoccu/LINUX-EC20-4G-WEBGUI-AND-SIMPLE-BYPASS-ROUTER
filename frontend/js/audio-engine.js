/**
 * Web Audio Engine for EC20 Liquid Glass Gateway:
 * - Authentic DTMF keypad dual-tones
 * - Gentle Apple-inspired Glass Marimba Ringtone
 * - Real-time Microphone Capture (AEC/NS/AGC) -> Int16 PCM WebSocket streaming
 * - Dual-color Liquid Waveform Visualizer during active calls
 */
(() => {
  'use strict';

  const DTMF_MAP = {
    '1': [697, 1209], '2': [697, 1336], '3': [697, 1477],
    '4': [770, 1209], '5': [770, 1336], '6': [770, 1477],
    '7': [852, 1209], '8': [852, 1336], '9': [852, 1477],
    '*': [941, 1209], '0': [941, 1336], '#': [941, 1477],
  };

  class LiquidAudioEngine {
    constructor() {
      this.ctx = null;
      this.ringTimer = null;
      this.mediaStream = null;
      this.processor = null;
      this.analyser = null;
      this.waveRaf = 0;
      this.waveCanvas = null;
      this.active = false;
      this.muted = false;
      this.nextPlayTime = 0;
    }

    _ensureCtx() {
      if (!this.ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        this.ctx = new AC();
      }
      if (this.ctx.state === 'suspended') {
        this.ctx.resume().catch(() => {});
      }
      return this.ctx;
    }

    playDTMF(key) {
      const pair = DTMF_MAP[key];
      if (!pair) return;
      const c = this._ensureCtx();
      if (!c) return;
      const t0 = c.currentTime;
      const g = c.createGain();
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.linearRampToValueAtTime(0.11, t0 + 0.008);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.14);
      g.connect(c.destination);
      pair.forEach((freq) => {
        const o = c.createOscillator();
        o.type = 'sine';
        o.frequency.value = freq;
        o.connect(g);
        o.start(t0);
        o.stop(t0 + 0.15);
      });
    }

    startRingtone() {
      this.stopRingtone();
      const chime = () => {
        const c = this._ensureCtx();
        if (!c) return;
        const notes = [587.33, 739.99, 880.0, 1174.66]; // D5 F#5 A5 D6 glass reflection chord
        const t0 = c.currentTime + 0.02;
        notes.forEach((f, i) => {
          const osc = c.createOscillator();
          const g = c.createGain();
          osc.type = 'sine';
          osc.frequency.value = f;
          const st = t0 + i * 0.11;
          g.gain.setValueAtTime(0.0001, st);
          g.gain.linearRampToValueAtTime(0.12, st + 0.015);
          g.gain.exponentialRampToValueAtTime(0.0001, st + 0.55);
          osc.connect(g);
          g.connect(c.destination);
          osc.start(st);
          osc.stop(st + 0.58);
        });
      };
      chime();
      this.ringTimer = setInterval(chime, 2200);
    }

    stopRingtone() {
      if (this.ringTimer) {
        clearInterval(this.ringTimer);
        this.ringTimer = null;
      }
    }

    speakVoicebox(text) {
      if ('speechSynthesis' in window) {
        try {
          window.speechSynthesis.cancel();
          const u = new SpeechSynthesisUtterance(text);
          u.lang = 'zh-CN';
          u.rate = 1.05;
          window.speechSynthesis.speak(u);
        } catch {}
      }
    }

    async startCallAudio(canvas, wsGetter, { noiseSuppress = true } = {}) {
      this.stopCallAudio();
      this.active = true;
      this.waveCanvas = canvas;
      const c = this._ensureCtx();

      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia && c) {
        try {
          this.mediaStream = await navigator.mediaDevices.getUserMedia({
            audio: {
              echoCancellation: noiseSuppress,
              noiseSuppression: noiseSuppress,
              autoGainControl: noiseSuppress,
              channelCount: 1,
            },
          });
          const src = c.createMediaStreamSource(this.mediaStream);
          this.analyser = c.createAnalyser();
          this.analyser.fftSize = 128;
          src.connect(this.analyser);

          // Downsample & stream 8kHz Int16 PCM over WebSocket when live
          const proc = c.createScriptProcessor(2048, 1, 1);
          proc.onaudioprocess = (e) => {
            if (!this.active || this.muted) return;
            const ws = wsGetter && wsGetter();
            if (!ws || ws.readyState !== WebSocket.OPEN) return;
            const input = e.inputBuffer.getChannelData(0);
            const ratio = Math.max(1, Math.round(c.sampleRate / 8000));
            const outLen = Math.floor(input.length / ratio);
            const pcm = new Int16Array(outLen);
            for (let i = 0; i < outLen; i++) {
              const s = Math.max(-1, Math.min(1, input[i * ratio]));
              pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
            }
            ws.send(pcm.buffer);
          };
          src.connect(proc);
          proc.connect(c.destination); // silent output path (no input copied to output)
          this.processor = proc;
        } catch (err) {
          console.warn('Mic unavailable (requires HTTPS or permission), falling back to visual waveform:', err);
        }
      }
      this._startWaveform();
    }

    playDownstreamPCM(arrayBuffer, sampleRate = 8000) {
      const c = this._ensureCtx();
      if (!c) return;
      const int16 = new Int16Array(arrayBuffer);
      if (!int16.length) return;
      const buf = c.createBuffer(1, int16.length, sampleRate);
      const ch = buf.getChannelData(0);
      for (let i = 0; i < int16.length; i++) {
        ch[i] = int16[i] / 32768;
      }
      const src = c.createBufferSource();
      src.buffer = buf;
      src.connect(c.destination);
      const now = c.currentTime;
      if (this.nextPlayTime < now || this.nextPlayTime - now > 0.35) {
        this.nextPlayTime = now + 0.04; // 40ms smooth jitter cushion
      }
      src.start(this.nextPlayTime);
      this.nextPlayTime += buf.duration;
    }

    _startWaveform() {
      const draw = (now) => {
        if (!this.active || !this.waveCanvas) return;
        const canvas = this.waveCanvas;
        const dpr = Math.min(2, window.devicePixelRatio || 1);
        const w = canvas.clientWidth || 280;
        const h = canvas.clientHeight || 68;
        if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
          canvas.width = Math.round(w * dpr);
          canvas.height = Math.round(h * dpr);
        }
        const ctx = canvas.getContext('2d');
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, w, h);

        let level = 0.25 + 0.18 * Math.sin(now * 0.004);
        if (this.analyser && !this.muted) {
          const data = new Uint8Array(this.analyser.frequencyBinCount);
          this.analyser.getByteFrequencyData(data);
          let sum = 0;
          for (let i = 0; i < data.length; i++) sum += data[i];
          level = Math.max(0.12, Math.min(1, sum / (data.length * 90)));
        } else if (this.muted) {
          level = 0.04;
        }

        const t = now * 0.0045;
        const drawWave = (amp, freq, phase, color, lw) => {
          ctx.beginPath();
          for (let x = 0; x <= w; x += 3) {
            const norm = x / w;
            const env = Math.sin(norm * Math.PI);
            const y = h / 2 + Math.sin(norm * freq + t + phase) * amp * env;
            if (x === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          }
          ctx.strokeStyle = color;
          ctx.lineWidth = lw;
          ctx.lineCap = 'round';
          ctx.stroke();
        };

        // Upstream cyan-emerald wave (self) + downstream violet-blue wave (remote EC20)
        drawWave(level * (h * 0.38), 10, 0, 'rgba(52, 199, 89, 0.85)', 2.8);
        drawWave((0.28 + 0.16 * Math.cos(now * 0.006)) * (h * 0.34), 13, 1.9, 'rgba(56, 189, 248, 0.72)', 2.2);
        drawWave(level * (h * 0.22), 18, 3.6, 'rgba(167, 139, 250, 0.5)', 1.5);

        this.waveRaf = requestAnimationFrame(draw);
      };
      this.waveRaf = requestAnimationFrame(draw);
    }

    stopCallAudio() {
      this.active = false;
      if (this.waveRaf) {
        cancelAnimationFrame(this.waveRaf);
        this.waveRaf = 0;
      }
      if (this.processor) {
        try { this.processor.disconnect(); } catch {}
        this.processor = null;
      }
      if (this.mediaStream) {
        this.mediaStream.getTracks().forEach((t) => t.stop());
        this.mediaStream = null;
      }
      this.analyser = null;
    }
  }

  window.LiquidAudio = new LiquidAudioEngine();
})();
