/* DJI 4G Desktop App — strictly DJI 4G only, zero demo/mock data */
(() => {
  'use strict';

  const OTP_TTL_SEC = 30;
  const state = {
    tab: 'dialer',
    settingsPage: 'root', // root | hardware | sms | privacy | appearance | logs | about
    telemetry: { connected: false, state: 'disconnected', status_text: '未检测到 DJI 4G 模块', usbnet_modes: [] },
    call: { phase: 'idle', phone: '', muted: false, held: false, hint: '' },
    settings: {
      auto_apn: true,
      manual_apn: '',
      theme_mode: 'system',
      privacy_mask: false,
      otp_radar_enabled: true,
      block_unknown_calls: false,
      block_overseas_calls: false,
      auto_clear_modem_sms: false,
    },
    sms: [],
    calls: [],
    blacklist: [],
    logs: [],
    dialInput: '',
    smsSearch: '',
    selectedPhone: '',
    callFilter: 'all', // all | in | out
    atInput: '',
    islandExpanded: false,
    callDtmfOpen: false,
    polling: false,
  };

  const $ = (sel, root = document) => root.querySelector(sel);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function toast(msg, kind = '') {
    const wrap = $('#toastWrap');
    const el = document.createElement('div');
    el.className = `toast ${kind}`;
    el.textContent = msg;
    wrap.appendChild(el);
    setTimeout(() => el.remove(), 3200);
  }

  async function api(path, opts = {}) {
    const init = {
      method: opts.method || 'GET',
      headers: opts.body !== undefined ? { 'Content-Type': 'application/json' } : {},
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    };
    const resp = await fetch(path, init);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || `请求失败 (${resp.status})`);
    }
    return data;
  }

  function applyTheme() {
    const mode = state.settings.theme_mode || 'system';
    const dark = mode === 'dark' || (mode === 'system' && matchMedia('(prefers-color-scheme: dark)').matches);
    document.body.classList.toggle('theme-dark', dark);
    if (window.refreshAllAppleSwitches) window.refreshAllAppleSwitches();
  }

  function maskPhone(p) {
    const s = String(p || '');
    if (!state.settings.privacy_mask) return s;
    return s.replace(/(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)/g, '$1****$2');
  }

  function maskId(v) {
    const s = String(v || '');
    if (!state.settings.privacy_mask || s.length < 10) return s || '—';
    return `${s.slice(0, 4)}${'*'.repeat(s.length - 8)}${s.slice(-4)}`;
  }

  function fmtTime(ts) {
    if (!ts) return '';
    const d = new Date(ts * 1000);
    const pad = (n) => String(n).padStart(2, '0');
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function fmtDur(sec) {
    const s = Number(sec || 0);
    if (s <= 0) return '未接通';
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m > 0 ? `${m}分${r}秒` : `${r}秒`;
  }

  function updateIsland() {
    const t = state.telemetry || {};
    const dot = $('#islandDot');
    dot.className = 'status-dot ' + (t.connected ? 'ok' : t.state === 'rejected_non_dji' ? 'err' : 'warn');
    const title = t.connected
      ? `${t.carrier || t.model || 'DJI 4G'}${t.band ? ' · ' + t.band : ''}`
      : (t.status_text || '未检测到 DJI 4G 模块');
    $('#islandTitle').textContent = title;
    $('#sidebarConn').textContent = t.connected ? (t.vid_pid || '已连接') : '未连接';
    const bars = Number(t.bars || 0);
    document.querySelectorAll('#islandBars span').forEach((el, idx) => {
      el.classList.toggle('on', t.connected && idx < bars);
    });
    $('#islandRsrp').textContent = t.rsrp !== undefined && t.rsrp !== null ? `${t.rsrp} dBm` : '—';
    $('#islandCsq').textContent = t.csq !== undefined && t.csq !== null ? String(t.csq) : '—';
    $('#islandSinr').textContent = t.sinr !== undefined && t.sinr !== null ? `${t.sinr} dB` : '—';
    $('#islandBand').textContent = t.band || '—';
    const sw = $('#islandRadioSwitch');
    if (sw && typeof sw.setChecked === 'function') {
      sw.disabled = !t.connected;
      sw.setChecked(Boolean(t.connected && t.radio_enabled), { animate: false, silent: true });
    }
    const island = $('#dynamicIsland');
    island.classList.toggle('expanded', state.islandExpanded);
    island.setAttribute('aria-expanded', String(state.islandExpanded));
    $('#islandDetail').hidden = !state.islandExpanded;
  }

  function updateNav() {
    document.querySelectorAll('.nav-item, .dock-item').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.tab === state.tab);
    });
  }

  function setTab(tab) {
    state.tab = tab;
    if (tab !== 'settings') state.settingsPage = 'root';
    updateNav();
    render();
    if (tab === 'sms') refreshSms();
    if (tab === 'calls') refreshCalls();
    if (tab === 'settings') {
      refreshBlacklist();
      refreshLogs();
    }
  }

  async function refreshStatus() {
    if (state.polling) return;
    state.polling = true;
    try {
      const data = await api('/api/status');
      state.telemetry = data.telemetry || state.telemetry;
      state.call = data.call || state.call;
      state.settings = { ...state.settings, ...(data.settings || {}) };
      applyTheme();
      updateIsland();
      renderCallOverlay();
      if (state.tab === 'network' || (state.tab === 'settings' && state.settingsPage === 'hardware')) {
        render();
      }
    } catch {
      // keep last state quietly
    } finally {
      state.polling = false;
    }
  }

  async function refreshSms() {
    try {
      const data = await api('/api/sms');
      state.sms = data.messages || [];
      if (state.tab === 'sms') render();
    } catch (e) {
      toast(e.message, 'err');
    }
  }

  async function refreshCalls() {
    try {
      const data = await api('/api/calls');
      state.calls = data.calls || [];
      if (state.tab === 'calls') render();
    } catch (e) {
      toast(e.message, 'err');
    }
  }

  async function refreshBlacklist() {
    try {
      const data = await api('/api/blacklist');
      state.blacklist = data.blacklist || [];
      if (state.tab === 'settings' && state.settingsPage === 'privacy') render();
    } catch (e) {
      toast(e.message, 'err');
    }
  }

  async function refreshLogs() {
    try {
      const data = await api('/api/logs');
      state.logs = data.logs || [];
      if (state.tab === 'settings' && state.settingsPage === 'logs') render();
    } catch {
      // noop
    }
  }

  async function updateSetting(key, value) {
    const data = await api('/api/settings', { method: 'POST', body: { key, value } });
    state.settings = data.settings || state.settings;
    applyTheme();
  }

  function showModal({ title, bodyHtml, confirmText = '确定', confirmClass = 'blue', onConfirm, showCancel = true }) {
    const host = $('#modalHost');
    host.innerHTML = `
      <div class="modal-backdrop" id="activeModal">
        <div class="modal-card" role="dialog" aria-modal="true">
          <h3 class="modal-title">${esc(title)}</h3>
          <div class="modal-body">${bodyHtml}</div>
          <div class="modal-foot">
            ${showCancel ? '<button class="glass-pill-btn" id="modalCancel" type="button">取消</button>' : ''}
            <button class="glass-pill-btn ${confirmClass}" id="modalConfirm" type="button">${esc(confirmText)}</button>
          </div>
        </div>
      </div>`;
    const close = () => { host.innerHTML = ''; };
    $('#activeModal').addEventListener('click', (e) => { if (e.target.id === 'activeModal') close(); });
    const cancelBtn = $('#modalCancel');
    if (cancelBtn) cancelBtn.addEventListener('click', close);
    $('#modalConfirm').addEventListener('click', async () => {
      if (!onConfirm) { close(); return; }
      const keepOpen = await onConfirm(close);
      if (keepOpen !== true) close();
    });
  }

  function renderCallOverlay() {
    const host = $('#callHost');
    const c = state.call;
    if (!c || c.phase === 'idle') {
      host.innerHTML = '';
      state.callDtmfOpen = false;
      return;
    }
    const phaseLabel = { dialing: '正在呼叫…', ringing: '来电振铃', active: '通话中' }[c.phase] || c.phase;
    host.innerHTML = `
      <div class="call-overlay">
        <div style="text-align:center">
          <div class="call-peer">${esc(maskPhone(c.phone))}</div>
          <div class="call-phase">${esc(c.hint || phaseLabel)}</div>
        </div>
        ${state.callDtmfOpen ? `
          <div class="keypad-grid" id="dtmfGrid">
            ${['1','2','3','4','5','6','7','8','9','*','0','#'].map((d) => `<button class="keypad-btn" style="background:rgba(255,255,255,0.16);color:#fff" data-dtmf="${d}" type="button"><span class="num">${d}</span></button>`).join('')}
          </div>` : `
          <div class="call-controls">
            <button class="call-ctrl-btn ${c.muted ? 'active' : ''}" id="callMuteBtn" type="button">
              <div class="call-ctrl-circle">静</div>
              <span>${c.muted ? '已静音' : '静音'}</span>
            </button>
            <button class="call-ctrl-btn" id="callDtmfBtn" type="button">
              <div class="call-ctrl-circle">#</div>
              <span>按键</span>
            </button>
            <button class="call-ctrl-btn ${c.held ? 'active' : ''}" id="callHoldBtn" type="button">
              <div class="call-ctrl-circle">暂</div>
              <span>${c.held ? '已保持' : '保持'}</span>
            </button>
          </div>`}
        <button class="hangup-btn" id="callHangupBtn" type="button" aria-label="挂断">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="currentColor"><path d="M12 9c-1.6 0-3.15.25-4.6.72v3.1c0 .39-.23.74-.56.9-.98.49-1.87 1.12-2.66 1.85-.18.18-.43.28-.7.28-.28 0-.53-.11-.71-.29L.29 13.08a.996.996 0 0 1 0-1.41C3.34 8.77 7.46 7 12 7s8.66 1.77 11.71 4.67c.39.39.39 1.02 0 1.41l-2.48 2.48c-.18.18-.43.29-.71.29s-.52-.11-.7-.28a11.27 11.27 0 0 0-2.67-1.85.996.996 0 0 1-.56-.9v-3.1C15.15 9.25 13.6 9 12 9z"/></svg>
        </button>
      </div>`;
    $('#callHangupBtn').onclick = async () => {
      try {
        const res = await api('/api/call/hangup', { method: 'POST' });
        state.call = res.call;
        renderCallOverlay();
        refreshCalls();
      } catch (e) { toast(e.message, 'err'); }
    };
    const muteBtn = $('#callMuteBtn');
    if (muteBtn) muteBtn.onclick = async () => {
      try { state.call = (await api('/api/call/mute', { method: 'POST' })).call; renderCallOverlay(); }
      catch (e) { toast(e.message, 'err'); }
    };
    const holdBtn = $('#callHoldBtn');
    if (holdBtn) holdBtn.onclick = async () => {
      try { state.call = (await api('/api/call/hold', { method: 'POST' })).call; renderCallOverlay(); }
      catch (e) { toast(e.message, 'err'); }
    };
    const dtmfBtn = $('#callDtmfBtn');
    if (dtmfBtn) dtmfBtn.onclick = () => { state.callDtmfOpen = true; renderCallOverlay(); };
    document.querySelectorAll('#dtmfGrid [data-dtmf]').forEach((btn) => {
      btn.onclick = async () => {
        try { await api('/api/call/dtmf', { method: 'POST', body: { digit: btn.dataset.dtmf } }); }
        catch (e) { toast(e.message, 'err'); }
      };
    });
  }

  /* ---------- Render Views ---------- */
  function renderDialer(root) {
    const t = state.telemetry;
    const keys = [
      ['1', ''], ['2', 'ABC'], ['3', 'DEF'],
      ['4', 'GHI'], ['5', 'JKL'], ['6', 'MNO'],
      ['7', 'PQRS'], ['8', 'TUV'], ['9', 'WXYZ'],
      ['*', ''], ['0', '+'], ['#', ''],
    ];
    root.innerHTML = `
      <div class="page-header">
        <h1 class="page-title">拨号</h1>
        <span class="badge ${t.connected ? 'ok' : 'warn'}">${t.connected ? esc(t.model || 'DJI 4G') : '未连接'}</span>
      </div>
      ${t.connected && !t.has_usb_audio ? '<div class="notice-bar">当前模组未暴露 USB Audio Class (0x01) 音频接口，拨号仅执行 AT 信令控制，不提供伪造通话音频。</div>' : ''}
      ${!t.connected ? '<div class="notice-bar err">未检测到已连接的 DJI 4G 模块（2ca3:4006 / QDC507）。插入后点击顶部药丸岛「重连检测」。</div>' : ''}
      <div class="glass-card dialer-card">
        <div class="dial-display ${state.dialInput ? '' : 'placeholder'}" id="dialDisplay">${state.dialInput ? esc(state.dialInput) : '输入号码'}</div>
        <div class="keypad-grid">
          ${keys.map(([k, sub]) => `<button class="keypad-btn" data-key="${k}" type="button"><span class="num">${k}</span><span class="sub">${sub}</span></button>`).join('')}
        </div>
        <div class="dial-actions">
          <button class="call-btn" id="dialGoBtn" type="button" aria-label="拨打" ${!state.dialInput ? 'disabled' : ''}>
            <svg width="28" height="28" viewBox="0 0 24 24" fill="currentColor"><path d="M6.62 10.79a15.05 15.05 0 0 0 6.59 6.59l2.2-2.2a1 1 0 0 1 1.01-.24c1.12.37 2.33.57 3.58.57a1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1.02l-2.2 2.2z"/></svg>
          </button>
          <button class="backspace-btn" id="dialBackBtn" type="button" aria-label="退格" ${!state.dialInput ? 'hidden' : ''}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 4H8l-7 8 7 8h13a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2z"/><path d="m18 9-6 6M12 9l6 6"/></svg>
          </button>
        </div>
      </div>`;
    let pressTimer = null;
    root.querySelectorAll('[data-key]').forEach((btn) => {
      const k = btn.dataset.key;
      if (k === '0') {
        btn.addEventListener('pointerdown', () => {
          pressTimer = setTimeout(() => { pressTimer = 'done'; state.dialInput += '+'; renderDialer(root); }, 450);
        });
        btn.addEventListener('pointerup', () => {
          if (pressTimer && pressTimer !== 'done') { clearTimeout(pressTimer); state.dialInput += '0'; renderDialer(root); }
          pressTimer = null;
        });
        btn.addEventListener('pointerleave', () => { if (pressTimer && pressTimer !== 'done') clearTimeout(pressTimer); pressTimer = null; });
      } else {
        btn.onclick = () => { state.dialInput += k; renderDialer(root); };
      }
    });
    const back = $('#dialBackBtn', root);
    if (back) back.onclick = () => { state.dialInput = state.dialInput.slice(0, -1); renderDialer(root); };
    $('#dialGoBtn', root).onclick = async () => {
      try {
        const res = await api('/api/call/dial', { method: 'POST', body: { phone: state.dialInput } });
        state.call = res.call;
        renderCallOverlay();
      } catch (e) { toast(e.message, 'err'); }
    };
  }

  function buildThreads() {
    const map = new Map();
    const q = state.smsSearch.trim().toLowerCase();
    for (const m of state.sms) {
      if (q && !m.phone.toLowerCase().includes(q) && !m.body.toLowerCase().includes(q)) continue;
      if (!map.has(m.phone)) {
        map.set(m.phone, { phone: m.phone, latest: m, unread: 0, messages: [] });
      }
      const th = map.get(m.phone);
      th.messages.push(m);
      if (m.incoming && !m.is_read) th.unread += 1;
    }
    return Array.from(map.values()).map((th) => {
      th.messages.sort((a, b) => a.created_at - b.created_at);
      return th;
    });
  }

  function openNewSmsModal(prefillPhone = '', prefillBody = '') {
    showModal({
      title: '新建短信',
      confirmText: '发送',
      bodyHtml: `
        <div class="stack">
          <input class="glass-input" id="newSmsPhone" placeholder="接收号码" value="${esc(prefillPhone)}" />
          <textarea class="glass-textarea" id="newSmsBody" rows="4" placeholder="支持中文（UCS-2 PDU 编码）">${esc(prefillBody)}</textarea>
        </div>`,
      onConfirm: async () => {
        const phone = $('#newSmsPhone').value.trim();
        const body = $('#newSmsBody').value.trim();
        if (!phone || !body) { toast('请填写号码与短信内容', 'err'); return true; }
        try {
          await api('/api/sms/send', { method: 'POST', body: { phone, body } });
          toast('短信已提交', 'ok');
          state.selectedPhone = phone;
          await refreshSms();
        } catch (e) {
          toast(e.message, 'err');
          return true; // keep draft open on failure
        }
      },
    });
  }

  function renderSms(root) {
    const nowSec = Math.floor(Date.now() / 1000);
    const radarItems = state.settings.otp_radar_enabled
      ? state.sms.filter((m) => m.incoming && m.otp_code && !m.radar_dismissed && (nowSec - m.created_at) < OTP_TTL_SEC)
      : [];
    const threads = buildThreads();
    const active = threads.find((th) => th.phone === state.selectedPhone) || threads[0] || null;
    if (active) state.selectedPhone = active.phone;

    root.innerHTML = `
      <div class="page-header">
        <h1 class="page-title">信息</h1>
        <div class="page-actions">
          <button class="glass-pill-btn sm" id="smsPollBtn" type="button">拉取短信</button>
          <button class="glass-pill-btn sm blue" id="smsNewBtn" type="button">新建</button>
        </div>
      </div>
      ${radarItems.length ? `
        <div class="radar-card">
          <div class="radar-head">
            <span>验证码雷达（30 秒自动移出，不删除原短信）</span>
            <span>${radarItems.length} 条</span>
          </div>
          ${radarItems.map((it) => {
            const left = Math.max(0, OTP_TTL_SEC - (nowSec - it.created_at));
            return `<div class="radar-item">
              <div>
                <div style="font-size:11px;color:var(--text-muted)">${esc(it.otp_source || maskPhone(it.phone))} · ${left}s</div>
                <div class="radar-code">${esc(it.otp_code)}</div>
              </div>
              <div class="inline-row">
                <button class="glass-pill-btn sm blue" data-copy="${esc(it.otp_code)}" type="button">复制</button>
                <button class="glass-pill-btn sm" data-dismiss="${it.id}" type="button">移出</button>
              </div>
            </div>`;
          }).join('')}
        </div>` : ''}
      <div class="inline-row" style="margin-bottom:12px">
        <input class="glass-input" id="smsSearchInput" placeholder="搜索号码或短信内容" value="${esc(state.smsSearch)}" />
      </div>
      <div class="sms-split">
        <div class="glass-card">
          ${threads.length ? threads.map((th) => `
            <div class="thread-item ${active && active.phone === th.phone ? 'active' : ''}" data-thread="${esc(th.phone)}">
              <div class="thread-top">
                <span class="thread-phone">${th.unread ? '<span class="unread-dot"></span>' : ''}${esc(maskPhone(th.phone))}</span>
                <span class="thread-time">${fmtTime(th.latest.created_at)}</span>
              </div>
              <div class="thread-snippet">${esc(th.latest.body)}</div>
            </div>`).join('') : '<div class="empty-state">暂无短信</div>'}
        </div>
        <div class="glass-card" style="display:flex;flex-direction:column">
          ${active ? `
            <div class="list-row" style="border-bottom:1px solid var(--glass-border)">
              <div class="row-title">${esc(maskPhone(active.phone))}</div>
              <div class="inline-row">
                <button class="glass-pill-btn sm" id="threadReplyBtn" type="button">回复</button>
                <button class="glass-pill-btn sm danger" id="threadDelBtn" type="button">删除会话</button>
              </div>
            </div>
            <div class="bubble-area">
              ${active.messages.map((m) => `
                <div class="bubble ${m.incoming ? 'in' : 'out'}">
                  <div>${esc(m.body)}</div>
                  <div class="bubble-time">${fmtTime(m.created_at)}${m.incoming ? '' : ' · ' + esc(m.status)}</div>
                </div>`).join('')}
            </div>` : '<div class="empty-state" style="margin:auto">选择左侧会话查看详情</div>'}
        </div>
      </div>`;

    $('#smsNewBtn', root).onclick = () => openNewSmsModal();
    $('#smsPollBtn', root).onclick = async () => {
      try {
        const res = await api('/api/sms/poll', { method: 'POST' });
        state.sms = res.messages || [];
        toast(`已同步，新增 ${res.added || 0} 条`, 'ok');
        render();
      } catch (e) { toast(e.message, 'err'); }
    };
    const search = $('#smsSearchInput', root);
    search.oninput = (e) => { state.smsSearch = e.target.value; renderSms(root); const el = $('#smsSearchInput', root); el.focus(); el.setSelectionRange(el.value.length, el.value.length); };
    root.querySelectorAll('[data-copy]').forEach((b) => {
      b.onclick = async () => {
        try { await navigator.clipboard.writeText(b.dataset.copy); toast('验证码已复制', 'ok'); }
        catch { toast('复制失败', 'err'); }
      };
    });
    root.querySelectorAll('[data-dismiss]').forEach((b) => {
      b.onclick = async () => {
        await api(`/api/sms/${b.dataset.dismiss}/dismiss-radar`, { method: 'POST' });
        refreshSms();
      };
    });
    root.querySelectorAll('[data-thread]').forEach((el) => {
      el.onclick = async () => {
        state.selectedPhone = el.dataset.thread;
        await api(`/api/sms/read/${encodeURIComponent(state.selectedPhone)}`, { method: 'POST' });
        refreshSms();
      };
    });
    const reply = $('#threadReplyBtn', root);
    if (reply) reply.onclick = () => openNewSmsModal(active.phone);
    const del = $('#threadDelBtn', root);
    if (del) del.onclick = () => showModal({
      title: '删除会话',
      bodyHtml: `确定删除与 <b>${esc(maskPhone(active.phone))}</b> 的全部短信记录？`,
      confirmText: '删除',
      confirmClass: 'danger',
      onConfirm: async () => {
        await api('/api/sms/delete-threads', { method: 'POST', body: { phones: [active.phone] } });
        state.selectedPhone = '';
        await refreshSms();
      },
    });
  }

  function renderCalls(root) {
    const filtered = state.calls.filter((c) => state.callFilter === 'all' || c.direction === state.callFilter);
    root.innerHTML = `
      <div class="page-header">
        <h1 class="page-title">最近通话</h1>
        <div class="seg-ctrl">
          ${[['all', '全部'], ['in', '呼入'], ['out', '呼出']].map(([k, lb]) => `<button class="seg-btn ${state.callFilter === k ? 'active' : ''}" data-filter="${k}" type="button">${lb}</button>`).join('')}
        </div>
      </div>
      <div class="glass-card">
        ${filtered.length ? filtered.map((c) => `
          <div class="list-row">
            <div class="row-main">
              <div class="row-title">${esc(maskPhone(c.phone))}</div>
              <div class="row-sub">${c.direction === 'in' ? '呼入' : '呼出'} · ${fmtDur(c.duration_sec)} · ${fmtTime(c.created_at)}${c.note ? ' · ' + esc(c.note) : ''}</div>
            </div>
            <div class="inline-row">
              <button class="glass-pill-btn sm primary" data-redial="${esc(c.phone)}" type="button">重拨</button>
              <button class="glass-pill-btn sm danger" data-delcall="${c.id}" type="button">删除</button>
            </div>
          </div>`).join('') : '<div class="empty-state">暂无通话记录</div>'}
      </div>`;
    root.querySelectorAll('[data-filter]').forEach((b) => {
      b.onclick = () => { state.callFilter = b.dataset.filter; renderCalls(root); };
    });
    root.querySelectorAll('[data-redial]').forEach((b) => {
      b.onclick = () => { state.dialInput = b.dataset.redial; setTab('dialer'); };
    });
    root.querySelectorAll('[data-delcall]').forEach((b) => {
      b.onclick = async () => {
        await api('/api/calls/delete', { method: 'POST', body: { ids: [Number(b.dataset.delcall)] } });
        refreshCalls();
      };
    });
  }

  function renderNetwork(root) {
    const t = state.telemetry;
    const modes = t.usbnet_modes || [];
    root.innerHTML = `
      <div class="page-header">
        <h1 class="page-title">网络</h1>
        <button class="glass-pill-btn sm" id="netRescanBtn" type="button">刷新检测</button>
      </div>
      <div class="metric-grid">
        <div class="metric-box"><div class="k">运营商</div><div class="v">${esc(t.carrier || '—')}</div></div>
        <div class="metric-box"><div class="k">RSRP</div><div class="v">${t.rsrp != null ? `${t.rsrp} dBm` : '—'}</div></div>
        <div class="metric-box"><div class="k">SINR</div><div class="v">${t.sinr != null ? `${t.sinr} dB` : '—'}</div></div>
        <div class="metric-box"><div class="k">频段</div><div class="v">${esc(t.band || '—')}</div></div>
      </div>
      <div class="group-label">蜂窝控制</div>
      <div class="glass-card">
        <div class="list-row">
          <div class="row-main">
            <div class="row-title">蜂窝射频 (AT+CFUN)</div>
            <div class="row-sub">${t.connected ? (t.radio_enabled ? '已开启' : '飞行模式') : '模组未连接'}</div>
          </div>
          <apple-switch id="netRadioSwitch" size="md"></apple-switch>
        </div>
        <div class="list-row">
          <div class="row-main">
            <div class="row-title">APN 接入点</div>
            <div class="row-sub">当前: ${esc(t.apn || '未读取')}</div>
          </div>
          <div class="inline-row">
            <button class="glass-pill-btn sm" id="netAutoApnBtn" type="button">自适应</button>
            <button class="glass-pill-btn sm blue" id="netManualApnBtn" type="button">手动设置</button>
          </div>
        </div>
      </div>
      <div class="group-label">USB 网卡模式（AT+QCFG="usbnet"）</div>
      <div class="glass-card">
        ${modes.map((m) => `
          <div class="list-row">
            <div class="row-main">
              <div class="row-title">${esc(m.title)} ${t.usbnet_mode === m.code ? '<span class="badge ok">当前</span>' : ''}</div>
              <div class="row-sub">${esc(m.summary)}</div>
            </div>
            <button class="glass-pill-btn sm ${t.usbnet_mode === m.code ? '' : 'blue'}" data-usbmode="${m.code}" data-usbtitle="${esc(m.title)}" type="button" ${t.usbnet_mode === m.code ? 'disabled' : ''}>切换</button>
          </div>`).join('')}
      </div>`;

    const sw = $('#netRadioSwitch', root);
    sw.disabled = !t.connected;
    sw.setChecked(Boolean(t.connected && t.radio_enabled), { animate: false, silent: true });
    sw.addEventListener('change', async (e) => {
      try {
        await api('/api/modem/radio', { method: 'POST', body: { key: 'radio', value: e.detail.checked } });
        toast(e.detail.checked ? '已开启射频' : '已进入飞行模式', 'ok');
        await refreshStatus();
      } catch (err) {
        sw.setChecked(!e.detail.checked, { animate: false, silent: true });
        toast(err.message, 'err');
      }
    });
    $('#netRescanBtn', root).onclick = async () => {
      const res = await api('/api/modem/rescan', { method: 'POST' });
      state.telemetry = res.telemetry;
      updateIsland();
      render();
      toast(res.connected ? '已检测到 DJI 4G' : (res.telemetry.status_text || '未检测到模组'), res.connected ? 'ok' : '');
    };
    $('#netAutoApnBtn', root).onclick = async () => {
      try { const res = await api('/api/modem/apn-auto', { method: 'POST' }); toast(res.message, 'ok'); await refreshStatus(); }
      catch (e) { toast(e.message, 'err'); }
    };
    $('#netManualApnBtn', root).onclick = () => showModal({
      title: '手动设置 APN',
      bodyHtml: `<input class="glass-input" id="apnInput" placeholder="例如 cmnet / 3gnet / ctnet" value="${esc(t.apn || state.settings.manual_apn || '')}" />`,
      onConfirm: async () => {
        const apn = $('#apnInput').value.trim();
        if (!apn) return true;
        try { await api('/api/modem/apn', { method: 'POST', body: { apn } }); toast(`已写入 APN: ${apn}`, 'ok'); await refreshStatus(); }
        catch (e) { toast(e.message, 'err'); return true; }
      },
    });
    root.querySelectorAll('[data-usbmode]').forEach((btn) => {
      btn.onclick = () => {
        const code = Number(btn.dataset.usbmode);
        const title = btn.dataset.usbtitle;
        showModal({
          title: '切换 USB 模式确认',
          confirmText: '确认写入 NVRAM',
          confirmClass: 'danger',
          bodyHtml: `将执行 <code>AT+QCFG="usbnet",${code}</code> 切换至 <b>${esc(title)}</b>。该操作会写入模组 NVRAM 并触发 USB 重新枚举，期间连接会短暂断开。`,
          onConfirm: async () => {
            try {
              const res = await api('/api/modem/usbnet', { method: 'POST', body: { mode: code } });
              toast(res.message, 'ok');
              setTimeout(refreshStatus, 2500);
            } catch (e) { toast(e.message, 'err'); }
          },
        });
      };
    });
  }

  function renderSettings(root) {
    const p = state.settingsPage;
    if (p === 'root') {
      const rows = [
        ['hardware', '硬件设置', '模组型号、IMEI / ICCID、USB 传输与重启'],
        ['sms', '短信与验证码', '验证码雷达与模组短信清理'],
        ['privacy', '隐私与黑名单', '敏感号码脱敏与拦截列表'],
        ['appearance', '外观与数据', '浅色 / 深色主题与 JSON 备份导出'],
        ['logs', 'AT 终端与日志', '直发 AT 指令与运行日志'],
        ['about', '关于本机', '版本、作者与许可协议'],
      ];
      root.innerHTML = `
        <div class="page-header"><h1 class="page-title">设置</h1></div>
        <div class="glass-card">
          ${rows.map(([id, title, sub]) => `
            <div class="list-row row-clickable" data-spage="${id}">
              <div class="row-main"><div class="row-title">${title}</div><div class="row-sub">${sub}</div></div>
              <span class="chevron">›</span>
            </div>`).join('')}
        </div>`;
      root.querySelectorAll('[data-spage]').forEach((el) => {
        el.onclick = () => {
          state.settingsPage = el.dataset.spage;
          renderSettings(root);
          if (state.settingsPage === 'privacy') refreshBlacklist();
          if (state.settingsPage === 'logs') refreshLogs();
        };
      });
      return;
    }

    const backHead = (title, right = '') => `
      <div class="page-header">
        <div class="inline-row">
          <button class="glass-pill-btn sm" id="spageBack" type="button">‹ 设置</button>
          <h1 class="page-title" style="font-size:22px">${title}</h1>
        </div>
        ${right}
      </div>`;

    if (p === 'hardware') {
      const t = state.telemetry;
      root.innerHTML = `${backHead('硬件设置', '<button class="glass-pill-btn sm" id="hwRescan" type="button">重连检测</button>')}
        <div class="glass-card">
          <div class="list-row"><div class="row-title">连接状态</div><div class="row-value">${esc(t.status_text || '未连接')}</div></div>
          <div class="list-row"><div class="row-title">模组型号</div><div class="row-value">${esc(t.model || '—')}</div></div>
          <div class="list-row"><div class="row-title">固件版本</div><div class="row-value">${esc(t.firmware || '—')}</div></div>
          <div class="list-row"><div class="row-title">USB VID:PID</div><div class="row-value">${esc(t.vid_pid || '—')}</div></div>
          <div class="list-row"><div class="row-title">传输通道</div><div class="row-value">${esc(t.transport ? `${t.transport} (${t.port_info})` : '—')}</div></div>
          <div class="list-row"><div class="row-title">IMEI</div><div class="row-value">${esc(maskId(t.imei))}</div></div>
          <div class="list-row"><div class="row-title">ICCID</div><div class="row-value">${esc(maskId(t.iccid))}</div></div>
          <div class="list-row"><div class="row-title">USB 音频 (UAC)</div><div class="row-value">${t.has_usb_audio ? '已检测' : '未开放'}</div></div>
        </div>
        <div class="group-label">模组电源</div>
        <div class="glass-card"><div class="list-row">
          <div class="row-main"><div class="row-title">重启 DJI 4G 模组</div><div class="row-sub">发送 AT+CFUN=1,1</div></div>
          <button class="glass-pill-btn sm danger" id="hwRebootBtn" type="button">重启模组</button>
        </div></div>`;
      $('#hwRescan', root).onclick = async () => { await api('/api/modem/rescan', { method: 'POST' }); refreshStatus(); };
      $('#hwRebootBtn', root).onclick = () => showModal({
        title: '重启模组',
        bodyHtml: '确认发送 <code>AT+CFUN=1,1</code> 重启 DJI 4G 模块？',
        confirmText: '确认重启',
        confirmClass: 'danger',
        onConfirm: async () => {
          try { await api('/api/modem/reboot', { method: 'POST' }); toast('已发送重启指令', 'ok'); }
          catch (e) { toast(e.message, 'err'); }
        },
      });
    } else if (p === 'sms') {
      root.innerHTML = `${backHead('短信与验证码')}
        <div class="glass-card">
          <div class="list-row">
            <div class="row-main"><div class="row-title">验证码雷达</div><div class="row-sub">顶部置顶 30 秒后自动移出，不删除原短信</div></div>
            <apple-switch id="swOtp" size="md"></apple-switch>
          </div>
          <div class="list-row">
            <div class="row-main"><div class="row-title">拉取后清理模组内短信</div><div class="row-sub">读取并保存后执行 AT+CMGD</div></div>
            <apple-switch id="swClearSms" size="md"></apple-switch>
          </div>
        </div>`;
      bindSettingSwitch('#swOtp', 'otp_radar_enabled', root);
      bindSettingSwitch('#swClearSms', 'auto_clear_modem_sms', root);
    } else if (p === 'privacy') {
      root.innerHTML = `${backHead('隐私与黑名单')}
        <div class="glass-card">
          <div class="list-row">
            <div class="row-main"><div class="row-title">敏感信息脱敏</div><div class="row-sub">隐藏手机号中间四位与 IMEI/ICCID</div></div>
            <apple-switch id="swMask" size="md"></apple-switch>
          </div>
        </div>
        <div class="group-label">黑名单拦截</div>
        <div class="glass-card card-pad stack" style="margin-bottom:12px">
          <div class="inline-row">
            <input class="glass-input" id="blPattern" placeholder="号码或前缀（支持末尾 *）" />
            <input class="glass-input" id="blLabel" placeholder="备注（可选）" style="max-width:160px" />
            <button class="glass-pill-btn blue" id="blAddBtn" type="button">添加</button>
          </div>
        </div>
        <div class="glass-card">
          ${state.blacklist.length ? state.blacklist.map((b) => `
            <div class="list-row">
              <div class="row-main"><div class="row-title">${esc(b.pattern)}</div><div class="row-sub">${esc(b.label || '黑名单规则')}</div></div>
              <button class="glass-pill-btn sm danger" data-delbl="${b.id}" type="button">移除</button>
            </div>`).join('') : '<div class="empty-state">暂无黑名单规则</div>'}
        </div>`;
      bindSettingSwitch('#swMask', 'privacy_mask', root);
      $('#blAddBtn', root).onclick = async () => {
        const pattern = $('#blPattern', root).value.trim();
        const label = $('#blLabel', root).value.trim();
        if (!pattern) return toast('请输入号码或前缀', 'err');
        try {
          const res = await api('/api/blacklist', { method: 'POST', body: { pattern, label } });
          state.blacklist = res.blacklist || [];
          renderSettings(root);
        } catch (e) { toast(e.message, 'err'); }
      };
      root.querySelectorAll('[data-delbl]').forEach((btn) => {
        btn.onclick = async () => {
          const res = await api(`/api/blacklist/${btn.dataset.delbl}`, { method: 'DELETE' });
          state.blacklist = res.blacklist || [];
          renderSettings(root);
        };
      });
    } else if (p === 'appearance') {
      root.innerHTML = `${backHead('外观与数据')}
        <div class="glass-card">
          <div class="list-row">
            <div class="row-main"><div class="row-title">外观主题</div><div class="row-sub">支持浅色、深色或跟随系统</div></div>
            <div class="seg-ctrl">
              ${[['system', '跟随系统'], ['light', '浅色'], ['dark', '深色']].map(([k, lb]) => `<button class="seg-btn ${state.settings.theme_mode === k ? 'active' : ''}" data-theme="${k}" type="button">${lb}</button>`).join('')}
            </div>
          </div>
          <div class="list-row">
            <div class="row-main"><div class="row-title">导出全部数据</div><div class="row-sub">下载短信、通话记录、黑名单与设置的 JSON 备份</div></div>
            <button class="glass-pill-btn sm blue" id="exportBtn" type="button">导出 JSON</button>
          </div>
        </div>`;
      root.querySelectorAll('[data-theme]').forEach((btn) => {
        btn.onclick = async () => {
          await updateSetting('theme_mode', btn.dataset.theme);
          renderSettings(root);
        };
      });
      $('#exportBtn', root).onclick = () => { window.location.href = '/api/export'; };
    } else if (p === 'logs') {
      root.innerHTML = `${backHead('AT 终端与日志', '<button class="glass-pill-btn sm" id="logClearBtn" type="button">清空日志</button>')}
        <div class="glass-card card-pad stack" style="margin-bottom:12px">
          <div class="inline-row">
            <input class="glass-input" id="atCmdInput" placeholder="输入 AT 指令，例如 ATI / AT+CSQ" value="${esc(state.atInput)}" />
            <button class="glass-pill-btn blue" id="atSendBtn" type="button">发送</button>
          </div>
        </div>
        <div class="terminal-box" id="logBox">${state.logs.length ? state.logs.map((l) => `<div class="log-line ${l.level.toLowerCase()}">[${fmtTime(l.ts)}] ${esc(l.level)}: ${esc(l.message)}</div>`).join('') : '暂无日志'}</div>`;
      const input = $('#atCmdInput', root);
      input.oninput = (e) => { state.atInput = e.target.value; };
      const sendAt = async () => {
        const command = state.atInput.trim();
        if (!command) return;
        try {
          await api('/api/modem/at', { method: 'POST', body: { command } });
          state.atInput = '';
          toast('指令已发送', 'ok');
        } catch (e) {
          toast(e.message, 'err'); // keep input on error
        }
        await refreshLogs();
      };
      $('#atSendBtn', root).onclick = sendAt;
      input.onkeydown = (e) => { if (e.key === 'Enter') sendAt(); };
      $('#logClearBtn', root).onclick = async () => { await api('/api/logs', { method: 'DELETE' }); refreshLogs(); };
    } else if (p === 'about') {
      root.innerHTML = `${backHead('关于本机')}
        <div class="glass-card">
          <div class="list-row"><div class="row-title">应用名称</div><div class="row-value">DJI 4G 助手（桌面版）</div></div>
          <div class="list-row"><div class="row-title">分支 / 版本</div><div class="row-value">dji · v1.0.0</div></div>
          <div class="list-row"><div class="row-title">支持硬件</div><div class="row-value">DJI 4G（2ca3:4006 / QDC507）</div></div>
          <div class="list-row"><div class="row-title">作者</div><div class="row-value">砂糖橘猫</div></div>
          <div class="list-row"><div class="row-title">站点</div><div class="row-value">www.qwq.cool</div></div>
          <div class="list-row"><div class="row-title">许可</div><div class="row-value">仅限部署者本人非商业使用（详见 LICENSE）</div></div>
        </div>`;
    }

    const back = $('#spageBack', root);
    if (back) back.onclick = () => { state.settingsPage = 'root'; renderSettings(root); };
  }

  function bindSettingSwitch(sel, key, root) {
    const sw = $(sel, root);
    sw.setChecked(Boolean(state.settings[key]), { animate: false, silent: true });
    sw.addEventListener('change', async (e) => {
      try {
        await updateSetting(key, e.detail.checked);
      } catch (err) {
        sw.setChecked(!e.detail.checked, { animate: false, silent: true });
        toast(err.message, 'err');
      }
    });
  }

  function render() {
    const root = $('#pageRoot');
    if (state.tab === 'dialer') renderDialer(root);
    else if (state.tab === 'sms') renderSms(root);
    else if (state.tab === 'calls') renderCalls(root);
    else if (state.tab === 'network') renderNetwork(root);
    else if (state.tab === 'settings') renderSettings(root);
  }

  // Bind shell controls
  document.querySelectorAll('.nav-item, .dock-item').forEach((btn) => {
    btn.addEventListener('click', () => setTab(btn.dataset.tab));
  });
  $('#dynamicIsland').addEventListener('click', (e) => {
    if (e.target.closest('#islandDetail')) return;
    state.islandExpanded = !state.islandExpanded;
    updateIsland();
  });
  $('#islandRefreshBtn').addEventListener('click', async () => {
    try {
      const res = await api('/api/modem/rescan', { method: 'POST' });
      state.telemetry = res.telemetry;
      updateIsland();
      render();
      toast(res.connected ? '已检测到 DJI 4G' : (res.telemetry.status_text || '未检测到模组'), res.connected ? 'ok' : '');
    } catch (e) { toast(e.message, 'err'); }
  });
  $('#islandRadioSwitch').addEventListener('change', async (e) => {
    const sw = e.currentTarget;
    try {
      await api('/api/modem/radio', { method: 'POST', body: { key: 'radio', value: e.detail.checked } });
      await refreshStatus();
    } catch (err) {
      sw.setChecked(!e.detail.checked, { animate: false, silent: true });
      toast(err.message, 'err');
    }
  });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', applyTheme);

  // Boot
  applyTheme();
  updateIsland();
  render();
  refreshStatus();
  refreshSms();
  setInterval(refreshStatus, 5000);
  setInterval(() => {
    if (document.activeElement && document.activeElement.id === 'smsSearchInput') return;
    const nowSec = Math.floor(Date.now() / 1000);
    if (
      state.tab === 'sms' &&
      state.settings.otp_radar_enabled &&
      state.sms.some((m) => m.incoming && m.otp_code && !m.radar_dismissed && (nowSec - m.created_at) <= OTP_TTL_SEC)
    ) {
      render();
    }
  }, 1000);
})();
