/**
 * EC20 4G Liquid Glass Gateway — Complete SPA Controller (v3.2.0)
 * Apple iOS categorized settings, 5-button circular Call Studio, Adaptive Multi-SIM Dialer,
 * Dual-Mode eSIM Fallback Engine, Hotspot Wi-Fi 7 / Host AP + USB + Custom Captive Portal,
 * Side-Router + AdGuard Home, Ubuntu/Debian RJ45 NICs, Dedicated Recordings Vault & Batch Mode.
 */
(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  // Apple-style clean call studio SVG icons
  const ICONS = {
    micOn: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/></svg>`,
    micOff: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><line x1="1" y1="1" x2="23" y2="23"/><path d="M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6"/><path d="M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/></svg>`,
    recOn: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4" fill="currentColor" stroke="none"/></svg>`,
    recOff: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/></svg>`,
    holdOff: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>`,
    holdOn: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><polygon points="6 4 20 12 6 20 6 4" fill="currentColor"/></svg>`,
    voicebox: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M2 10v3"/><path d="M6 6v11"/><path d="M10 3v18"/><path d="M14 8v7"/><path d="M18 5v13"/><path d="M22 10v3"/></svg>`,
    keypad: `<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="6" cy="5" r="2"/><circle cx="12" cy="5" r="2"/><circle cx="18" cy="5" r="2"/><circle cx="6" cy="11" r="2"/><circle cx="12" cy="11" r="2"/><circle cx="18" cy="11" r="2"/><circle cx="6" cy="17" r="2"/><circle cx="12" cy="17" r="2"/><circle cx="18" cy="17" r="2"/></svg>`,
    phone: `<svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 3h3l2 5-2.5 2a16 16 0 0 0 6.5 6.5l2-2.5 5 2v3a2 2 0 0 1-2 2A18 18 0 0 1 3 5a2 2 0 0 1 2-2Z"/></svg>`,
  };

  const state = {
    token: localStorage.getItem('ec20_token') || '',
    settings: {},
    telemetry: null,
    call: { state: 'idle' },
    callSubMode: 'none', // 'none' | 'dtmf' | 'voicebox'
    simSlots: [],
    modems: [],
    esimProfiles: [],
    contacts: [],
    conversations: [],
    otps: [],
    otpSeenAt: {},     // id -> timestamp(ms) when first shown in OTP Radar (30s auto-dismiss TTL)
    otpCollapsed: false,
    records: [],
    recordings: [],
    rules: [],
    blacklist: [],
    hotspotClients: [],
    hotspotBlacklist: [],
    agh: null,
    dnsRewrites: [],
    portForwards: [],
    wolDevices: [],
    ethernetNics: [],
    logs: [],
    voicebox: [],
    activeTab: 'dialer',
    activeSettingsSub: 'settings-root',
    settingsStack: ['settings-root'],
    historyFilter: 'all',
    logFilter: 'ALL',
    dialInput: '',
    currentChatPhone: null,
    chatSimSlot: 1,
    chatPendingAttach: null,
    ws: null,
    callTimerInterval: null,
    // Universal Batch Selection State
    batch: {
      scope: null, // 'sms' | 'calls' | 'recordings' | 'contacts' | 'blacklist' | 'hotspot_bl'
      selected: new Set(),
    },
    // eSIM fallback handlers
    esimFallback: null,
  };

  const sysDarkQuery = window.matchMedia('(prefers-color-scheme: dark)');

  // ---------- Utilities ----------
  let toastTimer = null;
  function showToast(msg) {
    const el = $('#toastIsland');
    if ($('#loginOverlay').classList.contains('open') && !['访问密码错误','服务连接失败','连接失败，请检查网关','请重新登录'].includes(msg)) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2500);
  }

  function escapeHtml(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fmtTime(ts) {
    const date = new Date(Number(ts) * 1000);
    if (!ts || !Number.isFinite(date.getTime())) return '—';
    const now = new Date();
    const time = date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false });
    if (now.toDateString() === date.toDateString()) return time;
    const year = now.getFullYear() === date.getFullYear() ? '' : `${date.getFullYear()}/`;
    return `${year}${date.getMonth() + 1}/${date.getDate()} ${time}`;
  }

  function fmtDuration(sec) {
    if (sec == null || !Number.isFinite(Number(sec))) return '—';
    sec = Math.max(0, Math.floor(Number(sec)));
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function fmtBytes(b) {
    if (!Number.isFinite(b)) return '—';
    if (b < 1024) return `${b} B`;
    if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
    return `${(b / (1024 * 1024)).toFixed(2)} MB`;
  }

  class GatewayError extends Error {}

  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (state.token) headers['Authorization'] = `Bearer ${state.token}`;
    if (options.body && !(options.body instanceof FormData) && !headers['Content-Type']) {
      headers['Content-Type'] = 'application/json';
    }
    let res;
    try {
      res = await fetch(path, { ...options, headers });
    } catch {
      throw new GatewayError('连接中断，请检查网关连接');
    }
    if (res.status === 401) {
      $('#loginOverlay').classList.add('open');
      throw new Error('Unauthorized');
    }
    if (!res.ok) {
      const message = {
        403: '没有权限执行此操作', 404: '未找到该项目，请刷新列表',
        409: '当前状态不允许此操作，请刷新后重试', 413: '文件过大，请选择较小的文件',
        422: '请检查填写的内容', 429: '操作过于频繁，请稍后重试',
      }[res.status];
      const reason = await res.json().catch(() => ({}));
      const safeReasons = ['设备未连接', '所选卡槽不可用', '设备正忙，请稍后重试', '已有通话', '未能确认切卡结果', '未能确认设备设置', '当前没有接通的电话', '通话期间无法切卡', '通话期间无法更改卡槽', '飞行模式下无法发送短信'];
      if (safeReasons.includes(reason?.detail)) throw new GatewayError(reason.detail);
      throw new GatewayError(message || (res.status >= 500 ? '网关暂时无法处理，请稍后重试' : '操作未完成，请检查输入'));
    }
    return res.json();
  }

  // ---------- Auto-Lock Timer ----------
  let lastActivityMs = Date.now();
  ['pointerdown', 'keydown'].forEach((ev) => window.addEventListener(ev, () => { lastActivityMs = Date.now(); }, { passive: true }));
  setInterval(() => {
    if (state.settings.auto_lock_enabled && state.token && Date.now() - lastActivityMs > 5 * 60 * 1000) {
      $('#loginOverlay').classList.add('open');
    }
  }, 15000);

  // ---------- Auth Flow ----------
  async function checkAuthAndBoot() {
    try {
      const res = await fetch('/api/auth/status', {
        headers: state.token ? { Authorization: `Bearer ${state.token}` } : {},
      });
      const data = await res.json();
      if (data.authenticated) {
        $('#loginOverlay').classList.remove('open');
        await bootstrapApp();
      } else {
        $('#loginOverlay').classList.add('open');
      }
    } catch {
      showToast('服务连接失败');
    }
  }

  $('#btnLoginSubmit').addEventListener('click', async () => {
    const pwd = $('#loginPwdInput').value;
    $('#loginPwdInput').value = '';
    $('#btnLoginSubmit').disabled = true;
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password: pwd, device_name: navigator.userAgent.slice(0, 48) }),
      });
      if (!res.ok) return showToast('访问密码错误');
      const data = await res.json();
      state.token = data.token;
      localStorage.setItem('ec20_token', data.token);
      $('#loginOverlay').classList.remove('open');
      lastActivityMs = Date.now();
      await bootstrapApp();
    } catch {
      showToast('连接失败，请检查网关');
    } finally { $('#btnLoginSubmit').disabled = false; }
  });

  $('#loginPwdInput').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') $('#btnLoginSubmit').click();
  });

  $('#btnLockNow').addEventListener('click', () => {
    $('#loginOverlay').classList.add('open');
  });

  // Prevent repeated taps while a device action is waiting for a response.
  async function runOnce(button, action) {
    if (button.disabled) return;
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    try { await action(); }
    finally {
      button.disabled = false;
      button.removeAttribute('aria-busy');
    }
  }

  // ---------- Bootstrap ----------
  async function bootstrapApp() {
    const results = await Promise.allSettled([
      loadStatus(),
      loadSettings(),
      loadContacts(),
      loadSms(),
      loadHistory(),
      loadRules(),
      loadBlacklist(),
      loadHotspot(),
      loadSoftRouterOverview(),
      loadLogs(),
    ]);
    if ($('#loginOverlay').classList.contains('open')) return;
    connectWS();
    if (results.some(r => r.status === 'rejected')) showToast('部分数据未能加载，请在设置中刷新');
  }

  async function loadStatus() {
    const data = await api('/api/status');
    state.voicebox = data.voicebox || [];
    state.simSlots = data.sim_slots || [];
    state.modems = data.modems || (data.telemetry && data.telemetry.modems) || [];
    state.esimProfiles = data.esim_profiles || [];
    renderVoicebox();
    renderSimSlots();
    renderModemControls();
    renderEsimProfiles();
    renderAdaptiveDialButtons();
    renderChatSimPicker();
    updateTelemetryUI(data.telemetry);
    updateCallUI(data.call);
    if (data.storage) {
      $('#storageSummary').textContent = `已用 ${fmtBytes(data.storage.total_bytes)} · ${data.storage.recordings_count} 录音`;
    }
  }

  async function loadSettings() {
    const data = await api('/api/settings');
    applySettings(data.settings);
  }

  function applyTheme() {
    const s = state.settings;
    const isDark = s.follow_system_theme ? sysDarkQuery.matches : !!s.dark_mode;
    document.body.classList.toggle('theme-dark', isDark);
    const manual = $('apple-switch[data-setting="dark_mode"]');
    manual.closest('.setting-row').hidden = !!s.follow_system_theme;
    $('#badgeTheme').textContent = s.follow_system_theme ? '跟随系统' : (isDark ? '深色' : '浅色');
    if (window.refreshAllAppleSwitches) window.refreshAllAppleSwitches();
  }
  sysDarkQuery.addEventListener('change', applyTheme);

  // Preserve unsaved text fields when another control updates the settings snapshot.
  const editing = new WeakSet();
  document.addEventListener('input', e => {
    if (e.target.matches('#view-settings input.glass-input')) editing.add(e.target);
  });
  function syncField(el, value) {
    if (el.value === value) editing.delete(el);
    if (!editing.has(el)) el.value = value;
  }
  function applySettings(s) {
    state.settings = s || {};
    renderSimSlots();
    applyTheme();

    document.body.classList.toggle('privacy-blur', !!s.privacy_global_mask);

    if (window.AppleSwitchAudio) {
      window.AppleSwitchAudio.setEnabled(s.switch_sound_enabled !== false);
      window.AppleSwitchAudio.setHaptic(s.haptic_feedback !== false);
    }

    $$('apple-switch[data-setting]').forEach((sw) => {
      const key = sw.getAttribute('data-setting');
      if (key in s) sw.checked = !!s[key];
    });
    $$('select[data-select]').forEach((sel) => {
      const key = sel.getAttribute('data-select');
      if (key in s) sel.value = String(s[key]);
    });
    $$('input[data-range]').forEach((inp) => {
      const key = inp.getAttribute('data-range');
      if (key in s) inp.value = s[key];
    });

    $('#valSpeakerGain').textContent = `${s.speaker_gain ?? 4} / 5`;
    $('#valMicGain').textContent = `${s.mic_gain ?? 3} / 5`;
    $('#valJitter').textContent = `${s.jitter_buffer_ms ?? 60} ms`;
    if ($('#valHostTempWarn')) $('#valHostTempWarn').textContent = `${s.host_temp_warn_c ?? 70} °C`;
    $('#valMaxClients').textContent = `${s.hotspot_max_clients ?? 32} 台`;

    if (typeof s.apn === 'string') {
      syncField($('#apnInput'), s.apn);
      if ($('#apnResolvedBadge')) $('#apnResolvedBadge').textContent = s.apn_auto !== false ? `自适应 · ${s.apn}` : `手动 · ${s.apn}`;
    }
    if ($('#apnManualRow')) $('#apnManualRow').hidden = s.apn_auto !== false;
    if (typeof s.webhook_url === 'string') syncField($('#webhookUrlInput'), s.webhook_url);
    if (typeof s.ext_wifi_ssid === 'string') syncField($('#extSsidInput'), s.ext_wifi_ssid);
    if (typeof s.ext_wifi_password === 'string') syncField($('#extPwdInput'), s.ext_wifi_password);
    if (typeof s.host_ap_ssid === 'string' && $('#hostSsidInput')) syncField($('#hostSsidInput'), s.host_ap_ssid);
    if (typeof s.host_ap_password === 'string' && $('#hostPwdInput')) syncField($('#hostPwdInput'), s.host_ap_password);
    if (typeof s.captive_portal_title === 'string') syncField($('#portalTitleInput'), s.captive_portal_title);
    if (typeof s.captive_portal_passcode === 'string') syncField($('#portalPassInput'), s.captive_portal_passcode);
    if (typeof s.sr_lan_ip === 'string') syncField($('#srLanIp'), s.sr_lan_ip);
    if (typeof s.sr_gateway_ip === 'string') syncField($('#srGwIp'), s.sr_gateway_ip);
    if (typeof s.sr_dns_upstream === 'string') syncField($('#srDnsUpstream'), s.sr_dns_upstream);
    if (typeof s.sr_proxy_sub_url === 'string') syncField($('#srProxySub'), s.sr_proxy_sub_url);
    if (typeof s.sr_ddns_domain === 'string') syncField($('#srDdnsDomain'), s.sr_ddns_domain);
    if (typeof s.sr_zerotier_netid === 'string' && $('#srZeroTierId')) syncField($('#srZeroTierId'), s.sr_zerotier_netid);

    const roleMap = { side_router: '旁路由', main_router: '主路由', ap_bridge: 'AP 桥接' };
    if ($('#badgeSrRole')) $('#badgeSrRole').textContent = `${roleMap[s.sr_role] || '旁路由'}${s.sr_snat_masquerade ? ' · SNAT' : ''}`;
    if ($('#badgeSoftRouter')) $('#badgeSoftRouter').textContent = `${roleMap[s.sr_role] || '旁路由'}`;
    if ($('#badgeSrDns')) $('#badgeSrDns').textContent = `本机 :${s.agh_dns_port || 53} / :${s.agh_web_port || 3080}`;
    if ($('#badgeSrVpn')) $('#badgeSrVpn').textContent = s.sr_proxy_enabled ? String(s.sr_proxy_core || 'mihomo') : (s.sr_tailscale_enabled ? 'Tailscale' : '未启用');
    if ($('#badgeSrFw')) $('#badgeSrFw').textContent = [s.sr_fullcone_nat && 'NAT1', s.sr_qos_enabled && 'QoS'].filter(Boolean).join(' · ');
    $('#badgeNetworkHub').textContent = s.radio_enabled === false ? '飞行模式' : (roleMap[s.sr_role] || '');

    // Update category badges
    const activeModem = getActiveModem();
    const activeVoiceOk = !activeModem || activeModem.capabilities?.voice !== false;
    $('#badgeCellular').textContent = s.radio_enabled ? (activeVoiceOk && s.volte_enabled ? '4G VoLTE' : '4G') : '飞行模式';
    $('#badgeMultisim').textContent = `主卡槽 ${s.active_sim_slot || 1}`;
    const esimMap = { module_native: '方案 A · 独立模组', card_apdu: '方案 B · 实体可写卡' };
    const resolvedTxt = esimMap[s.esim_resolved_mode] || '待探测';
    $('#badgeEsim').textContent = resolvedTxt.split(' · ')[1] || resolvedTxt;
    $('#esimResolvedBadge').textContent = resolvedTxt;

    const hsLabel = s.ext_wifi_enabled ? `${String(s.ext_wifi_standard || 'wifi7').toUpperCase()}` : (s.host_ap_enabled ? '板载 Wi-Fi' : '关闭');
    $('#badgeHotspot').textContent = s.usb_tether_enabled ? `${hsLabel} + USB` : hsLabel;
    $('#otpRadarSection').style.display = s.otp_radar_enabled === false ? 'none' : '';

    // Sync eSIM enabled/disabled UI controls
    const esimOff = s.esim_enabled === false;
    if ($('#btnAddEsim')) $('#btnAddEsim').disabled = esimOff;
    if ($('#btnDetectEsim')) $('#btnDetectEsim').disabled = esimOff;

    if (!state.currentChatPhone) state.chatSimSlot = Number(s.default_sms_slot || s.active_sim_slot || 1);
    applyHardwareCapabilities(s);
    renderModemControls();
    renderAdaptiveDialButtons();
    renderChatSimPicker();
  }

  function getActiveModem() {
    const list = state.modems || [];
    if (!list.length) return null;
    const mid = state.settings.active_modem_id;
    if (mid) {
      const hit = list.find((m) => m.modem_id === mid);
      if (hit) return hit;
    }
    const activeSlot = Number(state.settings.active_sim_slot || 1);
    const bySlot = list.find((m) => Number(m.slot_id) === activeSlot);
    return bySlot || list[0];
  }

  function slotVendorType(slot) {
    if (!slot) return 'ec20';
    if (slot.modem_id) {
      const m = (state.modems || []).find((x) => x.modem_id === slot.modem_id);
      if (m && m.vendor_type) return m.vendor_type;
    }
    return slot.vendor_type || 'ec20';
  }

  function slotSupportsVoice(slot) {
    if (!slot) return true;
    if (slot.modem_id) {
      const m = (state.modems || []).find((x) => x.modem_id === slot.modem_id);
      if (m && m.capabilities && typeof m.capabilities.voice === 'boolean') return m.capabilities.voice;
    }
    if (slot.capabilities && typeof slot.capabilities.voice === 'boolean') return slot.capabilities.voice;
    return slotVendorType(slot) !== 'dji';
  }

  function renderModemControls() {
    const active = getActiveModem();
    const list = state.modems || [];
    const hasAnyVoice = !list.length || list.some((m) => m.capabilities?.voice !== false);
    const vtype = active?.vendor_type || 'ec20';

    // Update USB driver select options according to active modem vendor
    const drvSel = $('#usbDriverSelect');
    if (drvSel) {
      const modes = vtype === 'dji'
        ? [
            ['dji', '短信/AT 私有模式 (0)'],
            ['rndis', 'USB 网卡模式 (1)'],
            ['ecm', 'CDC-ECM (2)'],
            ['ncm', 'CDC-NCM (3)'],
            ['mbim', 'MBIM (4)'],
          ]
        : [
            ['qmi', 'QMI (高吞吐)'],
            ['ecm', 'ECM (Linux 免驱)'],
            ['mbim', 'MBIM'],
            ['rndis', 'RNDIS'],
          ];
      const sig = `${vtype}:${active?.usbnet_mode ?? 'u'}:${modes.map((x) => x[0]).join(',')}`;
      if (drvSel.dataset.modeSig !== sig) {
        drvSel.dataset.modeSig = sig;
        const placeholder = active && active.usbnet_mode == null ? '<option value="" disabled selected>未读取</option>' : '';
        drvSel.innerHTML = placeholder + modes.map(([k, lbl]) => `<option value="${k}">${escapeHtml(lbl)}</option>`).join('');
      }
      const modeMap = Object.fromEntries(modes.map(([k], i) => [i, k]));
      if (active && active.usbnet_mode != null && modeMap[active.usbnet_mode]) {
        drvSel.value = modeMap[active.usbnet_mode];
      } else if (active && active.usbnet_mode == null) {
        drvSel.value = '';
      } else {
        const curVal = String(state.settings.ec20_usb_driver || '');
        if ([...drvSel.options].some((o) => o.value === curVal)) drvSel.value = curVal;
      }
    }

    const titleEl = $('#modemDriverSectionTitle');
    if (titleEl) {
      if (vtype === 'dji' && !hasAnyVoice) titleEl.textContent = 'DJI 4G USB 模式（无语音通道）';
      else if (list.some((m) => m.vendor_type === 'dji') && list.some((m) => m.vendor_type === 'ec20')) titleEl.textContent = 'USB 驱动与语音通道（混合模式）';
      else titleEl.textContent = 'USB 驱动与语音通道';
    }

    // Disable voice-only controls strictly when no voice-capable modem exists
    $$('[data-voice-only="1"]').forEach((row) => {
      const sw = row.querySelector('apple-switch');
      const ctrl = row.querySelector('select, input');
      const off = !hasAnyVoice;
      row.style.opacity = off ? '0.48' : '';
      if (sw) sw.disabled = off;
      if (ctrl) ctrl.disabled = off;
    });

    // Populate AT terminal modem selector
    const atSel = $('#atModemSelect');
    if (atSel) {
      if (list.length >= 1) {
        const prev = atSel.value;
        atSel.hidden = false;
        atSel.innerHTML = list
          .map((m) => `<option value="${escapeHtml(m.modem_id)}">${escapeHtml(m.vendor_name || (m.vendor_type === 'dji' ? 'DJI 4G' : 'EC20'))} #${m.id}</option>`)
          .join('');
        if (prev && list.some((m) => m.modem_id === prev)) atSel.value = prev;
        else if (active) atSel.value = active.modem_id;
      } else {
        atSel.hidden = true;
      }
    }

    // Render multi-vendor modem array list
    const arrBox = $('#usbModemArrayList');
    if (!arrBox) return;
    if (!list.length) {
      arrBox.innerHTML = emptyList('暂未检测到 USB 模组');
      return;
    }
    arrBox.innerHTML = list
      .map((m) => {
        const isDji = m.vendor_type === 'dji';
        const vendorTag = `<span class="dir-tag ${isDji ? 'voicemail' : 'in'}">${isDji ? 'DJI 4G' : 'EC20'}</span>`;
        const statusTag = `<span class="dir-tag ${m.status === 'online' ? 'in' : 'missed'}">${m.status === 'online' ? '在线' : '待机'}</span>`;
        const caps = m.capabilities || {};
        const capLabels = [
          caps.voice && '语音',
          caps.sms && '短信',
          caps.data && '数据',
          caps.audio_uac && 'UAC',
          (caps.esim_apdu || caps.esim_native) && 'eSIM',
        ].filter(Boolean).join(' · ');
        const modes = Array.isArray(m.usbnet_modes) ? m.usbnet_modes : [];
        const modeOpts = modes
          .map((opt) => `<option value="${opt.code}" ${m.usbnet_mode === opt.code ? 'selected' : ''}>${escapeHtml(opt.label)}</option>`)
          .join('');
        const subMeta = [m.vid_pid, m.transport, m.port, m.net_iface !== '—' && m.net_iface, (!isDji && m.audio_dev !== '—') && m.audio_dev].filter(Boolean).join(' · ');
        return `
          <div class="setting-row" style="flex-direction:column;align-items:stretch;gap:8px;">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <div class="setting-info" style="min-width:0;">
                <div class="setting-title">${escapeHtml(m.model || (isDji ? 'DJI Cellular' : 'Quectel EC20'))} ${vendorTag} ${statusTag}</div>
                <div class="setting-desc" style="font-family:monospace;">${escapeHtml(subMeta)}</div>
                <div class="setting-desc">${escapeHtml(capLabels || '待探测')}${m.firmware ? ` · ${escapeHtml(m.firmware)}` : ''}</div>
              </div>
              <button class="glass-pill-btn sm" data-modem-reboot="${escapeHtml(m.modem_id)}">重启</button>
            </div>
            ${modes.length ? `
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <span style="font-size:12px;color:var(--text-muted);">USB 模式</span>
              <select class="glass-input" data-modem-usbnet="${escapeHtml(m.modem_id)}" data-prev-mode="${m.usbnet_mode ?? ''}" style="width:auto;padding:5px 8px;font-size:12px;">
                ${m.usbnet_mode == null ? '<option value="" selected disabled>未读取</option>' : ''}
                ${modeOpts}
              </select>
            </div>` : ''}
          </div>`;
      })
      .join('');

    arrBox.querySelectorAll('[data-modem-usbnet]').forEach((sel) => {
      sel.addEventListener('change', async () => {
        const mid = sel.dataset.modemUsbnet;
        const prev = sel.dataset.prevMode;
        const nextMode = Number(sel.value);
        sel.disabled = true;
        try {
          const res = await api(`/api/modems/${encodeURIComponent(mid)}/usbnet`, {
            method: 'POST',
            body: JSON.stringify({ mode: nextMode }),
          });
          sel.dataset.prevMode = String(nextMode);
          showToast(res.message || 'USB 模式已切换');
          loadStatus();
        } catch (err) {
          sel.value = prev;
          showToast(err.message);
        } finally {
          sel.disabled = false;
        }
      });
    });

    arrBox.querySelectorAll('[data-modem-reboot]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const mid = btn.dataset.modemReboot;
        btn.disabled = true;
        try {
          const res = await api(`/api/modems/${encodeURIComponent(mid)}/reboot`, { method: 'POST' });
          showToast(res.message || '已下发重启指令');
        } catch (err) {
          showToast(err.message);
        } finally {
          btn.disabled = false;
        }
      });
    });
  }

  function applyHardwareCapabilities(s) {
    const caps = (s && s.hw_capabilities) || {};
    const forceShow = !!(s && s.hw_show_undetected);

    // Automatically hide any UI entry whose required hardware peripheral was not detected (unless forceShow is ON)
    $$('[data-requires-cap]').forEach((el) => {
      const capKey = el.getAttribute('data-requires-cap');
      const supported = forceShow || caps[capKey] !== false;
      el.hidden = !supported;
    });

    if ($('#settingsSearch').value) searchSettings();
    // Render crisp hardware capability status chips inside Settings -> Hardware
    const capBox = $('#hwCapBadges');
    if (capBox) {
      const labels = [
        ['usb_modems', 'USB 模组'],
        ['ec20_modems', 'EC20'],
        ['dji_modems', 'DJI 4G'],
        ['usb_audio_uac', 'UAC 语音'],
        ['multi_sim_mux', '多卡并行'],
        ['esim', 'eSIM'],
        ['ext_wifi_module', 'PCIe Wi-Fi 7'],
        ['usb_tethering', 'USB 网卡'],
        ['soft_router', '软路由'],
      ];
      capBox.innerHTML = labels
        .map(([k, name]) => {
          const ok = caps[k] !== false;
          return `<span class="dir-tag ${ok ? 'in' : 'missed'}">${name}${caps[k] == null ? '（未检查）' : ok ? '' : '（未检测到）'}</span>`;
        })
        .join('');
    }
  }

  // ---------- WebSocket Realtime Bridge ----------
  function connectWS() {
    if (state.ws && state.ws.readyState <= 1) return;
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${location.host}/ws/client?token=${encodeURIComponent(state.token)}`);
    ws.binaryType = 'arraybuffer';
    state.ws = ws;

    ws.onopen = () => {
      if (state.reconnecting) {
        state.reconnecting = false;
        Promise.all([loadStatus(), loadSettings(), loadSms(), loadHistory()]).catch(() => showToast('数据刷新失败'));
      }
    };
    ws.onmessage = (e) => {
      if (e.data instanceof ArrayBuffer) {
        window.LiquidAudio.playDownstreamPCM(e.data, state.settings.wideband_16k ? 16000 : 8000);
        return;
      }
      try {
        const msg = JSON.parse(e.data);
        if (msg.event === 'telemetry') updateTelemetryUI(msg.data);
        else if (msg.event === 'settings') applySettings(msg.data);
        else if (msg.event === 'sim_slots') { state.simSlots = msg.data; renderSimSlots(); renderAdaptiveDialButtons(); renderChatSimPicker(); }
        else if (msg.event === 'modems_updated') { state.modems = msg.data?.modems || []; renderModemControls(); renderSimSlots(); renderAdaptiveDialButtons(); renderChatSimPicker(); }
        else if (msg.event === 'agh_updated') { state.agh = msg.data; renderSoftRouterUI(); }
        else if (msg.event === 'hotspot_updated') { if (msg.data?.clients) { state.hotspotClients = msg.data.clients; renderHotspot(); } }
        else if (msg.event === 'call_state') updateCallUI(msg.data);
        else if (msg.event === 'calls_updated') loadHistory();
        else if (msg.event === 'sms_new') {
          loadSms($('#smsSearchInput').value);
          if (state.currentChatPhone && msg.data.phone === state.currentChatPhone) openChatThread(state.currentChatPhone);
          if (msg.data.direction === 'in') {
            showToast(msg.data.otp_code ? `验证码 ${msg.data.otp_code} (${msg.data.otp_source})` : `新信息：${msg.data.phone}`);
          }
        } else if (msg.event === 'log') {
          state.logs.push(msg.data);
          if (state.logs.length > 160) state.logs.shift();
          renderLogs();
        }
      } catch {}
    };

    ws.onclose = event => {
      if (state.ws !== ws) return;
      state.ws = null;
      updateTelemetryUI({ online: false });
      if (event.code === 4401) {
        $('#loginOverlay').classList.add('open');
        return;
      }
      state.reconnecting = true;
      setTimeout(() => { if (!$('#loginOverlay').classList.contains('open')) connectWS(); }, 3000);
    };
  }

  // ---------- TOP DYNAMIC ISLAND (Outside click collapses!) ----------
  const toggle = $('#islandToggle');
  function setExpanded(open) {
    $('#dynamicIsland').classList.toggle('expanded', open);
    toggle.setAttribute('aria-expanded', String(open));
    $('#hardwareDetails').inert = !open;
  }
  toggle.addEventListener('keydown', e => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      toggle.click();
    }
  });
  $('#dynamicIsland').addEventListener('keydown', e => {
    if (e.key === 'Escape') { setExpanded(false); toggle.focus(); }
  });
  $('#islandToggle').addEventListener('click', (e) => {
    e.stopPropagation();
    setExpanded($('#hardwareDetails').inert);
  });

  document.addEventListener('click', (e) => {
    const island = $('#dynamicIsland');
    if (island.classList.contains('expanded') && !island.contains(e.target)) {
      setExpanded(false);
    }
  });

  function updateTelemetryUI(t) {
    if (!t) return;
    // Host snapshots include legacy estimates. Only display device-reported radio readings.
    if (t.source === 'device') {
      state.lastDevice = { data: t };
      t = { ...state.hostSnapshot, mode: 'hardware', online: true, ...t };
      clearTimeout(state.deviceExpiry);
      state.deviceExpiry = setTimeout(() => {
        state.lastDevice = null;
        updateTelemetryUI(state.hostSnapshot || {});
      }, 10000);
    } else {
      state.hostSnapshot = t;
      if (t.online === false || !t.radio_enabled || t.active_sim_slot !== state.telemetry?.active_sim_slot) {
        clearTimeout(state.deviceExpiry);
        state.lastDevice = null;
      }
    }
    const recent = state.lastDevice?.data || {};
    const activeModem = getActiveModem();
    const activeLabel = activeModem ? (activeModem.vendor_name || (activeModem.vendor_type === 'dji' ? 'DJI 4G' : 'EC20')) : 'EC20';
    t = {
      ...t, carrier: recent.carrier || (t.online ? activeLabel : '等待接入模组'),
      bars: recent.bars, volte: recent.volte, rsrp: recent.rsrp, csq: recent.csq,
      sinr: recent.sinr, band: recent.band, rsrp_history: recent.rsrp_history,
      usb_5v: recent.usb_5v, latency_ms: recent.latency_ms, temp_c: recent.temp_c,
      imei: recent.imei, iccid: recent.iccid, cell_id: recent.cell_id, ec20_fw: recent.ec20_fw || recent.firmware
    };
    state.telemetry = t;
    const measure = (value, unit) => Number.isFinite(value) ? value + unit : '—';
    $('#islandBars').hidden = !Number.isFinite(t.bars) || t.radio_enabled === false;
    $('#islandTemp').hidden = !Number.isFinite(t.temp_c);
    $('#islandCarrier').textContent = t.radio_enabled === false ? '飞行模式' : (t.carrier || 'EC20 网关');
    $('#islandVolte').style.display = t.radio_enabled !== false && t.volte ? '' : 'none';
    $('#islandSlotTag').textContent = t.active_sim_slot ? slotName(t.active_sim_slot) : '';
    $('#islandTemp').textContent = measure(t.temp_c, '°C');


    $$('#islandBars i').forEach((b, idx) => b.classList.toggle('active', t.radio_enabled !== false && idx < t.bars));
    $('#mRsrp').textContent = t.radio_enabled !== false ? (t.rsrp ?? "—") : '--';
    $('#mCsq').textContent = t.radio_enabled !== false ? (t.csq ?? '—') : '—';
    $('#mVbat').textContent = measure(t.usb_5v, 'V');
    $('#mLatency').textContent = measure(t.latency_ms, 'ms');
    $('#mBand').textContent = [
      t.band, Number.isFinite(t.sinr) && `SINR ${t.sinr} dB`
    ].filter(Boolean).join(' · ') || (t.online ? '暂无信号读数' : '设备未接入');
    $('#mHostInfo').textContent = [
      Number.isFinite(t.cpu_pct) && `负载估算 ${t.cpu_pct}%`,
      t.mem_total_gb > 0 && Number.isFinite(t.mem_used_gb) && `内存 ${t.mem_used_gb}/${t.mem_total_gb} GB`,
      Number.isFinite(t.online_modems) && `${t.online_modems} 个模组`,
    ].filter(Boolean).join(' · ');

    $('#hwImei').textContent = t.imei || '—';
    $('#hwIccid').textContent = t.iccid || '—';
    $('#hwCellFw').textContent = `${t.cell_id || '—'} / ${t.ec20_fw || '—'}`;
    $('#aboutMode').textContent = t.mode === 'hardware' ? '硬件' : (t.mode === 'standby' ? '等待接入' : '—');
    if ($('#aboutHostInfo')) {
      $('#aboutHostInfo').textContent = `${measure(t.host_temp_c || null, '°C')} · 负载估算 ${measure(t.cpu_pct, '%')}`;
    }

    // Sync multi-vendor EC20 / DJI USB modem array list
    if (Array.isArray(t.modems)) {
      state.modems = t.modems;
      renderModemControls();
    }

    const hist = t.rsrp_history || [];
    $('#rsrpSparkline').replaceChildren();
    if (hist.length >= 2) {
      const minV = -115, maxV = -65;
      const pts = hist.map((v, i) => {
        const x = (i / (hist.length - 1)) * 104 + 2;
        const norm = Math.max(0, Math.min(1, (v - minV) / (maxV - minV)));
        return `${x.toFixed(1)},${(26 - norm * 22).toFixed(1)}`;
      });
      $('#rsrpSparkline').innerHTML = `<polyline fill="none" stroke="#34c759" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${pts.join(' ')}" />`;
    }
  }

  // Primary navigation
  function switchTab(tabName) {
    exitBatchMode();
    if (tabName === 'settings' && state.activeTab === 'settings' && state.activeSettingsSub !== 'settings-root') {
      openSettingsSubpage('settings-root');
      return;
    }
    $('#toastIsland').classList.remove('show');
    if (tabName !== 'settings') for (const button of $$('.reveal[aria-pressed="true"]')) button.click();
    state.activeTab = tabName;
    $$('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${tabName}`));
    $$('.dock-tab').forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-current', active ? 'page' : 'false');
    });
    window.scrollTo(0, 0);
    if (tabName === 'sms') loadSms($('#smsSearchInput').value);
    if (tabName === 'history') loadHistory();
    if (tabName === 'settings') {
      loadStatus();
      loadHotspot();
      loadBlacklist();
      loadLogs();
    }
  }

  $$('.dock-tab').forEach((btn) => btn.addEventListener('click', () => switchTab(btn.dataset.tab)));

  // ---------- APPLE iOS MULTI-LEVEL SETTINGS NAVIGATION STACK ----------
  const searchBox = $('#settingsSearch');
  function searchSettings() {
    const query = searchBox.value.trim().toLowerCase();
    const results = $('#settingMatches');
    results.hidden = !query;
    results.replaceChildren();
    if (!query) return;
    const seen = new Set();
    for (const menu of $$('.settings-menu-row[data-open-sub]')) {
      const page = document.getElementById(menu.dataset.openSub);
      const parent = menu.closest('.settings-subpage');
      if (!page || menu.hidden || (parent.id !== 'settings-root' && !seen.has(parent.id))) continue;
      seen.add(page.id);
      const title = page.querySelector('.subpage-title').textContent;
      const labels = [...page.querySelectorAll('.setting-title, .section-label > span, .inline-field label, .range-head > span:first-child')];
      const match = labels.find(el => !el.closest('[hidden]') && !el.closest('.sensitive-val') && el.textContent.toLowerCase().includes(query));
      if (!match && ![title, menu.querySelector('.menu-title').textContent].join(' ').toLowerCase().includes(query)) continue;
      const item = document.createElement('button');
      item.className = 'search-result';
      item.textContent = match ? `${title} · ${match.textContent.trim()}` : title;
      item.addEventListener('click', () => {
        openSettingsSubpage(page.id);
        if (!match) return;
        const row = match.closest('.setting-row, .section-label') || match;
        row.tabIndex = -1;
        row.focus({ preventScroll: true });
        row.scrollIntoView({ block: 'center' });
      });
      results.append(item);
    }
    if (!results.childElementCount) results.innerHTML = emptyList('没有匹配的设置');
  }
  searchBox.addEventListener('input', searchSettings);
  $$('.reveal').forEach(button => button.addEventListener('click', () => {
    const field = document.getElementById(button.getAttribute('aria-controls'));
    const show = field.type === 'password';
    field.type = show ? 'text' : 'password';
    button.textContent = show ? '隐藏' : '显示';
    button.setAttribute('aria-pressed', String(show));
  }));

  function openSettingsSubpage(subId, { push = true } = {}) {
    exitBatchMode();
    for (const button of $$('.reveal[aria-pressed="true"]')) button.click();
    if (subId === 'settings-root') {
      state.settingsStack = ['settings-root'];
    } else if (push && state.settingsStack[state.settingsStack.length - 1] !== subId) {
      state.settingsStack.push(subId);
    }
    state.activeSettingsSub = subId;
    window.scrollTo(0, 0);
    $$('.settings-subpage').forEach((el) => el.classList.toggle('active', el.id === subId));
    if (subId === 'settings-root') searchSettings();
    if (subId === 'sub-logs') loadLogs();
    if (subId === 'sub-privacy') loadBlacklist();
    if (subId === 'sub-hotspot') loadHotspot();
    if (subId.startsWith('sub-sr-') || subId === 'sub-softrouter' || subId === 'sub-hardware') loadSoftRouterOverview();
    if (subId === 'sub-netdiag') runNetworkHealthCheck();
    if (subId === 'sub-multisim' || subId === 'sub-esim' || subId === 'sub-about') loadStatus();

  }

  function popSettingsSubpage() {
    if (state.settingsStack.length > 1) {
      state.settingsStack.pop();
      openSettingsSubpage(state.settingsStack[state.settingsStack.length - 1], { push: false });
    } else {
      openSettingsSubpage('settings-root', { push: false });
    }
  }

  $$('[data-open-sub]').forEach(row => {
    row.addEventListener('click', () => openSettingsSubpage(row.dataset.openSub));
    row.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        row.click();
      }
    });
  });
  $$('[data-back-root]').forEach((btn) => btn.addEventListener('click', () => openSettingsSubpage('settings-root', { push: false })));
  $$('[data-back-prev]').forEach((btn) => btn.addEventListener('click', () => popSettingsSubpage()));

  // ---------- UNIVERSAL BATCH SELECTION ENGINE ----------
  function enterBatchMode(scope) {
    if (state.batch.scope === scope) {
      exitBatchMode();
      return;
    }
    state.batch.scope = scope;
    state.batch.selected = new Set();
    updateBatchBar();
    rerenderBatchScope(scope);
  }

  function exitBatchMode() {
    const prev = state.batch.scope;
    state.batch.scope = null;
    state.batch.selected.clear();
    $('#batchBar').hidden = true;
    $('#btnSmsBatchToggle').textContent = '选择';
    $('#btnHistoryBatchToggle').textContent = '选择';
    $('#btnBlBatchToggle').textContent = '批量';
    $('#btnHotspotBlBatch').textContent = '批量';
    if (prev) rerenderBatchScope(prev);
  }

  function rerenderBatchScope(scope) {
    if (scope === 'sms') renderSmsList();
    else if (scope === 'calls' || scope === 'recordings' || scope === 'contacts') renderHistoryOrContacts();
    else if (scope === 'blacklist') renderBlacklist();
    else if (scope === 'hotspot_bl') renderHotspot();
  }

  function toggleBatchItem(key) {
    if (state.batch.selected.has(key)) state.batch.selected.delete(key);
    else state.batch.selected.add(key);
    updateBatchBar();
    rerenderBatchScope(state.batch.scope);
  }

  function updateBatchBar() {
    const scope = state.batch.scope;
    if (!scope) {
      $('#batchBar').hidden = true;
      return;
    }
    $('#batchBar').hidden = false;
    $('#batchCountLabel').textContent = `已选 ${state.batch.selected.size}`;
    $('#batchMarkReadBtn').hidden = scope !== 'sms';
    $('#batchDeleteBtn').disabled = $('#batchMarkReadBtn').disabled = !state.batch.selected.size;
    if (scope === 'sms') $('#btnSmsBatchToggle').textContent = '完成';
    if (['calls', 'recordings', 'contacts'].includes(scope)) $('#btnHistoryBatchToggle').textContent = '完成';
    if (scope === 'blacklist') $('#btnBlBatchToggle').textContent = '完成';
    if (scope === 'hotspot_bl') $('#btnHotspotBlBatch').textContent = '完成';
  }

  $('#batchSelectAll').addEventListener('click', () => {
    const sc = state.batch.scope;
    let allKeys = [];
    if (sc === 'sms') allKeys = state.conversations.map((c) => c.phone);
    else if (sc === 'calls') allKeys = state.records.map((r) => String(r.id));
    else if (sc === 'recordings') allKeys = state.recordings.map((r) => r.filename);
    else if (sc === 'contacts') allKeys = state.contacts.map((c) => String(c.id));
    else if (sc === 'blacklist') allKeys = state.blacklist.map((b) => String(b.id));
    else if (sc === 'hotspot_bl') allKeys = state.hotspotBlacklist.map((b) => String(b.id));

    if (state.batch.selected.size === allKeys.length && allKeys.length > 0) {
      state.batch.selected.clear();
    } else {
      state.batch.selected = new Set(allKeys);
    }
    updateBatchBar();
    rerenderBatchScope(sc);
  });

  $('#batchMarkReadBtn').addEventListener('click', async () => {
    const phones = Array.from(state.batch.selected);
    if (!phones.length) return;
    await api('/api/sms/batch-read', { method: 'POST', body: JSON.stringify({ phones }) });
    showToast(`已标为已读 (${phones.length})`);
    exitBatchMode();
    loadSms($('#smsSearchInput').value);
  });

  $('#batchDeleteBtn').addEventListener('click', async () => {
    const sc = state.batch.scope;
    const keys = Array.from(state.batch.selected);
    if (!keys.length) return showToast('请先选择条目');
    if (!await confirmRemoval(`删除选中的 ${keys.length} 项？`)) return;
    if (sc === 'sms') {
      await api('/api/sms/batch-delete', { method: 'POST', body: JSON.stringify({ phones: keys }) });
      await loadSms($('#smsSearchInput').value);
    } else if (sc === 'calls') {
      await api('/api/calls/batch-delete', { method: 'POST', body: JSON.stringify({ ids: keys.map(Number) }) });
      await loadHistory();
    } else if (sc === 'recordings') {
      await api('/api/recordings/batch-delete', { method: 'POST', body: JSON.stringify({ filenames: keys }) });
      await loadHistory();
    } else if (sc === 'contacts') {
      await api('/api/contacts/batch-delete', { method: 'POST', body: JSON.stringify({ ids: keys.map(Number) }) });
      await loadContacts();
    } else if (sc === 'blacklist') {
      await api('/api/privacy/blacklist/batch-delete', { method: 'POST', body: JSON.stringify({ ids: keys.map(Number) }) });
      await loadBlacklist();
    } else if (sc === 'hotspot_bl') {
      await api('/api/hotspot/blacklist/batch-delete', { method: 'POST', body: JSON.stringify({ ids: keys.map(Number) }) });
      await loadHotspot();
    }
    showToast(`已删除 ${keys.length} 项`);
    exitBatchMode();
  });

  // ---------- TAB 1: DIALER (Adaptive Single / Multi-SIM Call Buttons!) ----------
  function availableSlots(purpose = 'all') {
    const enabled = state.simSlots.filter((s) => s.enabled && (s.slot_id !== 3 || state.settings.esim_enabled !== false));
    const filtered = purpose === 'voice' ? enabled.filter((s) => slotSupportsVoice(s)) : enabled;
    const multi = state.settings.multi_sim_enabled !== false && state.settings.hw_capabilities?.multi_sim_mux !== false;
    if (multi) return filtered;
    const active = filtered.find((s) => s.slot_id === Number(state.settings.active_sim_slot));
    return active ? [active] : filtered.slice(0, 1);
  }

  function preferredSlot(slots, selection) {
    return [selection, state.settings.active_sim_slot, slots[0]?.slot_id]
      .map(Number).find(id => slots.some(s => s.slot_id === id));
  }

  function slotName(id) {
    if (id === 3) return 'eSIM';
    const slot = state.simSlots.find((s) => s.slot_id === id);
    if (slot && slotVendorType(slot) === 'dji') return `DJI ${id}`;
    return `SIM ${id}`;
  }

  function renderAdaptiveDialButtons() {
    const allEnabled = availableSlots('sms');
    const validSms = new Set(allEnabled.map((slot) => slot.slot_id));
    const validVoice = new Set(availableSlots('voice').map((slot) => slot.slot_id));
    for (const option of $$('select[data-select="default_voice_slot"] option')) {
      const val = Number(option.value);
      const slot = state.simSlots.find((s) => s.slot_id === val);
      const noVoice = val !== 0 && slot && !slotSupportsVoice(slot);
      option.disabled = val !== 0 && !validVoice.has(val);
      if (!option.dataset.label) option.dataset.label = option.textContent;
      option.textContent = option.dataset.label + (noVoice ? '（不支持通话）' : option.disabled ? '（不可用）' : '');
    }
    for (const option of $$('select[data-select="default_sms_slot"] option')) {
      const val = Number(option.value);
      option.disabled = val !== 0 && !validSms.has(val);
      if (!option.dataset.label) option.dataset.label = option.textContent;
      option.textContent = option.dataset.label + (option.disabled ? '（不可用）' : '');
    }
    const wrap = $('#dialCallButtonsWrap');
    if (!wrap) return;
    const enabledSlots = availableSlots('voice');
    const defaultSlot = enabledSlots.some(s => s.slot_id === Number(state.settings.default_voice_slot)) ? Number(state.settings.default_voice_slot) : 0;
    if (!enabledSlots.length || state.settings.radio_enabled === false) {
      const onlyData = state.settings.radio_enabled !== false && allEnabled.length > 0 && !enabledSlots.length;
      wrap.innerHTML = `<button class="glass-pill-btn" id="fixDial">${state.settings.radio_enabled === false ? '飞行模式' : onlyData ? '当前仅数据模块（不支持通话）' : '选择 SIM 卡'}</button>`;
      $('#fixDial').onclick = () => {
        switchTab('settings');
        openSettingsSubpage(state.settings.radio_enabled === false ? 'sub-cellular' : 'sub-multisim');
      };
      return;
    }

    // Case 1: Single enabled SIM, OR explicit default dial SIM selected -> Classic single emerald round button
    if (enabledSlots.length <= 1 || defaultSlot > 0) {
      const targetSlot = defaultSlot || enabledSlots[0].slot_id;
      const showBadge = enabledSlots.length > 1 || targetSlot !== 1;
      const badgeTxt = slotName(targetSlot);
      wrap.innerHTML = `
        <button class="call-trigger-btn" style="position:relative;" id="btnDialSingle" data-dial-slot="${targetSlot}" aria-label="拨打">
          ${ICONS.phone}
          ${showBadge ? `<span class="call-trigger-sub">${badgeTxt}</span>` : ''}
        </button>`;
    } else {
      // Case 2: Multi-SIM enabled & NO default dial SIM -> Adaptive side-by-side multi-SIM buttons!
      const compact = enabledSlots.length >= 3 ? 'compact' : '';
      wrap.innerHTML = enabledSlots
        .map((s) => {
          const shortName = s.slot_id === 3 ? 'eSIM' : `卡${s.slot_id}`;
          return `
            <button class="dial-sim-btn s${s.slot_id} ${compact}" data-dial-slot="${s.slot_id}">
              ${ICONS.phone}
              <span>${shortName}</span>
            </button>`;
        })
        .join('');
    }

    wrap.querySelectorAll('[data-dial-slot]').forEach((btn) => {
      btn.addEventListener('click', () => dialPhone(null, Number(btn.dataset.dialSlot)));
    });
  }

  function updateDialDisplay() {
    const number = $('#dialNumberDisplay');
    number.textContent = state.dialInput;
    number.classList.toggle('long-number', state.dialInput.length > 12);
    $('#saveDialContact').hidden = !/^\+?\d+$/.test(state.dialInput) || state.contacts.some(c => c.phone === state.dialInput);
    if (!state.dialInput) {
      $('#dialMatchHint').textContent = '';
      return;
    }
    const found = state.contacts.find((c) => c.phone.includes(state.dialInput));
    $('#dialMatchHint').textContent = found ? `${found.name} · ${found.phone}` : '';
  }

  $('#saveDialContact').addEventListener('click', () => {
    $('#btnAddContact').click();
    $('#ctPhone').value = state.dialInput;
    $('#ctName').focus();
  });

  $$('.dial-key').forEach((btn) => {
    let longTimer = null;
    let longPressed = false;
    btn.addEventListener('pointerdown', () => {
      longPressed = false;
      if (btn.dataset.key === '0' && !state.dialInput) {
        longTimer = setTimeout(() => {
          longTimer = null;
          longPressed = true;
          state.dialInput += '+';
          updateDialDisplay();
        }, 480);
      }
    });
    for (const type of ['pointerup', 'pointercancel', 'pointerleave']) btn.addEventListener(type, () => clearTimeout(longTimer));
    btn.addEventListener('click', () => {
      if (longPressed) { longPressed = false; return; }
      window.LiquidAudio.playDTMF(btn.dataset.key);
      state.dialInput += btn.dataset.key;
      updateDialDisplay();
    });
  });

  $('#btnBackspace').addEventListener('click', () => {
    state.dialInput = state.dialInput.slice(0, -1);
    updateDialDisplay();
  });

  $('#btnPasteDial').addEventListener('click', async () => {
    try {
      const txt = await navigator.clipboard.readText();
      const digits = txt.replace(/[^\d+*#]/g, '');
      if (digits) {
        state.dialInput = digits;
        updateDialDisplay();
      } else showToast('剪贴板无号码');
    } catch { showToast('无剪贴板权限'); }
  });

  let dialing = false;
  async function dialPhone(phone, simSlot = null) {
    if (dialing || state.call.state !== 'idle') return;
    if (state.settings.radio_enabled === false) return showToast('请先关闭飞行模式');
    const slots = availableSlots('voice');
    if (!slots.length) return showToast('当前没有支持语音通话的模组');
    if (simSlot && !slots.some(s => s.slot_id === simSlot)) return showToast('所选卡槽不可用');
    const target = (phone || state.dialInput).trim();
    if (!target || target === '+') return showToast('请输入号码');
    try {
      dialing = true;
      const payload = { phone: target };
      payload.sim_slot = simSlot || preferredSlot(slots, state.settings.default_voice_slot);
      const data = await api('/api/call/dial', { method: 'POST', body: JSON.stringify(payload) });
      updateCallUI(data.call);
    } catch (e) {
      showToast(e.message);
    } finally { dialing = false; }
  }

  // ---------- APPLE 5-BUTTON CIRCULAR ACTIVE CALL STUDIO ----------
  function renderVoicebox() {
    const panel = $('#callVoiceboxPanel');
    if (!state.voicebox.length) { panel.innerHTML = '<p>暂无快捷语音</p>'; return; }
    panel.innerHTML = state.voicebox
      .map(
        (v) => `
        <button class="call-vb-card" data-vb="${escapeHtml(v.id)}">
          <strong style="font-size:14px;">${escapeHtml(v.title)}</strong>
          <span style="font-size:11.5px;opacity:0.75;line-height:1.35;">${escapeHtml(v.text)}</span>
        </button>`
      )
      .join('');
    panel.querySelectorAll('[data-vb]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const preset = state.voicebox.find((x) => x.id === btn.dataset.vb);
        await api('/api/call/voicebox', { method: 'POST', body: JSON.stringify({ preset_id: btn.dataset.vb }) });
        if (preset) window.LiquidAudio.speakVoicebox(preset.text);
        showToast(`正在向对方播放：${preset?.title || ''}`);
      });
    });
  }

  function renderCallStudioState() {
    const c = state.call;
    const micOn = !c.muted;
    const recOn = !!c.recording;
    const held = !!c.held;

    const btnMic = $('#btnCallMic');
    const btnRec = $('#btnCallRec');
    const btnHold = $('#btnCallHold');
    const btnVb = $('#btnCallVoicebox');
    const btnKp = $('#btnCallKeypad');

    btnMic.innerHTML = micOn ? ICONS.micOn : ICONS.micOff;
    btnMic.classList.toggle('is-lit', micOn);

    btnRec.innerHTML = recOn ? ICONS.recOn : ICONS.recOff;
    btnRec.classList.toggle('is-lit', recOn);

    btnHold.innerHTML = held ? ICONS.holdOn : ICONS.holdOff;
    btnHold.classList.toggle('is-lit', held);

    btnVb.innerHTML = ICONS.voicebox;
    btnVb.classList.toggle('is-lit', state.callSubMode === 'voicebox');

    btnKp.innerHTML = ICONS.keypad;
    btnKp.classList.toggle('is-lit', state.callSubMode === 'dtmf');

    // Exact requested expand behavior:
    // Expanding DTMF or Voicebox fills center & hides Primary Row (Mic/Rec/Hold), while keeping Secondary Row (Voicebox & Keypad)!
    const expanded = state.callSubMode !== 'none';
    $('#callPrimaryRow').hidden = expanded;
    $('#callDtmfPanel').hidden = state.callSubMode !== 'dtmf';
    $('#callVoiceboxPanel').hidden = state.callSubMode !== 'voicebox';

    for (const [button, caption, pressed, text] of [
      [btnMic, '#capCallMic', micOn, micOn ? '麦克风' : '已静音'],
      [btnRec, '#capCallRec', recOn, recOn ? '录音中' : '录音'],
      [btnHold, '#capCallHold', held, held ? '已保持' : '保持'],
      [btnVb, '#capCallVoicebox', state.callSubMode === 'voicebox', '快捷语音'],
      [btnKp, '#capCallKeypad', state.callSubMode === 'dtmf', '键盘'],
    ]) {
      button.setAttribute('aria-pressed', String(pressed));
      $(caption).textContent = text;
    }
    $('#callOverlay').classList.toggle('expanded-controls', expanded);
    $('#callOverlay').classList.toggle('show-keypad', state.callSubMode === 'dtmf');
  }

  function updateCallUI(call) {
    if (!call) return;
    const prevState = state.call.state;
    state.call = call;
    const overlay = $('#callOverlay');

    if (call.state === 'idle') {
      overlay.classList.remove('open', 'expanded-controls');
      document.body.classList.remove('in-call');
      state.callSubMode = 'none';
      window.LiquidAudio.stopRingtone();
      window.LiquidAudio.stopCallAudio();
      clearInterval(state.callTimerInterval);
      return;
    }

    overlay.classList.add('open');
    document.body.classList.add('in-call');
    overlay.classList.toggle('connected', call.state === 'active');
    $('#callAvatar').textContent = (call.name || call.phone || '电').slice(0, 1);
    $('#callName').textContent = call.name || call.phone || '未知号码';
    $('#callSubInfo').textContent = [call.name !== call.phone && call.name && call.phone, call.location].filter(Boolean).join(' · ');

    const answerBtn = $('#btnAnswerCall');
    const stage = $('#activeCallStage');

    if (call.state === 'ringing') {
      answerBtn.hidden = false;
      stage.hidden = true;
      $('#callStatusTimer').textContent = '来电响铃中...';
      if (prevState !== 'ringing' && state.settings.web_ringtone_enabled !== false) {
        window.LiquidAudio.startRingtone();
      }
    } else if (call.state === 'dialing') {
      answerBtn.hidden = true;
      stage.hidden = true;
      $('#callStatusTimer').textContent = '正在呼叫...';
      window.LiquidAudio.stopRingtone();
    } else if (call.state === 'active') {
      answerBtn.hidden = true;
      stage.hidden = false;
      window.LiquidAudio.stopRingtone();
      window.LiquidAudio.muted = !!call.muted || !!call.held;

      if (prevState !== 'active') {
        state.callSubMode = 'none';
        let elapsed = call.duration_sec || 0;
        $('#callStatusTimer').textContent = call.held ? '通话已暂停' : fmtDuration(elapsed);
        clearInterval(state.callTimerInterval);
        state.callTimerInterval = setInterval(() => {
          if (state.call.held) {
            $('#callStatusTimer').textContent = '通话已暂停';
          } else {
            elapsed += 1;
            $('#callStatusTimer').textContent = fmtDuration(elapsed);
          }
        }, 1000);
        window.LiquidAudio.startCallAudio($('#callWaveCanvas'), () => state.ws, {
          noiseSuppress: state.settings.web_noise_suppress !== false,
        });
        renderCallStudioState();
      } else {
        if (call.held) $('#callStatusTimer').textContent = '通话已暂停';
        renderCallStudioState();
      }
    }
  }

  $('#btnCallMic').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    const nextMuted = !state.call.muted;
    if (nextMuted) window.LiquidAudio.muted = true;
    try {
      const data = await api('/api/call/mute', { method: 'POST', body: JSON.stringify({ enabled: nextMuted }) });
      updateCallUI(data.call);
    } finally {
      window.LiquidAudio.muted = !!state.call.muted || !!state.call.held;
    }
  }));

  $('#btnCallRec').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    const nextRec = !state.call.recording;
    const data = await api('/api/call/record-toggle', { method: 'POST', body: JSON.stringify({ enabled: nextRec }) });
    updateCallUI(data.call);
  }));

  $('#btnCallHold').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    const nextHeld = !state.call.held;
    const data = await api('/api/call/hold', { method: 'POST', body: JSON.stringify({ enabled: nextHeld }) });
    updateCallUI(data.call);
  }));

  $('#btnCallVoicebox').addEventListener('click', () => {
    state.callSubMode = state.callSubMode === 'voicebox' ? 'none' : 'voicebox';
    renderCallStudioState();
  });

  $('#btnCallKeypad').addEventListener('click', () => {
    state.callSubMode = state.callSubMode === 'dtmf' ? 'none' : 'dtmf';
    renderCallStudioState();
  });

  $$('#callDtmfPanel [data-dtmf]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      window.LiquidAudio.playDTMF(btn.dataset.dtmf);
      await api('/api/call/dtmf', { method: 'POST', body: JSON.stringify({ digit: btn.dataset.dtmf }) });
    });
  });

  $('#btnAnswerCall').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    const data = await api('/api/call/answer', { method: 'POST' });
    updateCallUI(data.call);
  }));

  $('#btnHangupCall').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    const data = await api('/api/call/hangup', { method: 'POST' });
    updateCallUI(data.call);
    showToast('通话已挂断');
  }));

  // ---------- TAB 2: SMS, UPGRADED OTP RADAR, SIM PICKER & MMS ATTACHMENTS ----------
  let listVersion = 0;
  async function loadSms(search = $('#smsSearchInput').value) {
    const version = ++listVersion;
    const q = search ? `?search=${encodeURIComponent(search)}` : '';
    const data = await api(`/api/sms/conversations${q}`);
    if (version !== listVersion) return;
    state.conversations = data.conversations || [];
    state.otps = data.otps || [];
    renderOtpRadar();
    renderSmsList();
  }

  $('#otpRadarToggle').addEventListener('click', (e) => {
    if (e.target.closest('button')) return;
    state.otpCollapsed = !state.otpCollapsed;
    $('#otpRadarList').hidden = state.otpCollapsed;
    $('#otpRadarToggle').setAttribute('aria-expanded', String(!state.otpCollapsed));
  });

  const OTP_RADAR_TTL_SEC = 30;

  function renderOtpRadar() {
    const list = $('#otpRadarList');
    const nowMs = Date.now();
    // Register first-seen timestamp for each active OTP (30s Radar display window)
    state.otps.forEach((o) => {
      if (!state.otpSeenAt[o.id]) state.otpSeenAt[o.id] = nowMs;
    });

    // Auto-dismiss from Radar after 30 seconds WITHOUT deleting the underlying SMS!
    const expired = [];
    const visible = [];
    for (const o of state.otps) {
      const elapsedSec = (nowMs - state.otpSeenAt[o.id]) / 1000;
      if (elapsedSec >= OTP_RADAR_TTL_SEC) expired.push(o);
      else visible.push({ ...o, remainSec: Math.max(0, Math.ceil(OTP_RADAR_TTL_SEC - elapsedSec)) });
    }

    if (expired.length) {
      state.otps = visible;
      expired.forEach((o) => {
        delete state.otpSeenAt[o.id];
        api(`/api/sms/${o.id}/dismiss-radar`, { method: 'POST' }).catch(() => {});
      });
    }

    $('#otpRadarSection').hidden = !visible.length;
    $('#otpCountPill').textContent = String(visible.length);
    list.hidden = state.otpCollapsed;
    if (!visible.length) {
      list.innerHTML = `<div style="font-size:12px;color:var(--text-muted);margin-top:8px;">暂无新验证码</div>`;
      return;
    }
    list.innerHTML = visible
      .slice(0, 4)
      .map((o) => {
        const pct = Math.max(0, Math.min(100, (o.remainSec / OTP_RADAR_TTL_SEC) * 100));
        return `
          <div class="otp-item-pro" data-copy-card="${escapeHtml(o.otp_code)}" data-sms-id="${o.id}">
            <div style="min-width:0;">
              <div style="font-size:11.5px;color:var(--text-muted);font-weight:700;">${escapeHtml(o.otp_source || '验证')} · <span class="otp-sec-left" data-sec-id="${o.id}">${o.remainSec}s</span></div>
              <div class="otp-code-val sensitive-val">${escapeHtml(o.otp_code)}</div>
            </div>
            <div style="display:flex;align-items:center;gap:6px;">
              <span class="glass-pill-btn sm primary otp-copy-tag">复制</span>
              <button class="icon-round-btn" style="width:28px;height:28px;font-size:14px;" data-dismiss-otp="${o.id}" title="从雷达移除（保留短信）" aria-label="移除"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
            </div>
            <div class="otp-progress-track"><div class="otp-progress-bar" data-bar-id="${o.id}" style="width:${pct.toFixed(0)}%;"></div></div>
          </div>`;
      })
      .join('');

    list.querySelectorAll('[data-dismiss-otp]').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const id = Number(btn.dataset.dismissOtp);
        delete state.otpSeenAt[id];
        state.otps = state.otps.filter((x) => x.id !== id);
        renderOtpRadar();
        await api(`/api/sms/${id}/dismiss-radar`, { method: 'POST' });
      });
    });

    list.querySelectorAll('[data-copy-card]').forEach((card) => {
      card.addEventListener('click', async () => {
        const code = card.dataset.copyCard;
        try { await navigator.clipboard.writeText(code); } catch {}
        card.classList.add('copied');
        const tag = card.querySelector('.otp-copy-tag');
        if (tag) tag.textContent = '已复制';
        await api(`/api/sms/${card.dataset.smsId}/read`, { method: 'POST' });
        showToast(state.settings.auto_burn_otp ? `已复制 ${code}（60秒后阅后即焚）` : `已复制 ${code}`);
      });
    });
  }

  // Live 1-second OTP Radar 30s countdown ticker (auto-removes from Radar without deleting SMS!)
  setInterval(() => {
    if (!state.otps.length) return;
    const nowMs = Date.now();
    let needRerender = false;
    for (const o of state.otps) {
      if (!state.otpSeenAt[o.id]) continue;
      const remain = Math.max(0, OTP_RADAR_TTL_SEC - (nowMs - state.otpSeenAt[o.id]) / 1000);
      if (remain <= 0) {
        needRerender = true;
      } else {
        const secEl = document.querySelector(`[data-sec-id="${o.id}"]`);
        const barEl = document.querySelector(`[data-bar-id="${o.id}"]`);
        if (secEl) secEl.textContent = `${Math.ceil(remain)}s`;
        if (barEl) barEl.style.width = `${(remain / OTP_RADAR_TTL_SEC) * 100}%`;
      }
    }
    if (needRerender) renderOtpRadar();
  }, 1000);

  function avatar(name, phone) {
    if (name && name !== phone) return escapeHtml(Array.from(name)[0]);
    return '<svg width="23" height="23" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21a8 7 0 0 1 16 0"/></svg>';
  }

  function emptyList(title, hint = '') {
    return `<div class="empty-list" role="status"><strong>${title}</strong>${hint ? `<span>${hint}</span>` : ''}</div>`;
  }

  function renderSmsList() {
    const totalUnread = state.conversations.reduce((acc, c) => acc + (c.unread || 0), 0);
    const badge = $('#smsUnreadBadge');
    badge.hidden = totalUnread === 0;
    badge.textContent = totalUnread > 99 ? '99+' : String(totalUnread);

    const box = $('#smsConversationList');
    const inBatch = state.batch.scope === 'sms';
    if (!state.conversations.length) {
      box.innerHTML = $('#smsSearchInput').value ? emptyList('没有匹配的信息', '试试其他号码或关键词') : emptyList('暂无信息', '点右上角的写信按钮新建信息');
      return;
    }
    box.innerHTML = state.conversations
      .map((c) => {
        const sel = state.batch.selected.has(c.phone);
        return `
          <div class="sms-row" role="button" tabindex="0" data-phone="${escapeHtml(c.phone)}">
            ${inBatch ? `<span class="batch-check ${sel ? 'selected' : ''}" aria-hidden="true"></span>` : ''}
            <div class="avatar-circle">${avatar(c.name, c.phone)}</div>
            <div class="sms-row-body">
              <div class="sms-row-top">
                <span class="sms-sender sensitive-val">${escapeHtml(c.name || c.phone)}</span>
                <span class="sms-time">${fmtTime(c.last_time)}<i class="chevron"></i></span>
              </div>
              <div class="sms-preview sensitive-val">${escapeHtml(c.last_content)}</div>
            </div>
            ${!inBatch && c.unread ? `<span class="unread-count" aria-label="${Number(c.unread)} 条未读"></span>` : ''}
          </div>`;
      })
      .join('');

    box.querySelectorAll('[data-phone]').forEach((row) => {
      row.addEventListener('click', () => {
        if (state.batch.scope === 'sms') toggleBatchItem(row.dataset.phone);
        else openChatThread(row.dataset.phone);
      });
    });
  }

  $('#btnSmsBatchToggle').addEventListener('click', () => enterBatchMode('sms'));

  function renderChatSimPicker() {
    const box = $('#chatSimSelector');
    if (!box) return;
    const slots = availableSlots('sms');
    state.chatSimSlot = preferredSlot(slots, state.chatSimSlot) || 0;
    if (!slots.length) {
      box.hidden = false;
      box.textContent = '没有可用的 SIM 卡';
      return;
    }
    box.hidden = false;
    box.innerHTML = slots
      .map((s) => {
        const lbl = s.slot_id === 3 ? 'eSIM' : `SIM ${s.slot_id}`;
        const active = Number(state.chatSimSlot) === s.slot_id;
        return `<button type="button" aria-pressed="${active}" class="sim-pick-btn ${active ? 'active' : ''}" data-pick-sim="${s.slot_id}">${lbl}</button>`;
      })
      .join('');
    box.querySelectorAll('[data-pick-sim]').forEach((b) => {
      b.addEventListener('click', () => {
        state.chatSimSlot = Number(b.dataset.pickSim);
        renderChatSimPicker();
      });
    });
  }

  let threadVersion = 0;
  let conversation = 0;
  function closeChat() {
    conversation++;
    threadVersion++;
    $('#chatSheet').classList.remove('open');
    state.currentChatPhone = null;
    state.chatPendingAttach = null;
    $('#chatAttachPreview').hidden = true;
    $('#chatInput').value = '';
    $('#chatSendBtn').disabled = false;
    $('#chatAttachInput').disabled = false;
  }

  async function openChatThread(phone) {
    if (state.currentChatPhone !== phone) {
      closeChat();
      state.chatSimSlot = preferredSlot(availableSlots(), state.settings.default_sms_slot);
    }
    const version = ++threadVersion;
    state.currentChatPhone = phone;
    renderChatSimPicker();

    const contact = state.contacts.find((c) => c.phone === phone);
    $('#chatTitle').textContent = contact?.name || phone;
    $('#chatAvatar').innerHTML = avatar(contact?.name, phone);
    $('#chatSub').textContent = contact ? phone : '';
    let data;
    try { data = await api(`/api/sms/thread/${encodeURIComponent(phone)}`); }
    catch (error) {
      if (version !== threadVersion) return;
      if (!$('#chatSheet').classList.contains('open')) closeChat();
      throw error;
    }
    if (version !== threadVersion) return;
    const box = $('#chatMessages');
    const atEnd = !$('#chatSheet').classList.contains('open') || box.scrollHeight - box.scrollTop - box.clientHeight < 60;
    const previousTop = box.scrollTop;
    box.innerHTML = (data.messages || [])
      .map((m) => {
        let attachHtml = '';
        if (m.attachment_file) {
          const url = `/api/sms/attachments/${encodeURIComponent(m.attachment_file)}?token=${encodeURIComponent(state.token)}`;
          if ((m.attachment_type || '').startsWith('image/')) {
            attachHtml = `<img class="chat-attach-img" src="${url}" alt="${escapeHtml(m.attachment_name || '图片')}" />`;
          } else {
            attachHtml = `<a class="chat-attach-file" href="${url}" target="_blank"><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11 11 20a6 6 0 0 1-8-8l10-10a4 4 0 0 1 6 6L9 18a2 2 0 0 1-3-3l9-9"/></svg> ${escapeHtml(m.attachment_name || m.attachment_file)}</a>`;
          }
        }
        const slotLbl = m.sim_slot ? slotName(Number(m.sim_slot)) : '—';
        return `
          <div class="chat-bubble ${m.direction}">
            ${attachHtml}
            <div class="sensitive-val">${escapeHtml(m.content)}</div>
            <div class="chat-meta">${slotLbl} · ${fmtTime(m.created_at)}${m.direction === 'out' && m.status === 'submitted' ? ' · 已提交' : ''}</div>
          </div>`;
      })
      .join('');
    $('#chatSheet').classList.add('open');
    if (!data.messages?.length) box.innerHTML = emptyList('暂无信息');
    box.scrollTop = atEnd ? box.scrollHeight : previousTop;
    loadSms($('#smsSearchInput').value);
  }

  $('#chatAttachInput').addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const session = conversation;
      e.target.disabled = true;
      const info = await api('/api/sms/attachments', { method: 'POST', body: fd });
      if (conversation !== session) return;
      state.chatPendingAttach = info;
      $('#chatAttachName').textContent = `${info.attachment_name}`;
      $('#chatAttachPreview').hidden = false;
    } catch (err) {
      showToast(err.message);
    } finally {
      e.target.disabled = false;
      e.target.value = '';
    }
  });

  $('#chatAttachClear').addEventListener('click', () => {
    state.chatPendingAttach = null;
    $('#chatAttachPreview').hidden = true;
  });

  $('#chatCloseBtn').addEventListener('click', () => {
    closeChat();
  });

  $('#chatDeleteBtn').addEventListener('click', async () => {
    const phone = state.currentChatPhone;
    if (!phone || !await confirmRemoval('删除这段对话及所有短信？')) return;
    await api(`/api/sms/thread/${encodeURIComponent(phone)}`, { method: 'DELETE' });
    if (state.currentChatPhone === phone) closeChat();
    showToast('会话已删除');
    loadSms($('#smsSearchInput').value);
  });

  $('#chatCallBtn').addEventListener('click', () => {
    const p = state.currentChatPhone;
    if (p) dialPhone(p, state.chatSimSlot);
  });

  async function sendChatMessage() {
    const input = $('#chatInput');
    const button = $('#chatSendBtn');
    const phone = state.currentChatPhone;
    const session = conversation;
    const draft = input.value;
    const attach = state.chatPendingAttach;
    if ($('#chatAttachInput').disabled) return showToast('附件上传中');
    if (!state.chatSimSlot) return showToast('请先启用 SIM 卡');
    if (state.settings.radio_enabled === false) return showToast('请先关闭飞行模式');
    if (!phone || button.disabled || (!draft.trim() && !attach)) return;
    button.disabled = true;
    try {
      await api('/api/sms/send', {
        method: 'POST',
        body: JSON.stringify({
          phone, content: draft.trim(), sim_slot: state.chatSimSlot,
          attachment_file: attach?.attachment_file || null,
          attachment_name: attach?.attachment_name || null,
          attachment_type: attach?.attachment_type || null,
        }),
      });
    } catch (error) {
      if (session === conversation) showToast(error instanceof GatewayError && !error.message.includes('连接中断') ? `${error.message}，草稿已保留` : '未确认发送结果，草稿已保留。请先核对记录');
      return;
    } finally {
      if (session === conversation) button.disabled = false;
    }
    if (session !== conversation) return;
    if (draft === input.value) input.value = '';
    if (attach === state.chatPendingAttach) {
      state.chatPendingAttach = null;
      $('#chatAttachPreview').hidden = true;
    }
    await openChatThread(phone);
  }

  $('#chatSendBtn').addEventListener('click', sendChatMessage);
  $('#chatInput').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing && !e.repeat) sendChatMessage(); });
  let searchTimer;
  $('#smsSearchInput').addEventListener('input', () => {
    if (state.batch.scope === 'sms') exitBatchMode();
    listVersion++;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => loadSms(), 180);
  });

  $('#btnQuickQuery10086').addEventListener('click', () => {
    $('#btnNewSms').click();
    $('#modalTitle').textContent = '向 10086 查询流量';
    $('#newSmsPhone').value = '10086';
    $('#newSmsContent').value = 'CXLL';
  });

  // Backdrop tap-to-close on all sheets
  $$('.sheet-overlay').forEach((ov) => {
    ov.addEventListener('click', (e) => {
      if (e.target === ov) closeSheet(ov);
    });
  });

  function closeSheet(sheet) {
    if (sheet.id === 'chatSheet') closeChat();
    else sheet.classList.remove('open');
  }

  function confirmRemoval(title) {
    const dialog = $('#confirmRemoval');
    if (dialog.open) return Promise.resolve(false);
    $('#removeTitle').textContent = title;
    dialog.returnValue = 'cancel';
    dialog.showModal();
    return new Promise(resolve => dialog.addEventListener('close', () => resolve(dialog.returnValue === 'delete'), { once: true }));
  }

  const fieldNames = {
    newSmsSlot: '发送卡', newSmsPhone: '收件人', newSmsContent: '短信内容', editCallNoteInp: '通话备注',
    epNick: '名称', epCarrier: '运营商', epApn: '专属 APN', epNote: '备注', epColor: '颜色标签',
    epMode: '驱动方案', ctTag: '联系人类型', esimLpa: '激活码', rAction: '匹配后执行', pfProto: '协议',
  };
  function openModal(title, htmlContent) {
    $('#modalTitle').textContent = title;
    $('#modalBody').innerHTML = htmlContent;
    for (const input of $$('#modalBody .glass-input')) {
      const label = document.createElement('label');
      label.className = 'field-label';
      label.htmlFor = input.id;
      label.textContent = fieldNames[input.id] || input.placeholder?.split('（')[0] || title;
      if (['ctPhone', 'newSmsPhone'].includes(input.id)) input.type = 'tel';
      input.before(label);
    }
    $('#modalBody').scrollTop = 0;
    $('#modalSheet').classList.add('open');
  }
  $('#modalCloseBtn').addEventListener('click', () => $('#modalSheet').classList.remove('open'));

  $('#btnNewSms').addEventListener('click', () => {
    let newAttach = null;
    const slots = availableSlots('sms');
    const selected = preferredSlot(slots, state.settings.default_sms_slot);
    const slotOpts = slots
      .map((s) => `<option value="${s.slot_id}" ${s.slot_id === selected ? 'selected' : ''}>${s.slot_id === 3 ? 'eSIM' : `SIM ${s.slot_id}`}${s.carrier ? ` (${escapeHtml(s.carrier)})` : ''}</option>`)
      .join('');
    openModal(
      '新建信息',
      `
      <select class="glass-input" id="newSmsSlot">${slotOpts || '<option value="">没有可用的 SIM 卡</option>'}</select>
      <input class="glass-input" id="newSmsPhone" placeholder="收件人号码" />
      <textarea class="glass-input" id="newSmsContent" rows="4" placeholder="短信内容"></textarea>
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
        <label class="glass-pill-btn sm" role="button" tabindex="0" style="cursor:pointer;"><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11 11 20a6 6 0 0 1-8-8l10-10a4 4 0 0 1 6 6L9 18a2 2 0 0 1-3-3l9-9"/></svg> 添加附件<input type="file" id="newSmsFile" hidden /></label>
        <span id="newSmsFileLbl" style="font-size:12px;color:var(--text-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"></span>
      </div>
      <button class="glass-pill-btn primary" id="confirmNewSms">发送</button>
    `
    );
    $('#newSmsFile').addEventListener('change', async (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      const fd = new FormData();
      fd.append('file', f);
      const send = $('#confirmNewSms');
      const label = $('#newSmsFileLbl');
      send.disabled = true;
      e.target.disabled = true;
      try {
        newAttach = await api('/api/sms/attachments', { method: 'POST', body: fd });
        label.textContent = newAttach.attachment_name;
      } finally {
        send.disabled = false;
        e.target.disabled = false;
      }
    });
    $('#confirmNewSms').addEventListener('click', async () => {
      const phone = $('#newSmsPhone').value.trim();
      const content = $('#newSmsContent').value.trim();
      const sim_slot = Number($('#newSmsSlot').value);
      if (!availableSlots().some(s => s.slot_id === sim_slot)) return showToast('请先选择可用的 SIM 卡');
      if (state.settings.radio_enabled === false) return showToast('请先关闭飞行模式');
      if (!phone || (!content && !newAttach)) return showToast('请填写号码与内容或附件');
      const send = $('#confirmNewSms');
      if (send.disabled) return;
      send.disabled = true;
      try {
        await api('/api/sms/send', {
          method: 'POST',
          body: JSON.stringify({
            phone,
            content,
            sim_slot,
            attachment_file: newAttach?.attachment_file || null,
            attachment_name: newAttach?.attachment_name || null,
            attachment_type: newAttach?.attachment_type || null,
          }),
        });
      } finally { send.disabled = false; }
      if (!send.isConnected || !$('#modalSheet').classList.contains('open')) return;
      $('#modalSheet').classList.remove('open');
      openChatThread(phone);
    });
  });

  // ---------- TAB 3: HISTORY, DEDICATED RECORDINGS VAULT & CONTACTS ----------
  async function loadContacts() {
    const data = await api('/api/contacts');
    state.contacts = data.contacts || [];
    renderVipStrip();
    updateDialDisplay();
    if (state.historyFilter === 'contacts') renderHistoryOrContacts();
  }

  function renderVipStrip() {
    const starred = state.contacts.filter((c) => c.starred || c.tag === 'vip');
    $('#vipStrip').innerHTML = starred
      .map(
        (c) => `
        <div class="vip-chip" data-quick-dial="${escapeHtml(c.phone)}">
          <div class="avatar-circle">${avatar(c.name, c.phone)}</div>
          <div>
            <div style="font-size:13px;font-weight:700;line-height:1.15;">${escapeHtml(c.name)}</div>
            <div style="font-size:10.5px;color:var(--text-muted);" class="sensitive-val">${escapeHtml(c.phone)}</div>
          </div>
        </div>`
      )
      .join('');
    $$('.vip-chip').forEach((chip) => chip.addEventListener('click', () => dialPhone(chip.dataset.quickDial)));
  }

  async function loadHistory() {
    if (state.historyFilter === 'contacts') {
      await loadContacts();
      return;
    }
    if (state.historyFilter === 'recordings') {
      const data = await api('/api/recordings');
      state.recordings = data.recordings || [];
      renderHistoryOrContacts();
      return;
    }
    const filter = state.historyFilter;
    const data = await api(`/api/calls?filter_type=${encodeURIComponent(filter)}`);
    if (filter !== state.historyFilter) return;
    state.records = data.records || [];
    renderHistoryOrContacts();
  }

  $('#btnHistoryBatchToggle').addEventListener('click', () => {
    const scope = state.historyFilter === 'recordings' ? 'recordings' : state.historyFilter === 'contacts' ? 'contacts' : 'calls';
    enterBatchMode(scope);
  });

  function renderHistoryOrContacts() {
    const container = $('#historyListContainer');
    $('#historyTitle').textContent = { all: '最近通话', missed: '未接来电', recordings: '录音', contacts: '通讯录' }[state.historyFilter];
    for (const btn of $$('#historyFilterBar .seg-btn')) btn.setAttribute('aria-pressed', String(btn.dataset.filter === state.historyFilter));

    // 1. Dedicated Recordings Vault (独立存放)
    if (state.historyFilter === 'recordings') {
      const inBatch = state.batch.scope === 'recordings';
      if (!state.recordings.length) {
        container.innerHTML = emptyList('暂无录音', '通话中开启录音后，可在这里收听');
        return;
      }
      container.innerHTML = state.recordings
        .map((r) => {
          const sel = state.batch.selected.has(r.filename);
          const url = `/api/recordings/${encodeURIComponent(r.filename)}?token=${encodeURIComponent(state.token)}`;
          return `
            <div class="record-card" data-rec-file="${escapeHtml(r.filename)}">
              <div class="record-top">
                <div style="display:flex;align-items:center;gap:10px;min-width:0;">
                  ${inBatch ? `<span class="batch-check ${sel ? 'selected' : ''}" aria-hidden="true"></span>` : ''}
                  <div style="min-width:0;">
                    <div style="font-weight:700;font-size:14.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zM5 10v1a7 7 0 0 0 14 0v-1M12 18v4M9 22h6"/></svg> ${escapeHtml(r.name || r.filename)}</div>
                    <div style="font-size:11.5px;color:var(--text-muted);">${fmtTime(r.created_at)} · ${fmtDuration(r.duration_sec)} · ${fmtBytes(r.size_bytes)}</div>
                  </div>
                </div>
                ${!inBatch ? `<a class="glass-pill-btn sm" href="${url}" download="${escapeHtml(r.filename)}" style="text-decoration:none;">下载</a>` : ''}
              </div>
              <audio preload="none" controls style="width:100%;height:34px;" src="${url}"></audio>
            </div>`;
        })
        .join('');
      if (inBatch) {
        container.querySelectorAll('[data-rec-file]').forEach((card) => {
          card.addEventListener('click', (e) => {
            if (e.target.tagName === 'AUDIO') return;
            toggleBatchItem(card.dataset.recFile);
          });
        });
      }
      return;
    }

    // 2. Contacts
    if (state.historyFilter === 'contacts') {
      const inBatch = state.batch.scope === 'contacts';
      if (!state.contacts.length) { container.innerHTML = emptyList('暂无联系人', '点右上角的加号添加联系人'); return; }
      container.innerHTML = state.contacts
        .map((c) => {
          const sel = state.batch.selected.has(String(c.id));
          return `
            <div class="record-card" data-ct-id="${c.id}">
              <div class="record-top">
                <div style="display:flex;align-items:center;gap:10px;">
                  ${inBatch ? `<span class="batch-check ${sel ? 'selected' : ''}" aria-hidden="true"></span>` : ''}
                  <div class="avatar-circle">${avatar(c.name, c.phone)}</div>
                  <div>
                    <div style="font-weight:700;font-size:15px;">${escapeHtml(c.name)} ${c.tag !== 'normal' ? `<span class="dir-tag ${c.tag}">${c.tag === 'vip' ? 'VIP' : '黑名单'}</span>` : ''}</div>
                    <div style="font-size:12px;color:var(--text-muted);" class="sensitive-val">${escapeHtml(c.phone)}</div>
                  </div>
                </div>
                ${!inBatch ? `<div style="display:flex;gap:6px;"><button class="glass-pill-btn sm primary" data-c-dial="${escapeHtml(c.phone)}" aria-label="呼叫"><svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 3h3l2 5-2.5 2a16 16 0 0 0 6.5 6.5l2-2.5 5 2v3a2 2 0 0 1-2 2A18 18 0 0 1 3 5a2 2 0 0 1 2-2Z"/></svg></button><button class="glass-pill-btn sm" data-c-sms="${escapeHtml(c.phone)}" aria-label="发信息"><svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21.5 11c0 4.6-4.3 8-9.5 8-1.1 0-2-.1-3-.4L4 21l1-4.8A7.2 7.2 0 0 1 2.5 11c0-4.5 4.3-8 9.5-8s9.5 3.5 9.5 8Z"/></svg></button></div>` : ''}
              </div>
            </div>`;
        })
        .join('');
      if (inBatch) {
        container.querySelectorAll('[data-ct-id]').forEach((card) => card.addEventListener('click', () => toggleBatchItem(card.dataset.ctId)));
      } else {
        container.querySelectorAll('[data-c-dial]').forEach((b) => b.addEventListener('click', () => dialPhone(b.dataset.cDial)));
        container.querySelectorAll('[data-c-sms]').forEach((b) => b.addEventListener('click', () => openChatThread(b.dataset.cSms)));
      }
      return;
    }

    // 3. Call History
    const inBatch = state.batch.scope === 'calls';
    if (!state.records.length) {
      container.innerHTML = emptyList(state.historyFilter === 'missed' ? '暂无未接来电' : '暂无通话记录');
      return;
    }
    const dirLabels = { in: '已接', out: '已拨', missed: '未接', voicemail: '留言' };
    container.innerHTML = state.records
      .map((r) => {
        const sel = state.batch.selected.has(String(r.id));
        return `
          <div class="record-card recent-row ${r.direction === 'missed' ? 'missed-call' : ''}" data-call-id="${r.id}">
            ${inBatch ? `<span class="batch-check ${sel ? 'selected' : ''}" aria-hidden="true"></span>` : ''}
            <div class="avatar-circle">${avatar(r.name, r.phone)}</div>
            <div class="recent-details">
              <strong class="sensitive-val">${escapeHtml(r.name || r.phone)}</strong>
              <div class="recent-meta">
                ${dirLabels[r.direction] || '通话'}${r.name && r.name !== r.phone ? ` · <span class="sensitive-val">${escapeHtml(r.phone)}</span>` : ''}${r.duration_sec > 0 ? ` · ${fmtDuration(r.duration_sec)}` : ''}${r.recording_file ? ' · 录音' : ''}
              </div>
              ${r.note ? `<div class="call-note sensitive-val">${escapeHtml(r.note)}</div>` : ''}
            </div>
            <time>${fmtTime(r.created_at)}</time>
            ${!inBatch ? `<div class="recent-actions">
              <button aria-label="备注" title="备注" data-r-note="${r.id}" data-cur-note="${escapeHtml(r.note || '')}"><svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4H6a3 3 0 0 0-3 3v11a3 3 0 0 0 3 3h11a3 3 0 0 0 3-3v-8M18 3a2 2 0 0 1 3 3l-9 9-4 1 1-4Z"/></svg></button>
              <button aria-label="回拨" title="回拨" data-r-dial="${escapeHtml(r.phone)}"><svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 3h3l2 5-2.5 2a16 16 0 0 0 6.5 6.5l2-2.5 5 2v3a2 2 0 0 1-2 2A18 18 0 0 1 3 5a2 2 0 0 1 2-2Z"/></svg></button>
            </div>` : ''}
          </div>`;
      })
      .join('');

    if (inBatch) {
      container.querySelectorAll('[data-call-id]').forEach((card) => card.addEventListener('click', () => toggleBatchItem(card.dataset.callId)));
    } else {
      container.querySelectorAll('[data-r-dial]').forEach((b) => b.addEventListener('click', () => dialPhone(b.dataset.rDial)));
      container.querySelectorAll('[data-r-note]').forEach((b) => {
        b.addEventListener('click', () => {
          openModal('通话备注', `<input class="glass-input" id="editCallNoteInp" value="${escapeHtml(b.dataset.curNote)}" /><button class="glass-pill-btn primary" id="saveCallNoteBtn">保存</button>`);
          $('#saveCallNoteBtn').addEventListener('click', async () => {
            await api(`/api/calls/${b.dataset.rNote}/note`, { method: 'POST', body: JSON.stringify({ note: $('#editCallNoteInp').value.trim() }) });
            $('#modalSheet').classList.remove('open');
            loadHistory();
          });
        });
      });
    }
  }

  $$('#historyFilterBar .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      exitBatchMode();
      $$('#historyFilterBar .seg-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.historyFilter = btn.dataset.filter;
      loadHistory();
    });
  });

  $('#btnAddContact').addEventListener('click', () => {
    openModal(
      '新增联系人',
      `
      <input class="glass-input" id="ctName" placeholder="姓名" />
      <input class="glass-input" id="ctPhone" placeholder="电话号码" />
      <select class="glass-input" id="ctTag">
        <option value="normal">普通</option>
        <option value="vip">VIP 白名单</option>
        <option value="blocked">黑名单</option>
      </select>
      <button class="glass-pill-btn primary" id="confirmAddContact">保存</button>
    `
    );
    $('#confirmAddContact').addEventListener('click', event => runOnce(event.currentTarget, async () => {
      const name = $('#ctName').value.trim();
      const phone = $('#ctPhone').value.trim();
      if (!name || !phone) return showToast('请填写完整');
      await api('/api/contacts', { method: 'POST', body: JSON.stringify({ name, phone, tag: $('#ctTag').value, starred: $('#ctTag').value === 'vip' ? 1 : 0 }) });
      $('#modalSheet').classList.remove('open');
      loadContacts();
    }));
  });

  // ---------- MULTI-SIM SLOTS UI ----------
  function renderSimSlots() {
    const box = $('#simSlotsContainer');
    if (!box) return;
    const activeId = Number(state.settings.active_sim_slot || 1);
    box.innerHTML = state.simSlots
      .map(
        (s) => {
          const isDji = slotVendorType(s) === 'dji';
          const vBadge = s.modem_id ? `<span class="dir-tag ${isDji ? 'voicemail' : 'in'}">${isDji ? 'DJI 4G' : 'EC20'}</span>` : '';
          const capDesc = isDji ? '短信 · 数据' : '语音 · 短信 · 数据';
          return `
        <div class="slot-card ${s.slot_id === activeId ? 'active-slot' : ''}">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
            <div>
              <div style="font-size:14.5px;font-weight:700;">${escapeHtml(s.label)} ${vBadge} ${s.slot_id === activeId ? '<span class="dir-tag in">主卡</span>' : ''}</div>
              <div style="font-size:12px;color:var(--text-muted);" class="sensitive-val">${escapeHtml(s.carrier || '—')} · ${capDesc}${s.phone_number || s.iccid ? ` · ${escapeHtml(s.phone_number || s.iccid)}` : ''}</div>
            </div>
            <apple-switch size="sm" data-slot-toggle="${s.slot_id}" ${s.enabled ? 'checked' : ''}></apple-switch>
          </div>
          ${s.slot_id !== activeId ? `<button class="glass-pill-btn sm" data-slot-activate="${s.slot_id}">切为主卡槽</button>` : ''}
        </div>`;
        }
      )
      .join('');

    box.querySelectorAll('[data-slot-toggle]').forEach((sw) => {
      sw.addEventListener('change', async (e) => {
        sw.loading = true;
        try {
          const res = await api(`/api/sim/slot/${sw.dataset.slotToggle}/toggle`, { method: 'POST', body: JSON.stringify({ enabled: e.detail.checked }) });
          state.simSlots = res.slots;
          renderSimSlots();
          renderAdaptiveDialButtons();
          renderChatSimPicker();
        } catch (err) {
          sw.checked = !e.detail.checked;
          showToast(err.message);
        } finally { sw.loading = false; }
      });
    });
    box.querySelectorAll('[data-slot-activate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const res = await api(`/api/sim/slot/${btn.dataset.slotActivate}/activate`, { method: 'POST' });
          state.simSlots = res.slots;
          applySettings(res.settings);
          updateTelemetryUI(res.telemetry);
          renderSimSlots();
          showToast(`已切换至卡槽 ${btn.dataset.slotActivate}`);
        } catch (err) {
          showToast(err.message);
        } finally {
          btn.disabled = false;
        }
      });
    });
  }

  // ---------- DUAL-MODE eSIM ENGINE + FALLBACK MODAL ----------
  function showEsimFallbackModal(res, retryFn, switchAltFn) {
    $('#esimFallbackMsg').textContent = res.error || '当前 eSIM 方案通信失败';
    $('#esimFallbackLogs').textContent = (res.probe_logs || []).join('\n');
    const shortAlt = res.alternative_mode === 'card_apdu' ? '方案 B（实体可写卡）' : '方案 A（独立模组）';
    $('#btnEsimSwitchAlt').textContent = `手动确认，尝试 ${shortAlt}`;
    state.esimFallback = { retryFn, switchAltFn, altMode: res.alternative_mode };
    $('#esimFallbackOverlay').classList.add('open');
  }

  $('#btnEsimCancelFallback').addEventListener('click', () => {
    $('#esimFallbackOverlay').classList.remove('open');
    state.esimFallback = null;
  });

  $('#btnEsimRetry').addEventListener('click', async () => {
    const fn = state.esimFallback?.retryFn;
    $('#esimFallbackOverlay').classList.remove('open');
    if (fn) await fn();
  });

  $('#btnEsimSwitchAlt').addEventListener('click', async () => {
    const fn = state.esimFallback?.switchAltFn;
    const alt = state.esimFallback?.altMode;
    $('#esimFallbackOverlay').classList.remove('open');
    if (fn && alt) await fn(alt);
  });

  async function runEsimDetect(overrideMode = null) {
    const res = await api('/api/esim/detect', { method: 'POST', body: JSON.stringify({ override_mode: overrideMode }) });
    $('#esimProbeBox').hidden = false;
    $('#esimProbeLogs').textContent = (res.probe_logs || []).join('\n');
    if (res.ok) {
      await loadSettings();
      showToast(`已启用：${res.mode_name}`);
    } else if (res.suggest_fallback && state.settings.esim_auto_fallback_prompt !== false) {
      showEsimFallbackModal(res, () => runEsimDetect(overrideMode), (alt) => runEsimDetect(alt));
    } else {
      showToast(res.error || '探测失败');
    }
  }

  $('#btnDetectEsim').addEventListener('click', () => runEsimDetect(null));

  function renderEsimProfiles() {
    const box = $('#esimProfilesList');
    if (!box) return;
    if (!state.esimProfiles.length) {
      box.innerHTML = `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">暂无 eSIM，点“写入”添加</div>`;
      return;
    }
    const colorMap = {
      emerald: '#10b981',
      blue: '#007aff',
      purple: '#8b5cf6',
      amber: '#f59e0b',
      rose: '#f43f5e',
    };
    box.innerHTML = state.esimProfiles
      .map((p) => {
        const dotColor = colorMap[p.color] || '#8b5cf6';
        const extras = [p.carrier, p.apn ? `APN:${p.apn}` : '', p.note || ''].filter(Boolean).join(' · ');
        return `
        <div class="setting-row">
          <div class="setting-info" style="cursor:pointer;" data-esim-edit="${p.id}">
            <div class="setting-title" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <span class="sim-label" aria-hidden="true" style="color:${dotColor};"></span>
              <span>${escapeHtml(p.nickname)}</span>
              <span class="scheme-pill">${p.backend_mode === 'module_native' ? '方案A' : '方案B'}</span>
            </div>
            <div class="setting-desc sensitive-val">${escapeHtml(extras || p.iccid)}</div>
          </div>
          <div style="display:flex;align-items:center;gap:6px;">
            <button class="glass-pill-btn sm" data-esim-edit="${p.id}">编辑</button>
            <apple-switch size="sm" data-esim-toggle="${p.id}" ${p.active ? 'checked' : ''}></apple-switch>
            <button class="icon-round-btn" style="width:28px;height:28px;font-size:13px;" data-esim-del="${p.id}" aria-label="移除"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
          </div>
        </div>`;
      })
      .join('');

    box.querySelectorAll('[data-esim-edit]').forEach((el) => {
      el.addEventListener('click', () => {
        const p = state.esimProfiles.find((x) => String(x.id) === el.dataset.esimEdit);
        if (!p) return;
        openModal(
          '编辑 eSIM',
          `
          <input class="glass-input" id="epNick" value="${escapeHtml(p.nickname)}" placeholder="自定义名称（如 香港保号卡）" />
          <input class="glass-input" id="epCarrier" value="${escapeHtml(p.carrier)}" placeholder="运营商显示名" />
          <input class="glass-input" id="epApn" value="${escapeHtml(p.apn || '')}" placeholder="专属 APN（可选，如 cmlink）" />
          <input class="glass-input" id="epNote" value="${escapeHtml(p.note || '')}" placeholder="备注（套餐到期/余额等）" />
          <select class="glass-input" id="epColor">
            <option value="purple" ${(p.color || 'purple') === 'purple' ? 'selected' : ''}>极光紫标签</option>
            <option value="emerald" ${p.color === 'emerald' ? 'selected' : ''}>翠绿标签</option>
            <option value="blue" ${p.color === 'blue' ? 'selected' : ''}>天空蓝标签</option>
            <option value="amber" ${p.color === 'amber' ? 'selected' : ''}>琥珀橙标签</option>
            <option value="rose" ${p.color === 'rose' ? 'selected' : ''}>玫红标签</option>
          </select>
          <select class="glass-input" id="epMode">
            <option value="card_apdu" ${p.backend_mode === 'card_apdu' ? 'selected' : ''}>方案 B · 实体可写卡 APDU</option>
            <option value="module_native" ${p.backend_mode === 'module_native' ? 'selected' : ''}>方案 A · 独立 eSIM 模组</option>
          </select>
          <div style="font-size:11.5px;color:var(--text-muted);font-family:monospace;">ICCID ${escapeHtml(p.iccid || "—")}</div>
          <button class="glass-pill-btn primary" id="confirmEsimEdit">保存修改</button>
        `
        );
        $('#confirmEsimEdit').addEventListener('click', event => runOnce(event.currentTarget, async () => {
          const res = await api(`/api/esim/profiles/${p.id}`, {
            method: 'PATCH',
            body: JSON.stringify({
              nickname: $('#epNick').value.trim(),
              carrier: $('#epCarrier').value.trim(),
              apn: $('#epApn').value.trim(),
              note: $('#epNote').value.trim(),
              color: $('#epColor').value,
              backend_mode: $('#epMode').value,
            }),
          });
          $('#modalSheet').classList.remove('open');
          state.esimProfiles = res.profiles;
          if (res.slots) state.simSlots = res.slots;
          renderEsimProfiles();
          renderSimSlots();
          showToast('已保存 eSIM');
        }));
      });
    });

    box.querySelectorAll('[data-esim-toggle]').forEach((sw) => {
      sw.addEventListener('change', async (e) => {
        const pid = sw.dataset.esimToggle;
        const targetActive = e.detail.checked;
        const doToggle = async (overrideMode = null) => {
          sw.loading = true;
          try {
            const res = await api(`/api/esim/profiles/${pid}/toggle`, {
              method: 'POST',
              body: JSON.stringify({ active: targetActive, override_mode: overrideMode }),
            });
            if (res.ok) {
              state.esimProfiles = res.profiles;
              if (res.slots) state.simSlots = res.slots;
              renderEsimProfiles();
              renderSimSlots();
              renderAdaptiveDialButtons();
            } else if (res.suggest_fallback) {
              sw.checked = !targetActive;
              showEsimFallbackModal(res, () => doToggle(overrideMode), (alt) => doToggle(alt));
            }
          } finally {
            sw.loading = false;
          }
        };
        await doToggle(null);
      });
    });

    box.querySelectorAll('[data-esim-del]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (!await confirmRemoval('删除这张 eSIM？')) return;
        const res = await api(`/api/esim/profiles/${btn.dataset.esimDel}`, { method: 'DELETE' });
        state.esimProfiles = res.profiles;
        renderEsimProfiles();
      });
    });
  }

  $('#btnAddEsim').addEventListener('click', () => {
    openModal(
      '写入新 eSIM（自动双方案）',
      `
      <input class="glass-input" id="esimNick" placeholder="卡名称（如 日本漫游卡）" />
      <input class="glass-input" id="esimLpa" placeholder="LPA:1$SM-DP+$激活码" style="font-family:monospace;" />
      <button class="glass-pill-btn primary" id="confirmEsimWrite">下载并写入</button>
    `
    );
    $('#confirmEsimWrite').addEventListener('click', async () => {
      const nickname = $('#esimNick').value.trim() || '新 eSIM';
      const activation_code = $('#esimLpa').value.trim();
      const doDownload = async (overrideMode = null) => {
        const res = await api('/api/esim/download', {
          method: 'POST',
          body: JSON.stringify({ nickname, activation_code, override_mode: overrideMode }),
        });
        if (res.ok) {
          $('#modalSheet').classList.remove('open');
          state.esimProfiles = res.profiles;
          renderEsimProfiles();
          await loadSettings();
          showToast(`eSIM 写入成功`);
        } else if (res.suggest_fallback) {
          showEsimFallbackModal(res, () => doDownload(overrideMode), (alt) => doDownload(alt));
        }
      };
      try { await doDownload(null); } catch (e) { showToast(e.message); }
    });
  });

  // ---------- HOTSPOT (Wi-Fi 7 / Host AP / USB / CAPTIVE PORTAL / MAC BLACKLIST) ----------
  async function loadHotspot() {
    const data = await api('/api/hotspot/status');
    state.hotspotClients = data.clients || [];
    state.hotspotBlacklist = data.blacklist || [];
    $('#portalCustomState').textContent = data.custom_portal_installed ? '已加载自定义 ZIP 认证页' : '默认认证页';
    renderHotspot();
  }

  function renderHotspot() {
    const clBox = $('#hotspotClientsList');
    if (clBox) {
      clBox.innerHTML = state.hotspotClients.length
        ? state.hotspotClients
            .map(
              (c) => `
              <div class="setting-row">
                <div class="setting-info">
                  <div class="setting-title">${escapeHtml(c.name)} <span class="dir-tag ${c.authed ? 'in' : 'missed'}">${c.authed ? '已放行' : '待验证'}</span></div>
                  <div class="setting-desc">${escapeHtml(c.link)} · ${escapeHtml(c.ip)} · ${escapeHtml(c.mac)}</div>
                </div>
                <button class="glass-pill-btn sm danger" data-block-mac="${escapeHtml(c.mac)}" data-block-name="${escapeHtml(c.name)}">拉黑</button>
              </div>`
            )
            .join('')
        : `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">当前无接入终端</div>`;

      clBox.querySelectorAll('[data-block-mac]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          await api('/api/hotspot/blacklist', {
            method: 'POST',
            body: JSON.stringify({ mac: btn.dataset.blockMac, device_name: btn.dataset.blockName }),
          });
          showToast(`已拉黑并踢出 ${btn.dataset.blockName}`);
          loadHotspot();
        });
      });
    }

    const blBox = $('#hotspotBlacklistList');
    if (blBox) {
      const inBatch = state.batch.scope === 'hotspot_bl';
      blBox.innerHTML = state.hotspotBlacklist.length
        ? state.hotspotBlacklist
            .map((b) => {
              const sel = state.batch.selected.has(String(b.id));
              return `
                <div class="setting-row" data-hbl-id="${b.id}">
                  <div style="display:flex;align-items:center;gap:10px;">
                    ${inBatch ? `<span class="batch-check ${sel ? 'selected' : ''}" aria-hidden="true"></span>` : ''}
                    <div>
                      <div class="setting-title" style="font-family:monospace;">${escapeHtml(b.mac)}</div>
                      <div class="setting-desc">${escapeHtml(b.device_name || '已拦截设备')}</div>
                    </div>
                  </div>
                  ${!inBatch ? `<button class="glass-pill-btn sm" data-hbl-unblock="${b.id}">移除</button>` : ''}
                </div>`;
            })
            .join('')
        : `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">热点黑名单为空</div>`;

      if (inBatch) {
        blBox.querySelectorAll('[data-hbl-id]').forEach((row) => row.addEventListener('click', () => toggleBatchItem(row.dataset.hblId)));
      } else {
        blBox.querySelectorAll('[data-hbl-unblock]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            await api('/api/hotspot/blacklist/batch-delete', { method: 'POST', body: JSON.stringify({ ids: [Number(btn.dataset.hblUnblock)] }) });
            loadHotspot();
          });
        });
      }
    }
  }

  $('#btnHotspotBlBatch').addEventListener('click', () => enterBatchMode('hotspot_bl'));
  $('#btnAddHotspotBl').addEventListener('click', () => {
    openModal(
      '添加热点 MAC 黑名单',
      `
      <input class="glass-input" id="macInp" placeholder="MAC 地址（如 AA:BB:CC:11:22:33）" style="font-family:monospace;" />
      <input class="glass-input" id="macNameInp" placeholder="设备备注" />
      <button class="glass-pill-btn danger" id="confirmAddMac">加入黑名单</button>
    `
    );
    $('#confirmAddMac').addEventListener('click', async () => {
      const mac = $('#macInp').value.trim();
      if (!mac) return showToast('请输入 MAC 地址');
      await api('/api/hotspot/blacklist', { method: 'POST', body: JSON.stringify({ mac, device_name: $('#macNameInp').value.trim() }) });
      $('#modalSheet').classList.remove('open');
      loadHotspot();
    });
  });

  $('#btnSaveExtWifi').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'ext_wifi_ssid', value: $('#extSsidInput').value.trim() }) });
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'ext_wifi_password', value: $('#extPwdInput').value }) });
    showToast('已保存独立热点设置');
  }));

  $('#btnSaveHostWifi')?.addEventListener('click', event => runOnce(event.currentTarget, async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'host_ap_ssid', value: $('#hostSsidInput').value.trim() }) });
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'host_ap_password', value: $('#hostPwdInput').value }) });
    showToast('已保存板载热点设置');
  }));

  $('#btnSavePortal').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'captive_portal_title', value: $('#portalTitleInput').value.trim() }) });
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'captive_portal_passcode', value: $('#portalPassInput').value.trim() }) });
    showToast('联网认证配置已保存');
  }));

  $('#portalZipInput').addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res = await api('/api/hotspot/portal/upload', { method: 'POST', body: fd });
      showToast(`已部署自定义认证页 (${res.files_count} 个文件)`);
      loadHotspot();
    } catch (err) {
      showToast(err.message);
    } finally {
      e.target.value = '';
    }
  });

  $('#btnResetPortal').addEventListener('click', async () => {
    await api('/api/hotspot/portal/reset', { method: 'POST' });
    showToast('已恢复默认认证页');
    loadHotspot();
  });

  // ---------- PRIVACY BLACKLIST MANAGER ----------
  async function loadBlacklist() {
    const data = await api('/api/privacy/blacklist');
    state.blacklist = data.blacklist || [];
    $('#badgePrivacy').textContent = state.blacklist.length ? `${state.blacklist.length} 条黑名单` : '';
    renderBlacklist();
  }

  function renderBlacklist() {
    const box = $('#blacklistContainer');
    if (!box) return;
    const inBatch = state.batch.scope === 'blacklist';
    if (!state.blacklist.length) {
      box.innerHTML = `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">黑名单为空</div>`;
      return;
    }
    box.innerHTML = state.blacklist
      .map((b) => {
        const sel = state.batch.selected.has(String(b.id));
        const scope = [b.block_calls ? '来电' : '', b.block_sms ? '短信' : ''].filter(Boolean).join(' + ');
        return `
          <div class="setting-row" data-bl-id="${b.id}">
            <div style="display:flex;align-items:center;gap:10px;">
              ${inBatch ? `<span class="batch-check ${sel ? 'selected' : ''}" aria-hidden="true"></span>` : ''}
              <div>
                <div class="setting-title sensitive-val">${escapeHtml(b.pattern)} <span class="dir-tag blocked">拦截 ${b.hit_count} 次</span></div>
                <div class="setting-desc">${escapeHtml(b.label || '黑名单')} · ${scope}</div>
              </div>
            </div>
            ${!inBatch ? `<button class="glass-pill-btn sm" data-bl-del="${b.id}">移除</button>` : ''}
          </div>`;
      })
      .join('');

    if (inBatch) {
      box.querySelectorAll('[data-bl-id]').forEach((row) => row.addEventListener('click', () => toggleBatchItem(row.dataset.blId)));
    } else {
      box.querySelectorAll('[data-bl-del]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          await api('/api/privacy/blacklist/batch-delete', { method: 'POST', body: JSON.stringify({ ids: [Number(btn.dataset.blDel)] }) });
          loadBlacklist();
        });
      });
    }
  }

  $('#btnBlBatchToggle').addEventListener('click', () => enterBatchMode('blacklist'));
  $('#btnAddBlacklist').addEventListener('click', () => {
    openModal(
      '添加隐私黑名单',
      `
      <input class="glass-input" id="blPat" placeholder="号码或前缀" />
      <input class="glass-input" id="blLbl" placeholder="备注（如 推销）" />
      <div class="setting-row" style="padding:4px 0;"><span>拦截来电</span><apple-switch size="sm" id="blCallSw" checked></apple-switch></div>
      <div class="setting-row" style="padding:4px 0;"><span>拦截短信</span><apple-switch size="sm" id="blSmsSw" checked></apple-switch></div>
      <button class="glass-pill-btn danger" id="confirmAddBl">加入黑名单</button>
    `
    );
    $('#confirmAddBl').addEventListener('click', async () => {
      const pattern = $('#blPat').value.trim();
      if (!pattern) return showToast('请输入号码或号段前缀');
      await api('/api/privacy/blacklist', {
        method: 'POST',
        body: JSON.stringify({
          pattern,
          label: $('#blLbl').value.trim(),
          block_calls: $('#blCallSw').checked,
          block_sms: $('#blSmsSw').checked,
        }),
      });
      $('#modalSheet').classList.remove('open');
      loadBlacklist();
    });
  });

  // ---------- ALL SETTINGS BINDINGS (Apple Switches, Selects, Sliders, Rules, Logs, AT, OTA) ----------
  $$('apple-switch[data-setting]').forEach((sw) => {
    sw.addEventListener('change', async (e) => {
      const key = sw.getAttribute('data-setting');
      const val = e.detail.checked;
      const controls = $$('apple-switch[data-setting]').filter(node => node.dataset.setting === key);
      controls.forEach(node => { node.loading = true; });
      try {
        const data = await api('/api/settings', { method: 'POST', body: JSON.stringify({ key, value: val }) });
        applySettings(data.settings);
        if (key === 'log_privacy_mask') loadLogs();
      } catch (err) {
        sw.checked = !val;
        showToast(err.message);
      } finally {
        controls.forEach(node => { node.loading = false; });
      }
    });
  });

  $$('select[data-select]').forEach((sel) => {
    sel.addEventListener('change', async () => {
      const key = sel.getAttribute('data-select');
      const val = sel.dataset.type === 'int' ? Number(sel.value) : sel.value;
      sel.disabled = true;
      try {
        const data = await api('/api/settings', { method: 'POST', body: JSON.stringify({ key, value: val }) });
        applySettings(data.settings);
      } catch (err) {
        sel.value = String(state.settings[key]);

        showToast(err.message);
      } finally { sel.disabled = false; }
    });
  });

  $$('input[data-range]').forEach((inp) => {
    const syncLiveLabel = () => {
      const key = inp.getAttribute('data-range');
      const v = inp.value;
      if (key === 'speaker_gain') $('#valSpeakerGain').textContent = `${v} / 5`;
      else if (key === 'mic_gain') $('#valMicGain').textContent = `${v} / 5`;
      else if (key === 'jitter_buffer_ms') $('#valJitter').textContent = `${v} ms`;
      else if (key === 'host_temp_warn_c' && $('#valHostTempWarn')) $('#valHostTempWarn').textContent = `${v} °C`;
      else if (key === 'hotspot_max_clients') $('#valMaxClients').textContent = `${v} 台`;
    };
    inp.addEventListener('input', syncLiveLabel);
    inp.addEventListener('change', async () => {
      syncLiveLabel();
      const key = inp.getAttribute('data-range');
      inp.disabled = true;
      try {
        const data = await api('/api/settings', { method: 'POST', body: JSON.stringify({ key, value: Number(inp.value) }) });
        applySettings(data.settings);
      } catch (err) {
        inp.value = String(state.settings[key]);
        syncLiveLabel();
        showToast(err.message);
      } finally { inp.disabled = false; }
    });
  });

  $('#btnSaveApn').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    const apn = $('#apnInput').value.trim();
    if (!/^[a-zA-Z0-9._-]+$/.test(apn)) return showToast('请填写有效的 APN');
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'apn', value: apn }) });
    showToast('已保存 APN');
  }));

  $('#btnSaveWebhook').addEventListener('click', async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'webhook_url', value: $('#webhookUrlInput').value.trim() }) });
    showToast('Webhook 已保存');
  });

  // SMS Rules
  async function loadRules() {
    const data = await api('/api/rules');
    state.rules = data.rules || [];
    const box = $('#smsRulesList');
    if (!state.rules.length) { box.innerHTML = emptyList('暂无短信规则'); return; }
    box.innerHTML = state.rules
      .map(
        (r) => `
        <div class="setting-row">
          <div class="setting-info">
            <div class="setting-title">${escapeHtml(r.name || r.filename)}</div>
            <div class="setting-desc"><code>${escapeHtml(r.keyword)}</code> · ${escapeHtml(r.action)}</div>
          </div>
          <div style="display:flex;align-items:center;gap:8px;">
            <apple-switch size="sm" data-rule-id="${r.id}" ${r.enabled ? 'checked' : ''}></apple-switch>
            <button class="icon-round-btn" style="width:28px;height:28px;font-size:13px;" data-rule-del="${r.id}" aria-label="移除"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
          </div>
        </div>`
      )
      .join('');
    box.querySelectorAll('[data-rule-id]').forEach((sw) => {
      sw.addEventListener('change', async (e) => {
        await api(`/api/rules/${sw.dataset.ruleId}/toggle`, { method: 'POST', body: JSON.stringify({ enabled: e.detail.checked }) });
      });
    });
    box.querySelectorAll('[data-rule-del]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        await api(`/api/rules/${btn.dataset.ruleDel}`, { method: 'DELETE' });
        loadRules();
      });
    });
  }

  $('#btnAddRule').addEventListener('click', () => {
    openModal(
      '新建短信规则',
      `
      <input class="glass-input" id="rName" placeholder="规则名称" />
      <input class="glass-input" id="rKey" placeholder="匹配关键词（支持正则 |）" />
      <select class="glass-input" id="rAction">
        <option value="webhook_high">高优 Webhook 推送</option>
        <option value="auto_reply">自动回复</option>
        <option value="silent_archive">静默归档</option>
      </select>
      <input class="glass-input" id="rReply" placeholder="自动回复文本（可选）" />
      <button class="glass-pill-btn primary" id="confirmAddRule">保存</button>
    `
    );
    $('#confirmAddRule').addEventListener('click', async () => {
      const name = $('#rName').value.trim();
      const keyword = $('#rKey').value.trim();
      if (!name || !keyword) return showToast('请填写完整');
      await api('/api/rules', { method: 'POST', body: JSON.stringify({ name, keyword, action: $('#rAction').value, reply_text: $('#rReply').value.trim() }) });
      $('#modalSheet').classList.remove('open');
      loadRules();
    });
  });

  // Logs & Web AT Terminal
  async function loadLogs() {
    const data = await api(`/api/logs?level=${encodeURIComponent(state.logFilter)}&limit=120`);
    state.logs = data.logs || [];
    renderLogs();
  }

  function renderLogs() {
    const box = $('#logConsole');
    if (!box) return;
    const filtered = state.logs.filter((l) => state.logFilter === 'ALL' || l.level === state.logFilter || l.category === state.logFilter);
    box.innerHTML = filtered
      .map((l) => `<div class="log-line"><span class="log-time">${fmtTime(l.created_at)}</span><span class="log-lvl ${escapeHtml(l.level)}">[${escapeHtml(l.level)}]</span><span>${escapeHtml(l.message)}</span></div>`)
      .join('');
    if (state.settings.log_auto_scroll !== false) box.scrollTop = box.scrollHeight;
  }

  $$('.log-filter').forEach((btn) => {
    btn.addEventListener('click', () => {
      $$('.log-filter').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.logFilter = btn.dataset.logFilter;
      loadLogs();
    });
  });

  $('#btnClearLogs').addEventListener('click', async () => {
    await api('/api/logs', { method: 'DELETE' });
    loadLogs();
  });

  $('#btnExportLogs').addEventListener('click', () => {
    window.open(`/api/logs/export?token=${encodeURIComponent(state.token)}`, '_blank');
  });

  async function sendAtCommand(cmdStr) {
    const cmd = (cmdStr || $('#atCmdInput').value).trim();
    if (!cmd) return;
    const modemId = ($('#atModemSelect') && !$('#atModemSelect').hidden && $('#atModemSelect').value) || null;
    try {
      const data = await api('/api/hardware/at', { method: 'POST', body: JSON.stringify({ command: cmd, modem_id: modemId }) });
      if (!cmdStr) $('#atCmdInput').value = '';
      showToast(`${cmd} → ${String(data.response || '').split('\n')[0]}`);
    } catch (err) {
      showToast(err.message);
    }
  }

  $('#btnSendAt').addEventListener('click', () => sendAtCommand());
  $('#atCmdInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') sendAtCommand(); });
  $$('[data-at]').forEach((chip) => chip.addEventListener('click', () => sendAtCommand(chip.dataset.at)));

  $$('[data-hw-action]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        const data = await api(`/api/hardware/action/${btn.dataset.hwAction}`, { method: 'POST' });
        if (btn.dataset.hwAction === 'scan_usb_modems') {
          if (Array.isArray(data.modems)) { state.modems = data.modems; renderModemControls(); }
          await loadStatus();
        }
        showToast(data.message);
      } catch (err) { showToast(err.message); }
      finally { btn.disabled = false; }
    });
  });

  $('#otaFileInput').addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const data = await api('/api/hardware/ota', { method: 'POST', body: fd });
      showToast(`升级包 ${data.filename} 已上传`);
    } catch (err) { showToast(err.message); } finally { e.target.value = ''; }
  });

  $('#btnExportSettings')?.addEventListener('click', () => {
    window.open(`/api/system/export/settings?token=${encodeURIComponent(state.token)}`, '_blank');
  });
  $('#btnExportData')?.addEventListener('click', () => {
    window.open(`/api/system/export/data?token=${encodeURIComponent(state.token)}`, '_blank');
  });
  $('#btnExportFullZip')?.addEventListener('click', () => {
    window.open(`/api/system/export/full-zip?token=${encodeURIComponent(state.token)}`, '_blank');
  });
  $('#importSettingsInput')?.addEventListener('change', async (e) => {
    const f = e.target.files && e.target.files[0];
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    try {
      const res = await api('/api/system/import', { method: 'POST', body: fd });
      applySettings(res.settings);
      showToast(`已导入恢复 ${res.imported_settings} 项设置`);
    } catch (err) { showToast(err.message); } finally { e.target.value = ''; }
  });

  $('#btnLogoutOthers').addEventListener('click', async () => {
    await api('/api/auth/logout-others', { method: 'POST' });
    showToast('已踢出其他登录设备');
  });

  // ---------- Soft Router & AdGuard Home Overview / CRUD / Diagnostics ----------
  async function loadSoftRouterOverview() {
    const data = await api('/api/softrouter/overview');
    state.agh = data.agh;
    state.dnsRewrites = data.dns_rewrites || [];
    state.portForwards = data.port_forwards || [];
    state.wolDevices = data.wol_devices || [];
    state.ethernetNics = data.ethernet_nics || [];
    renderSoftRouterUI();
  }

  function renderSoftRouterUI() {
    if (state.agh) {
      const a = state.agh;
      const nativeUrl = `${location.protocol === 'https:' ? 'http:' : location.protocol}//${location.hostname}:${a.web_port}/`;
      $$('a[href="/agh/"], a[data-agh-link]').forEach((link) => {
        link.href = nativeUrl;
        link.setAttribute('data-agh-link', '1');
      });
      const tag = $('#aghStatusTag');
      if (tag) {
        tag.textContent = a.native_alive ? `运行中 (${a.version})` : '未启动';
        tag.className = `dir-tag ${a.native_alive ? 'in' : 'missed'}`;
      }
      if ($('#aghStatsSummary')) {
        $('#aghStatsSummary').textContent = `本机 ${a.local_dns_target} · 查询 ${a.stats.total_queries} 次 · 拦截 ${a.stats.blocked_ads} 次`;
      }
      if ($('#aghPortsBox')) {
        $('#aghPortsBox').innerHTML = `
          <span class="at-chip">DNS :${a.dns_port} (UDP/TCP)</span>
          <span class="at-chip">管理页面 :${a.web_port}</span>
          <span class="at-chip">DoH :${a.doh_port}</span>
          <span class="at-chip">向导 :${a.setup_port}</span>
        `;
      }
    }

    // DNS Rewrites
    const rwBox = $('#dnsRewritesList');
    if (rwBox) {
      rwBox.innerHTML = state.dnsRewrites.length
        ? state.dnsRewrites
            .map(
              (r) => `
              <div class="setting-row">
                <div class="setting-info">
                  <div class="setting-title" style="font-family:monospace;">${escapeHtml(r.domain)}</div>
                  <div class="setting-desc" style="font-family:monospace;">→ ${escapeHtml(r.answer)}</div>
                </div>
                <div style="display:flex;align-items:center;gap:6px;">
                  <apple-switch size="sm" data-rw-toggle="${r.id}" ${r.enabled ? 'checked' : ''}></apple-switch>
                  <button class="icon-round-btn" style="width:28px;height:28px;font-size:13px;" data-rw-del="${r.id}" aria-label="移除"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
                </div>
              </div>`
            )
            .join('')
        : `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">暂无自定义 DNS 重写</div>`;
      rwBox.querySelectorAll('[data-rw-toggle]').forEach((sw) => {
        sw.addEventListener('change', async (e) => {
          await api(`/api/softrouter/dns-rewrites/${sw.dataset.rwToggle}/toggle`, { method: 'POST', body: JSON.stringify({ enabled: e.detail.checked }) });
        });
      });
      rwBox.querySelectorAll('[data-rw-del]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const res = await api(`/api/softrouter/dns-rewrites/${btn.dataset.rwDel}`, { method: 'DELETE' });
          state.dnsRewrites = res.dns_rewrites;
          renderSoftRouterUI();
        });
      });
    }

    // Port Forwards
    const pfBox = $('#portForwardsList');
    if (pfBox) {
      pfBox.innerHTML = state.portForwards.length
        ? state.portForwards
            .map(
              (p) => `
              <div class="setting-row">
                <div class="setting-info">
                  <div class="setting-title">${escapeHtml(p.name)} <span class="dir-tag out">${escapeHtml(p.proto.toUpperCase())}</span></div>
                  <div class="setting-desc" style="font-family:monospace;">:${p.ext_port} → ${escapeHtml(p.int_ip)}:${p.int_port}</div>
                </div>
                <div style="display:flex;align-items:center;gap:6px;">
                  <apple-switch size="sm" data-pf-toggle="${p.id}" ${p.enabled ? 'checked' : ''}></apple-switch>
                  <button class="icon-round-btn" style="width:28px;height:28px;font-size:13px;" data-pf-del="${p.id}" aria-label="移除"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
                </div>
              </div>`
            )
            .join('')
        : `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">暂无端口转发规则</div>`;
      pfBox.querySelectorAll('[data-pf-toggle]').forEach((sw) => {
        sw.addEventListener('change', async (e) => {
          await api(`/api/softrouter/port-forwards/${sw.dataset.pfToggle}/toggle`, { method: 'POST', body: JSON.stringify({ enabled: e.detail.checked }) });
        });
      });
      pfBox.querySelectorAll('[data-pf-del]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const res = await api(`/api/softrouter/port-forwards/${btn.dataset.pfDel}`, { method: 'DELETE' });
          state.portForwards = res.port_forwards;
          renderSoftRouterUI();
        });
      });
    }

    // Saved WOL Devices
    const wolBox = $('#wolDevicesList');
    if (wolBox) {
      wolBox.innerHTML = state.wolDevices.length
        ? state.wolDevices
            .map(
              (w) => `
              <div class="setting-row">
                <div class="setting-info">
                  <div class="setting-title">${escapeHtml(w.name)}</div>
                  <div class="setting-desc" style="font-family:monospace;">${escapeHtml(w.mac)}${w.ip ? ' · ' + escapeHtml(w.ip) : ''}</div>
                </div>
                <div style="display:flex;gap:6px;">
                  <button class="glass-pill-btn sm primary" data-wol-wake="${escapeHtml(w.mac)}" data-wol-name="${escapeHtml(w.name)}">唤醒</button>
                  <button class="icon-round-btn" style="width:28px;height:28px;font-size:13px;" data-wol-del="${w.id}" aria-label="移除"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
                </div>
              </div>`
            )
            .join('')
        : `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">暂无保存主机</div>`;
      wolBox.querySelectorAll('[data-wol-wake]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const res = await api('/api/softrouter/wol', { method: 'POST', body: JSON.stringify({ mac: btn.dataset.wolWake, device_name: btn.dataset.wolName }) });
          showToast(res.message);
        });
      });
      wolBox.querySelectorAll('[data-wol-del]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const res = await api(`/api/softrouter/wol-devices/${btn.dataset.wolDel}`, { method: 'DELETE' });
          state.wolDevices = res.wol_devices;
          renderSoftRouterUI();
        });
      });
    }

    // RJ45 Physical Ethernet NICs (Ubuntu / Debian)
    const nicBox = $('#ethernetNicsList');
    if (nicBox) {
      nicBox.innerHTML = state.ethernetNics.length
        ? state.ethernetNics
            .map(
              (n) => `
              <div class="setting-row" style="flex-direction:column;align-items:stretch;gap:8px;">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <div>
                    <div class="setting-title" style="font-family:monospace;">${escapeHtml(n.iface)} <span class="dir-tag ${n.link_up ? 'in' : 'missed'}">${n.link_up ? escapeHtml(n.speed_actual) : '未插线'}</span></div>
                    <div class="setting-desc">${escapeHtml(n.label)}${n.ip ? ' · ' + escapeHtml(n.ip) : ''} · ${escapeHtml(n.mac)}</div>
                  </div>
                </div>
                <div style="display:flex;gap:8px;">
                  <select class="glass-input" data-nic-role="${escapeHtml(n.iface)}" style="flex:1;padding:6px 8px;font-size:12.5px;">
                    <option value="wan" ${n.role === 'wan' ? 'selected' : ''}>WAN 上级宽带</option>
                    <option value="lan" ${n.role === 'lan' ? 'selected' : ''}>LAN 旁路由/内网</option>
                    <option value="br0" ${n.role === 'br0' ? 'selected' : ''}>桥接 br0</option>
                    <option value="disabled" ${n.role === 'disabled' ? 'selected' : ''}>停用</option>
                  </select>
                  <select class="glass-input" data-nic-spd="${escapeHtml(n.iface)}" style="flex:1;padding:6px 8px;font-size:12.5px;">
                    <option value="auto" ${n.speed_mode === 'auto' ? 'selected' : ''}>自动协商</option>
                    <option value="2500" ${n.speed_mode === '2500' ? 'selected' : ''}>2.5G 全双工</option>
                    <option value="1000" ${n.speed_mode === '1000' ? 'selected' : ''}>1G 千兆</option>
                    <option value="100" ${n.speed_mode === '100' ? 'selected' : ''}>100M</option>
                  </select>
                </div>
              </div>`
            )
            .join('')
        : `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">未检测到 RJ45 网卡</div>`;

      nicBox.querySelectorAll('[data-nic-role], [data-nic-spd]').forEach((sel) => {
        sel.addEventListener('change', async () => {
          const iface = sel.dataset.nicRole || sel.dataset.nicSpd;
          const role = nicBox.querySelector(`[data-nic-role="${iface}"]`).value;
          const speed_mode = nicBox.querySelector(`[data-nic-spd="${iface}"]`).value;
          const res = await api(`/api/hardware/nics/${encodeURIComponent(iface)}`, {
            method: 'POST',
            body: JSON.stringify({ role, speed_mode }),
          });
          state.ethernetNics = res.ethernet_nics;
          showToast(`RJ45 网口 ${iface} 已设为 ${role.toUpperCase()}`);
        });
      });
    }
  }

  $('#btnAghDeploy')?.addEventListener('click', async () => {
    showToast('正在安装 AdGuard Home…');
    const res = await api('/api/agh/deploy', { method: 'POST' });
    state.agh = res.agh;
    applySettings(res.settings);
    renderSoftRouterUI();
    showToast(res.message);
  });

  $('#btnAghRestart')?.addEventListener('click', async () => {
    const res = await api('/api/agh/restart', { method: 'POST' });
    showToast(res.message);
    loadSoftRouterOverview();
  });

  $('#btnAddDnsRewrite')?.addEventListener('click', () => {
    openModal(
      '添加 AGH DNS 重写',
      `
      <input class="glass-input" id="rwDom" placeholder="域名（如 plex.lan）" />
      <input class="glass-input" id="rwAns" placeholder="指向 IP（如 192.168.1.20）" />
      <button class="glass-pill-btn primary" id="confirmRw">保存并同步 AGH</button>
    `
    );
    $('#confirmRw').addEventListener('click', async () => {
      const res = await api('/api/softrouter/dns-rewrites', { method: 'POST', body: JSON.stringify({ domain: $('#rwDom').value, answer: $('#rwAns').value }) });
      $('#modalSheet').classList.remove('open');
      state.dnsRewrites = res.dns_rewrites;
      renderSoftRouterUI();
      showToast('已保存 DNS 配置');
    });
  });

  $('#btnAddPortFwd')?.addEventListener('click', () => {
    openModal(
      '添加端口转发',
      `
      <input class="glass-input" id="pfName" placeholder="名称（如 Web 服务）" />
      <select class="glass-input" id="pfProto"><option value="tcp">TCP</option><option value="udp">UDP</option><option value="tcp+udp">TCP+UDP</option></select>
      <input class="glass-input" id="pfExt" type="number" placeholder="外部端口（如 8443）" />
      <input class="glass-input" id="pfIp" placeholder="内网 IP（如 192.168.1.10）" />
      <input class="glass-input" id="pfInt" type="number" placeholder="内部端口（如 443）" />
      <button class="glass-pill-btn primary" id="confirmPf">保存规则</button>
    `
    );
    $('#confirmPf').addEventListener('click', async () => {
      const res = await api('/api/softrouter/port-forwards', {
        method: 'POST',
        body: JSON.stringify({
          name: $('#pfName').value.trim() || '端口转发',
          proto: $('#pfProto').value,
          ext_port: Number($('#pfExt').value),
          int_ip: $('#pfIp').value.trim(),
          int_port: Number($('#pfInt').value),
        }),
      });
      $('#modalSheet').classList.remove('open');
      state.portForwards = res.port_forwards;
      renderSoftRouterUI();
    });
  });

  $('#btnAddWol')?.addEventListener('click', () => {
    openModal(
      '添加远程唤醒主机',
      `
      <input class="glass-input" id="wolN" placeholder="主机名称（如 客厅电脑）" />
      <input class="glass-input" id="wolM" placeholder="MAC 地址（如 04:D9:F5:12:34:56）" style="font-family:monospace;" />
      <input class="glass-input" id="wolI" placeholder="内网 IP（可选）" />
      <button class="glass-pill-btn primary" id="confirmWolAdd">保存主机</button>
    `
    );
    $('#confirmWolAdd').addEventListener('click', async () => {
      const res = await api('/api/softrouter/wol-devices', {
        method: 'POST',
        body: JSON.stringify({ name: $('#wolN').value, mac: $('#wolM').value, ip: $('#wolI').value }),
      });
      $('#modalSheet').classList.remove('open');
      state.wolDevices = res.wol_devices;
      renderSoftRouterUI();
    });
  });

  $('#btnSaveZt')?.addEventListener('click', async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'sr_zerotier_netid', value: $('#srZeroTierId').value.trim() }) });
    showToast('ZeroTier Network ID 已保存');
  });

  $$('[data-diag]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const res = await api('/api/softrouter/diagnostics', {
        method: 'POST',
        body: JSON.stringify({ kind: btn.dataset.diag, target: $('#diagTargetInput').value.trim() }),
      });
      $('#diagOutputBox').hidden = false;
      $('#diagOutputBox').textContent = res.output;
    });
  });

  // Network / Signal / Ethernet Health Check (数据与通信连接 -> 网络、信号与以太网检测)
  async function runNetworkHealthCheck() {
    const btn = $('#btnRunHealthCheck');
    if (btn) btn.textContent = '检测中...';
    try {
      const { report } = await api('/api/network/health-check', { method: 'POST' });
      const inet = report.internet;
      const sig = report.signal;
      const measured = sig.source === 'device';
      const eths = report.ethernet || [];

      if ($('#badgeNetDiag')) $('#badgeNetDiag').textContent = `${inet.ok ? '网络通' : '离线'} · ${measured ? sig.grade : (sig.radio_enabled ? '信号未测量' : '射频已关闭')}`;

      $('#diagInternetCard').innerHTML = `
        <div class="setting-row"><span>公网连通性 (223.5.5.5)</span><span class="dir-tag ${inet.ok ? 'in' : 'missed'}">${inet.ok ? `正常 · ${inet.latency_ms}ms` : '不可达'}</span></div>
        <div class="setting-row"><span>AdGuard Home</span><span class="dir-tag ${inet.agh_alive ? 'in' : 'missed'}">${inet.agh_alive ? `在线 · ${inet.agh_dns}` : '未启动'}</span></div>
        <div class="setting-row"><span>AGH 管理页面 端口</span><strong style="font-family:monospace;">:${inet.agh_web_port}</strong></div>
      `;

      $('#diagSignalCard').innerHTML = `
        <div class="setting-row"><span>4G 信号质量</span><span class="dir-tag ${sig.radio_enabled ? 'in' : 'missed'}">${measured ? `${sig.grade} (${sig.rsrp} dBm)` : (sig.radio_enabled ? '未测量' : '射频已关闭')}</span></div>
        <div class="setting-row"><span>运营商 / 频段</span><strong>${measured ? `${escapeHtml(sig.carrier)} · ${escapeHtml(sig.band)}` : '—'}</strong></div>
        <div class="setting-row"><span>CSQ / SINR / VoLTE</span><strong style="font-family:monospace;">${measured ? `${sig.csq} · ${sig.sinr}dB · ${sig.volte ? 'VoLTE' : 'OFF'}` : '—'}</strong></div>
        <div class="setting-row"><span>APN 接入点</span><strong style="font-family:monospace;">${escapeHtml(sig.apn)} (${sig.apn_auto ? '自适应' : '手动'})</strong></div>
        <div class="setting-row"><span>在线 EC20 模组</span><strong>${sig.online_modems} 路并行</strong></div>
      `;

      $('#diagEthernetCard').innerHTML = eths.length
        ? eths
            .map(
              (e) => `
              <div class="setting-row">
                <div class="setting-info">
                  <div class="setting-title" style="font-family:monospace;">${escapeHtml(e.iface)} <span class="dir-tag ${e.link_up ? 'in' : 'missed'}">${e.link_up ? 'UP · ' + escapeHtml(e.speed) : 'DOWN'}</span></div>
                  <div class="setting-desc">${escapeHtml(e.label)} · ${escapeHtml(e.role.toUpperCase())}${e.ip ? ' · ' + escapeHtml(e.ip) : ''}</div>
                </div>
              </div>`
            )
            .join('')
        : `<div class="setting-row" style="color:var(--text-muted);font-size:13px;">未检测到 RJ45 网口</div>`;
    } finally {
      if (btn) btn.textContent = '开始检测';
    }
  }

  $('#btnRunHealthCheck')?.addEventListener('click', runNetworkHealthCheck);

  // Soft Router Actions & Inputs
  $('#btnSaveSrIp').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'sr_lan_ip', value: $('#srLanIp').value.trim() }) });
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'sr_gateway_ip', value: $('#srGwIp').value.trim() }) });
    showToast('已保存旁路由地址');
  }));

  $('#btnSaveDns').addEventListener('click', event => runOnce(event.currentTarget, async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'sr_dns_upstream', value: $('#srDnsUpstream').value.trim() }) });
    showToast('上游 DNS 已保存并同步至 AGH');
  }));

  $('#btnSaveSub').addEventListener('click', async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'sr_proxy_sub_url', value: $('#srProxySub').value.trim() }) });
    showToast('订阅链接已保存');
  });

  $('#btnSyncDdns').addEventListener('click', async () => {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ key: 'sr_ddns_domain', value: $('#srDdnsDomain').value.trim() }) });
    const res = await api('/api/softrouter/action/ddns_sync', { method: 'POST' });
    showToast(res.message);
  });

  $$('[data-sr-action]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const res = await api(`/api/softrouter/action/${btn.dataset.srAction}`, { method: 'POST' });
      showToast(res.message);
    });
  });

  // Hardware Auto-Detect, Re-Detect & Refresh Controls
  async function redetectHardware(profile = 'auto') {
    showToast('正在扫描硬件外设...');
    const res = await api('/api/hardware/detect', { method: 'POST', body: JSON.stringify({ profile }) });
    applySettings(res.settings);
    await loadStatus();
    const count = Object.entries(res.capabilities || {}).filter(([k, v]) => k !== 'last_checked_at' && v === true).length;
    const mList = res.modems || [];
    const ec20Cnt = mList.filter((m) => m.vendor_type === 'ec20').length;
    const djiCnt = mList.filter((m) => m.vendor_type === 'dji').length;
    showToast(mList.length ? `外设重检完成：EC20 ${ec20Cnt} · DJI 4G ${djiCnt}` : `硬件重检完成：已就绪 ${count} 项外设`);
  }

  async function refreshAllState() {
    await Promise.all([loadStatus(), loadSettings(), loadHotspot(), loadBlacklist(), loadLogs(), loadRules(), loadSoftRouterOverview(), loadSms(), loadContacts(), loadHistory()]);
    showToast('硬件与页面状态已刷新');
  }

  $('#btnSettingsRedetect')?.addEventListener('click', () => redetectHardware('auto'));
  $('#btnSettingsRefresh')?.addEventListener('click', refreshAllState);
  $('#btnIslandRefresh')?.addEventListener('click', () => {
    setExpanded(false);
    refreshAllState();
  });
  $$('[data-redetect-hw]').forEach((b) => b.addEventListener('click', () => redetectHardware('auto')));
  $$('[data-refresh-all]').forEach((b) => b.addEventListener('click', refreshAllState));

  window.addEventListener('unhandledrejection', e => {
    if (e.reason?.message === 'Unauthorized') { e.preventDefault(); return; }
    if (e.reason instanceof GatewayError) {
      e.preventDefault();
      showToast(e.reason.message);
    }
  });

  // Keep background pages out of the keyboard order while a sheet or call is open.
  // Use the visible setting title for screen readers, including dynamically rendered rows.
  function nameSwitches(root) {
    for (const sw of root.querySelectorAll('apple-switch:not([aria-label])')) {
      const row = sw.closest('.setting-row,.island-toggle-row,.slot-card');
      const title = row?.querySelector('.setting-title, .setting-info, span') || row?.firstElementChild;
      if (title?.textContent.trim()) sw.setAttribute('aria-label', title.textContent.trim());
    }
  }
  nameSwitches(document);
  const labelObserver = new MutationObserver(records => {
    for (const record of records) {
      if ([...record.addedNodes].some(n => n.nodeType === 1 && (n.matches('apple-switch') || n.querySelector('apple-switch')))) nameSwitches(record.target);
    }
  });
  labelObserver.observe($('.app-shell'), {childList: true, subtree: true});
  const overlays = ['loginOverlay', 'esimFallbackOverlay', 'callOverlay', 'modalSheet', 'chatSheet'].map(id => document.getElementById(id));
  const previousFocus = new WeakMap();
  let foreground;
  function syncOverlays() {
    const next = overlays.find(node => node.classList.contains('open'));
    if (next === foreground) return;
    if (foreground?.id === 'chatSheet') $('#toastIsland').classList.remove('show');
    const old = foreground;
    foreground = next;
    if (next && !previousFocus.has(next)) previousFocus.set(next, document.activeElement);
    for (const node of document.body.children) {
      if (node.matches('script, dialog, .toast-island')) continue;
      node.inert = !!next && next !== node;
    }
    if (next?.id === 'loginOverlay') {
      $('#loginPwdInput').value = '';
      $('#toastIsland').classList.remove('show');
      for (const button of $$('.reveal[aria-pressed="true"]')) button.click();
    }
    if (next?.id === 'loginOverlay' || next?.id === 'callOverlay') $('#confirmRemoval').close();
    const restore = old && previousFocus.get(old);
    if (old && !old.classList.contains('open')) previousFocus.delete(old);
    if (restore?.isConnected && restore !== document.body && (!next || next.contains(restore))) {
      restore.focus({ preventScroll: true });
    } else if (next) {
      next.tabIndex = -1;
      next.focus({ preventScroll: true });
    }
  }
  const overlayObserver = new MutationObserver(syncOverlays);
  for (const node of overlays) overlayObserver.observe(node, { attributes: true, attributeFilter: ['class'] });
  syncOverlays();
  document.addEventListener('keydown', e => {
    if (e.isComposing || $('#confirmRemoval').open) return;
    if (e.key === 'Escape' && foreground?.matches('.sheet-overlay')) closeSheet(foreground);
    else if (e.key === 'Escape' && !foreground && state.batch.scope) exitBatchMode();
    else if (e.key === 'Escape' && !foreground && state.activeTab === 'settings' && state.activeSettingsSub !== 'settings-root') popSettingsSubpage();
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.sms-row, #otpRadarToggle, label[tabindex]')) {
      e.preventDefault();
      e.target.click();
    }
  });
  checkAuthAndBoot();
})();
