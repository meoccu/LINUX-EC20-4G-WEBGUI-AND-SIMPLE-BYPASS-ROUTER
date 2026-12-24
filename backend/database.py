"""SQLite persistence layer for EC20 Liquid Glass Gateway (v2.6 — Multi-SIM & Dual-Mode eSIM)."""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from .pdu_utils import extract_otp, guess_location

DATA_DIR = Path(os.getenv("DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
DB_PATH = DATA_DIR / "db" / "gateway.db"
RECORDINGS_DIR = DATA_DIR / "recordings"
VOICEBOX_DIR = DATA_DIR / "voicebox"
OTA_DIR = DATA_DIR / "ota"
ATTACHMENTS_DIR = DATA_DIR / "attachments"
PORTAL_DIR = DATA_DIR / "portal"
AGH_DIR = DATA_DIR / "adguard"

DEFAULT_SETTINGS: Dict[str, Any] = {
    # 数据与通信连接 (Cellular / Data / Multi-SIM / eSIM)
    "radio_enabled": True,
    "volte_enabled": True,
    "lte_only": True,
    "data_enabled": True,
    "roaming_enabled": False,
    "apn_auto": True,
    "apn": "cmnet",
    "sim_auto_recover": True,
    # 多卡多待预留
    "multi_sim_enabled": True,
    "multi_sim_mode": "standby_failover",  # single | dual_standby | standby_failover
    "active_sim_slot": 1,                  # 1=SIM1, 2=SIM2(扩展), 3=eSIM
    "active_modem_id": "",                 # 当前主控模组 ID（EC20 / DJI 共存时区分）
    "default_voice_slot": 0,               # 0=未设默认(多卡自适应多键), 1/2/3=指定默认拨号卡
    "default_sms_slot": 1,
    "sim_failover_auto": True,
    # eSIM 双方案兼容设置
    "esim_enabled": True,
    "esim_strategy": "auto",               # auto | module_native | card_apdu
    "esim_resolved_mode": "auto",          # 当前生效方案: module_native | card_apdu | auto
    "esim_auto_fallback_prompt": True,
    # 硬件设置 (方案 3: Linux 软路由主机 + 多路 EC20 USB 模组阵列)
    "ec20_usb_driver": "qmi",              # ecm | qmi | mbim | rndis
    "ec20_audio_mode": "usb_uac",          # usb_uac | alsa_direct
    "ec20_sleep_mode": False,
    "hw_echo_cancel": True,
    "wideband_16k": True,
    "speaker_gain": 4,
    "mic_gain": 3,
    "jitter_buffer_ms": 60,
    "host_fan_mode": "balanced",           # silent | balanced | performance
    "host_cpu_governor": "ondemand",       # powersave | ondemand | performance
    "host_led_enabled": True,
    "host_usb_watchdog": True,             # uhubctl 自动断电复位掉线 USB 模组
    "host_nic_offload": True,              # 网卡多队列 RSS / GRO / TSO 硬件卸载
    "host_temp_warn_c": 70,
    "host_linux_distro": "ubuntu_debian",  # ubuntu_debian | openwrt | armbian
    "host_net_backend": "netplan",         # netplan | systemd_networkd | networkmanager | ifupdown
    "host_release_port53": True,           # 自动停用 systemd-resolved stub 释放 53 端口给 AGH
    "daily_soft_reboot": False,
    # 软件、通话与短信策略
    "web_noise_suppress": True,
    "auto_record_calls": True,
    "voicemail_enabled": False,
    "voicemail_delay_sec": 12,
    "auto_answer_enabled": False,
    "auto_answer_delay_sec": 3,
    "block_unknown_calls": False,
    "web_ringtone_enabled": True,
    "auto_clear_sim_sms": True,
    "otp_radar_enabled": True,
    "webhook_enabled": False,
    "webhook_channel": "bark",
    "webhook_url": "",
    "keepalive_enabled": True,
    "keepalive_target": "10086",
    "keepalive_content": "CXLL",
    "keepalive_day": 1,
    # 日志与调试
    "log_raw_at": True,
    "log_audio_telemetry": False,
    "log_auto_scroll": True,
    "log_privacy_mask": False,
    # 外观与隐私安全设置
    "dark_mode": False,
    "follow_system_theme": False,
    "ambient_motion": True,
    "switch_sound_enabled": True,
    "haptic_feedback": True,
    "privacy_global_mask": False,
    "clir_hide_caller_id": False,
    "block_overseas_calls": False,
    "auto_burn_otp": False,
    "auto_lock_enabled": False,
    "totp_enabled": False,
    "auto_prune_recordings": False,
    "prune_days": 30,
    # Wi-Fi 热点与 USB 共享网络 (宿主机板载 Wi-Fi + 独立 PCIe/M.2 Wi-Fi 7 扩展卡)
    "hotspot_engine": "external_wifi7",    # host_builtin | external_wifi7 | dual
    "host_ap_enabled": False,
    "host_ap_ssid": "EC20-Host-5G",
    "host_ap_password": secrets.token_urlsafe(14),
    "host_ap_channel": 36,
    "ext_wifi_enabled": True,
    "ext_wifi_ssid": "EC20-Liquid-WiFi7",
    "ext_wifi_password": secrets.token_urlsafe(14),
    "ext_wifi_standard": "wifi7",          # wifi7 | wifi6e | wifi6 | wifi5
    "ext_wifi_band": "tri_band",           # tri_band | dual_band | 5g | 6g
    "ext_wifi_bandwidth": "320MHz",        # 320MHz | 160MHz | 80MHz
    "ext_wifi_mlo": True,
    "usb_tether_enabled": True,
    "usb_tether_proto": "ecm",             # rndis | ecm | ncm
    "hotspot_max_clients": 32,
    "captive_portal_enabled": True,
    "captive_portal_title": "EC20 4G 专网认证",
    "captive_portal_passcode": secrets.token_hex(5),
    # 软路由 / 旁路由 / AdGuard Home / VPN / 防火墙与工具
    "sr_role": "side_router",              # main_router | side_router | ap_bridge
    "sr_lan_ip": "192.168.1.2",
    "sr_gateway_ip": "192.168.1.1",
    "sr_netmask": "255.255.255.0",
    "sr_dhcp_enabled": False,
    "sr_dhcp_force": False,
    "sr_snat_masquerade": True,            # 旁路由 SNAT 伪装，免主路由配静态路由
    "sr_wan_failover_4g": True,
    "sr_failover_ping_ip": "223.5.5.5",
    "sr_ipv6_enabled": True,
    "sr_ipv6_leak_guard": True,
    "sr_upnp_enabled": True,
    "sr_bbr_accel": True,
    "sr_flow_offload": True,
    "sr_mss_clamping": True,
    # AdGuard Home & 本机 DNS 整合
    "agh_deployed": False,
    "agh_running": False,
    "agh_dns_port": 53,
    "agh_web_port": 3080,
    "agh_setup_port": 3000,
    "agh_doh_port": 443,
    "agh_web_url": "/agh/",
    "agh_use_local_dns": True,             # 全网 DNS 走本机 AGH (127.0.0.1:53)
    "agh_hijack_53": True,                 # 劫持局域网 53 端口防绕过
    "agh_protection_enabled": True,
    "agh_safebrowsing": True,
    "agh_safesearch": False,
    "agh_edns_cs": True,
    "sr_dns_server_enabled": True,
    "sr_dns_doh_enabled": True,
    "sr_dns_upstream": "https://dns.alidns.com/dns-query",
    "sr_dns_split_cn": True,
    "sr_adblock_enabled": True,
    # 透明代理与异地 VPN
    "sr_proxy_enabled": False,
    "sr_proxy_core": "mihomo",             # mihomo | singbox | xray
    "sr_proxy_mode": "rule",               # rule | global | direct
    "sr_proxy_tun": True,
    "sr_proxy_fakeip": True,
    "sr_proxy_bypass_cn": True,
    "sr_proxy_lan_port": 7890,
    "sr_proxy_sub_url": "",
    "sr_wireguard_enabled": False,
    "sr_wireguard_port": 51820,
    "sr_tailscale_enabled": True,
    "sr_tailscale_exit_node": True,
    "sr_tailscale_subnet": True,
    "sr_zerotier_enabled": False,
    "sr_zerotier_netid": "",
    # 防火墙 / NAT1 / QoS / DDNS
    "sr_fullcone_nat": True,               # NAT1 游戏联机加速
    "sr_syn_flood_protect": True,
    "sr_drop_wan_ping": True,
    "sr_dmz_enabled": False,
    "sr_dmz_ip": "",
    "sr_qos_enabled": True,
    "sr_qos_up_mbps": 50,
    "sr_qos_down_mbps": 200,
    "sr_ddns_enabled": False,
    "sr_ddns_provider": "cloudflare",
    "sr_ddns_domain": "",
    "sr_ddns_ipv6": True,
    # 硬件自动检测与防漏检兜底 (方案 3: 多路 USB EC20 + PCIe Wi-Fi 7 + Linux 软路由)
    "hw_show_undetected": False,
    "hw_capabilities": {
        "usb_modems": False,
        "usb_audio_uac": False,
        "multi_sim_mux": False,
        "esim": False,
        "ext_wifi_module": False,
        "usb_tethering": False,
        "soft_router": True,
        "last_checked_at": 0,
    },
}


def ensure_dirs() -> None:
    for d in (DB_PATH.parent, RECORDINGS_DIR, VOICEBOX_DIR, OTA_DIR, ATTACHMENTS_DIR, PORTAL_DIR, AGH_DIR / "conf", AGH_DIR / "work"):
        d.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_conn():
    ensure_dirs()
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    ensure_dirs()
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sms_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL,
                direction TEXT NOT NULL CHECK(direction IN ('in', 'out')),
                content TEXT NOT NULL,
                otp_code TEXT,
                otp_source TEXT,
                status TEXT DEFAULT 'delivered',
                is_read INTEGER DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS call_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL,
                direction TEXT NOT NULL CHECK(direction IN ('in', 'out', 'missed', 'voicemail')),
                duration_sec INTEGER DEFAULT 0,
                recording_file TEXT,
                note TEXT DEFAULT '',
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL UNIQUE,
                tag TEXT DEFAULT 'normal' CHECK(tag IN ('normal', 'vip', 'blocked')),
                starred INTEGER DEFAULT 0,
                note TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS sms_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                keyword TEXT NOT NULL,
                action TEXT NOT NULL,
                reply_text TEXT DEFAULT '',
                enabled INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS hardware_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                level TEXT NOT NULL,
                category TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sim_slots (
                slot_id INTEGER PRIMARY KEY,
                label TEXT NOT NULL,
                slot_type TEXT NOT NULL,
                carrier TEXT DEFAULT '未插卡',
                phone_number TEXT DEFAULT '',
                iccid TEXT DEFAULT '',
                inserted INTEGER DEFAULT 0,
                enabled INTEGER DEFAULT 1,
                signal_bars INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS esim_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                iccid TEXT NOT NULL UNIQUE,
                nickname TEXT NOT NULL,
                carrier TEXT NOT NULL,
                smdp_address TEXT DEFAULT '',
                backend_mode TEXT DEFAULT 'card_apdu',
                active INTEGER DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS blacklist_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pattern TEXT NOT NULL UNIQUE,
                label TEXT DEFAULT '',
                block_calls INTEGER DEFAULT 1,
                block_sms INTEGER DEFAULT 1,
                hit_count INTEGER DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hotspot_blacklist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mac TEXT NOT NULL UNIQUE,
                device_name TEXT DEFAULT '',
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auth_sessions (
                token TEXT PRIMARY KEY,
                device_name TEXT DEFAULT '',
                created_at INTEGER NOT NULL,
                last_seen INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS dns_rewrites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                domain TEXT NOT NULL UNIQUE,
                answer TEXT NOT NULL,
                enabled INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS port_forwards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                proto TEXT DEFAULT 'tcp',
                ext_port INTEGER NOT NULL,
                int_ip TEXT NOT NULL,
                int_port INTEGER NOT NULL,
                enabled INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS wol_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                mac TEXT NOT NULL UNIQUE,
                ip TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS ethernet_nics (
                iface TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                role TEXT DEFAULT 'lan',
                speed_mode TEXT DEFAULT 'auto',
                speed_actual TEXT DEFAULT 'auto',
                link_up INTEGER DEFAULT 0,
                mac TEXT DEFAULT '',
                ip TEXT DEFAULT ''
            );
            """
        )

        # Ensure default settings
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, json.dumps(v, ensure_ascii=False)),
            )

        # Safe schema migrations for esim_profiles (customizable note, apn, color)
        esim_cols = {r["name"] for r in conn.execute("PRAGMA table_info(esim_profiles)").fetchall()}
        for col, ddl in [
            ("note", "TEXT DEFAULT ''"),
            ("apn", "TEXT DEFAULT ''"),
            ("color", "TEXT DEFAULT 'purple'"),
        ]:
            if col not in esim_cols:
                conn.execute(f"ALTER TABLE esim_profiles ADD COLUMN {col} {ddl}")

        # Safe schema migrations for sms_messages (MMS attachment, SIM slot & radar_dismissed)
        sms_cols = {r["name"] for r in conn.execute("PRAGMA table_info(sms_messages)").fetchall()}
        for col, ddl in [
            ("sim_slot", "INTEGER DEFAULT 1"),
            ("attachment_file", "TEXT"),
            ("attachment_name", "TEXT"),
            ("attachment_type", "TEXT"),
            ("radar_dismissed", "INTEGER DEFAULT 0"),
        ]:
            if col not in sms_cols:
                conn.execute(f"ALTER TABLE sms_messages ADD COLUMN {col} {ddl}")

        # Safe schema migrations for sim_slots (multi-vendor EC20 / DJI modem metadata)
        slot_cols = {r["name"] for r in conn.execute("PRAGMA table_info(sim_slots)").fetchall()}
        for col, ddl in [
            ("modem_id", "TEXT DEFAULT ''"),
            ("vendor_type", "TEXT DEFAULT 'ec20'"),
            ("vid_pid", "TEXT DEFAULT ''"),
            ("model", "TEXT DEFAULT ''"),
            ("firmware", "TEXT DEFAULT ''"),
            ("transport", "TEXT DEFAULT ''"),
            ("usbnet_mode", "INTEGER"),
            ("capabilities_json", "TEXT DEFAULT ''"),
        ]:
            if col not in slot_cols:
                conn.execute(f"ALTER TABLE sim_slots ADD COLUMN {col} {ddl}")

        # Initialize clean empty physical slot structure (populated automatically by hardware detection)
        if conn.execute("SELECT COUNT(*) FROM sim_slots").fetchone()[0] == 0:
            conn.executemany(
                """INSERT INTO sim_slots
                   (slot_id, label, slot_type, carrier, phone_number, iccid, inserted, enabled, signal_bars, vendor_type)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (1, "模组 #1", "usb_modem", "待检测", "", "", 0, 1, 0, "ec20"),
                    (2, "模组 #2", "usb_modem", "未接入", "", "", 0, 0, 0, "ec20"),
                    (3, "eSIM 卡槽", "esim", "未配置", "", "", 0, 0, 0, "ec20"),
                ],
            )


def get_all_settings() -> Dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        result = dict(DEFAULT_SETTINGS)
        for r in rows:
            try:
                result[r["key"]] = json.loads(r["value"])
            except Exception:
                result[r["key"]] = r["value"]
        return result


def set_setting(key: str, value: Any) -> Dict[str, Any]:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )
    return get_all_settings()


# ---------- Multi-SIM Slots ----------
def _hydrate_slot(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    raw_caps = d.pop("capabilities_json", "") or ""
    if raw_caps:
        try:
            d["capabilities"] = json.loads(raw_caps)
        except Exception:
            d["capabilities"] = None
    else:
        d["capabilities"] = None
    return d


def list_sim_slots() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM sim_slots ORDER BY slot_id ASC").fetchall()
        return [_hydrate_slot(r) for r in rows]


def update_sim_slot(slot_id: int, enabled: Optional[bool] = None, label: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if enabled is not None:
            conn.execute("UPDATE sim_slots SET enabled = ? WHERE slot_id = ?", (1 if enabled else 0, slot_id))
        if label is not None:
            conn.execute("UPDATE sim_slots SET label = ? WHERE slot_id = ?", (label, slot_id))
    return list_sim_slots()


def bind_modem_to_slot(
    slot_id: int,
    *,
    modem_id: str,
    vendor_type: str,
    label: Optional[str] = None,
    vid_pid: str = "",
    model: str = "",
    firmware: str = "",
    transport: str = "",
    usbnet_mode: Optional[int] = None,
    carrier: Optional[str] = None,
    iccid: Optional[str] = None,
    inserted: Optional[bool] = None,
    enabled: Optional[bool] = None,
    signal_bars: Optional[int] = None,
    capabilities: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Create or update a slot binding for a real EC20 or DJI modem."""
    caps_json = json.dumps(capabilities, ensure_ascii=False) if capabilities is not None else ""
    slot_label = label or (f"DJI 4G · #{slot_id}" if vendor_type == "dji" else f"EC20 · #{slot_id}")
    with get_conn() as conn:
        exists = conn.execute("SELECT slot_id, enabled, carrier, iccid, inserted, signal_bars FROM sim_slots WHERE slot_id = ?", (slot_id,)).fetchone()
        if exists:
            conn.execute(
                """UPDATE sim_slots
                   SET label=?, slot_type='usb_modem', modem_id=?, vendor_type=?, vid_pid=?, model=?, firmware=?,
                       transport=?, usbnet_mode=?, capabilities_json=?,
                       carrier=COALESCE(?, carrier), iccid=COALESCE(?, iccid),
                       inserted=COALESCE(?, inserted), enabled=COALESCE(?, enabled),
                       signal_bars=COALESCE(?, signal_bars)
                   WHERE slot_id=?""",
                (
                    slot_label,
                    modem_id,
                    vendor_type,
                    vid_pid,
                    model,
                    firmware,
                    transport,
                    usbnet_mode,
                    caps_json,
                    carrier,
                    iccid,
                    (1 if inserted else 0) if inserted is not None else None,
                    (1 if enabled else 0) if enabled is not None else None,
                    signal_bars,
                    slot_id,
                ),
            )
        else:
            conn.execute(
                """INSERT INTO sim_slots
                   (slot_id, label, slot_type, carrier, phone_number, iccid, inserted, enabled, signal_bars,
                    modem_id, vendor_type, vid_pid, model, firmware, transport, usbnet_mode, capabilities_json)
                   VALUES (?, ?, 'usb_modem', ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    slot_id,
                    slot_label,
                    carrier or "待检测",
                    iccid or "",
                    1 if inserted else 0,
                    1 if (enabled is None or enabled) else 0,
                    signal_bars or 0,
                    modem_id,
                    vendor_type,
                    vid_pid,
                    model,
                    firmware,
                    transport,
                    usbnet_mode,
                    caps_json,
                ),
            )
    return list_sim_slots()


# ---------- eSIM Profiles ----------
def list_esim_profiles() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM esim_profiles ORDER BY active DESC, id ASC").fetchall()
        return [dict(r) for r in rows]


def add_esim_profile(iccid: str, nickname: str, carrier: str, smdp_address: str, backend_mode: str) -> Dict[str, Any]:
    ts = int(time.time())
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO esim_profiles (iccid, nickname, carrier, smdp_address, backend_mode, active, created_at)
               VALUES (?, ?, ?, ?, ?, 0, ?)""",
            (iccid, nickname, carrier, smdp_address, backend_mode, ts),
        )
        return {
            "id": cur.lastrowid,
            "iccid": iccid,
            "nickname": nickname,
            "carrier": carrier,
            "smdp_address": smdp_address,
            "backend_mode": backend_mode,
            "active": 0,
            "created_at": ts,
        }


def set_esim_profile_active(profile_id: int, active: bool) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if active:
            conn.execute("UPDATE esim_profiles SET active = 0")
            conn.execute("UPDATE esim_profiles SET active = 1 WHERE id = ?", (profile_id,))
            row = conn.execute("SELECT * FROM esim_profiles WHERE id = ?", (profile_id,)).fetchone()
            if row:
                conn.execute(
                    "UPDATE sim_slots SET carrier = ?, iccid = ?, enabled = 1 WHERE slot_id = 3",
                    (row["carrier"], row["iccid"]),
                )
        else:
            conn.execute("UPDATE esim_profiles SET active = 0 WHERE id = ?", (profile_id,))
    return list_esim_profiles()


def delete_esim_profile(profile_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM esim_profiles WHERE id = ?", (profile_id,))


def update_esim_profile(
    profile_id: int,
    nickname: Optional[str] = None,
    carrier: Optional[str] = None,
    apn: Optional[str] = None,
    note: Optional[str] = None,
    color: Optional[str] = None,
    backend_mode: Optional[str] = None,
) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM esim_profiles WHERE id = ?", (profile_id,)).fetchone()
        if row:
            new_nick = nickname.strip() if nickname is not None and nickname.strip() else row["nickname"]
            new_carrier = carrier.strip() if carrier is not None and carrier.strip() else row["carrier"]
            new_apn = apn.strip() if apn is not None else (row["apn"] or "")
            new_note = note.strip() if note is not None else (row["note"] or "")
            new_color = color.strip() if color is not None and color.strip() else (row["color"] or "purple")
            new_mode = backend_mode.strip() if backend_mode is not None and backend_mode.strip() else row["backend_mode"]
            conn.execute(
                """UPDATE esim_profiles
                   SET nickname=?, carrier=?, apn=?, note=?, color=?, backend_mode=?
                   WHERE id=?""",
                (new_nick, new_carrier, new_apn, new_note, new_color, new_mode, profile_id),
            )
            if row["active"]:
                conn.execute(
                    "UPDATE sim_slots SET carrier = ?, label = ? WHERE slot_id = 3",
                    (new_carrier, f"eSIM · {new_nick}"),
                )
    return list_esim_profiles()


# ---------- Logs ----------
def add_log(level: str, category: str, message: str) -> Dict[str, Any]:
    ts = int(time.time())
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO hardware_logs (level, category, message, created_at) VALUES (?, ?, ?, ?)",
            (level, category, message, ts),
        )
        conn.execute(
            "DELETE FROM hardware_logs WHERE id NOT IN (SELECT id FROM hardware_logs ORDER BY id DESC LIMIT 1000)"
        )
        return {"id": cur.lastrowid, "level": level, "category": category, "message": message, "created_at": ts}


def get_logs(limit: int = 120, level: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if level and level != "ALL":
            rows = conn.execute(
                "SELECT * FROM hardware_logs WHERE level = ? OR category = ? ORDER BY id DESC LIMIT ?",
                (level, level, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM hardware_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]


def clear_logs() -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM hardware_logs")


# ---------- SMS ----------
def add_sms(
    phone: str,
    direction: str,
    content: str,
    is_read: int = 0,
    status: str = "delivered",
    sim_slot: int = 1,
    attachment_file: Optional[str] = None,
    attachment_name: Optional[str] = None,
    attachment_type: Optional[str] = None,
) -> Dict[str, Any]:
    ts = int(time.time())
    otp_code, otp_source = extract_otp(content) if direction == "in" else (None, None)
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO sms_messages
               (phone, direction, content, otp_code, otp_source, status, is_read, created_at,
                sim_slot, attachment_file, attachment_name, attachment_type)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                phone,
                direction,
                content,
                otp_code,
                otp_source,
                status,
                is_read,
                ts,
                sim_slot,
                attachment_file,
                attachment_name,
                attachment_type,
            ),
        )
        return {
            "id": cur.lastrowid,
            "phone": phone,
            "direction": direction,
            "content": content,
            "otp_code": otp_code,
            "otp_source": otp_source,
            "status": status,
            "is_read": is_read,
            "created_at": ts,
            "sim_slot": sim_slot,
            "attachment_file": attachment_file,
            "attachment_name": attachment_name,
            "attachment_type": attachment_type,
        }


def get_contact_map() -> Dict[str, Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM contacts").fetchall()
        return {r["phone"]: dict(r) for r in rows}


def get_sms_conversations(search: str = "") -> List[Dict[str, Any]]:
    cmap = get_contact_map()
    with get_conn() as conn:
        if search.strip():
            like = f"%{search.strip()}%"
            rows = conn.execute(
                "SELECT * FROM sms_messages WHERE phone LIKE ? OR content LIKE ? ORDER BY created_at DESC",
                (like, like),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM sms_messages ORDER BY created_at DESC").fetchall()

    threads: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        p = r["phone"]
        if p not in threads:
            contact = cmap.get(p)
            threads[p] = {
                "phone": p,
                "name": contact["name"] if contact else p,
                "location": guess_location(p),
                "last_content": r["content"],
                "last_time": r["created_at"],
                "unread": 0,
                "count": 0,
            }
        threads[p]["count"] += 1
        if r["direction"] == "in" and r["is_read"] == 0:
            threads[p]["unread"] += 1
    return list(threads.values())


def get_sms_thread(phone: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        conn.execute("UPDATE sms_messages SET is_read = 1 WHERE phone = ? AND direction = 'in'", (phone,))
        rows = conn.execute(
            "SELECT * FROM sms_messages WHERE phone = ? ORDER BY created_at ASC",
            (phone,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_recent_otps() -> List[Dict[str, Any]]:
    cutoff = int(time.time()) - 1800
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM sms_messages
               WHERE otp_code IS NOT NULL AND COALESCE(radar_dismissed, 0) = 0 AND created_at >= ?
               ORDER BY created_at DESC LIMIT 5""",
            (cutoff,),
        ).fetchall()
        return [dict(r) for r in rows]


def dismiss_otp_radar(sms_id: int) -> None:
    """Remove OTP from Radar display ONLY; never delete the underlying SMS message."""
    with get_conn() as conn:
        conn.execute("UPDATE sms_messages SET radar_dismissed = 1 WHERE id = ?", (sms_id,))


def mark_sms_read(sms_id: int) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE sms_messages SET is_read = 1 WHERE id = ?", (sms_id,))


def delete_sms_thread(phone: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM sms_messages WHERE phone = ?", (phone,))


def delete_sms_by_id(sms_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM sms_messages WHERE id = ?", (sms_id,))


def batch_delete_sms_threads(phones: List[str]) -> int:
    if not phones:
        return 0
    with get_conn() as conn:
        placeholders = ",".join("?" for _ in phones)
        cur = conn.execute(f"DELETE FROM sms_messages WHERE phone IN ({placeholders})", phones)
        return cur.rowcount


def batch_mark_sms_threads_read(phones: List[str]) -> int:
    if not phones:
        return 0
    with get_conn() as conn:
        placeholders = ",".join("?" for _ in phones)
        cur = conn.execute(f"UPDATE sms_messages SET is_read = 1 WHERE phone IN ({placeholders})", phones)
        return cur.rowcount


def batch_delete_calls(call_ids: List[int]) -> int:
    if not call_ids:
        return 0
    with get_conn() as conn:
        placeholders = ",".join("?" for _ in call_ids)
        cur = conn.execute(f"DELETE FROM call_records WHERE id IN ({placeholders})", call_ids)
        return cur.rowcount


def batch_delete_contacts(contact_ids: List[int]) -> int:
    if not contact_ids:
        return 0
    with get_conn() as conn:
        placeholders = ",".join("?" for _ in contact_ids)
        cur = conn.execute(f"DELETE FROM contacts WHERE id IN ({placeholders})", contact_ids)
        return cur.rowcount


# ---------- Dedicated Recordings Vault ----------
def list_recordings() -> List[Dict[str, Any]]:
    ensure_dirs()
    cmap = get_contact_map()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT recording_file, phone, direction, duration_sec, note, created_at FROM call_records WHERE recording_file IS NOT NULL"
        ).fetchall()
    meta_map = {r["recording_file"]: dict(r) for r in rows}

    items: List[Dict[str, Any]] = []
    for f in sorted(RECORDINGS_DIR.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True):
        st = f.stat()
        m = meta_map.get(f.name, {})
        phone = m.get("phone", "")
        contact = cmap.get(phone) if phone else None
        items.append(
            {
                "filename": f.name,
                "size_bytes": st.st_size,
                "created_at": int(m.get("created_at") or st.st_mtime),
                "phone": phone or "未知号码",
                "name": contact["name"] if contact else (phone or f.stem),
                "direction": m.get("direction", "in"),
                "duration_sec": int(m.get("duration_sec", 0)),
                "note": m.get("note", ""),
            }
        )
    return items


def batch_delete_recordings(filenames: List[str]) -> int:
    removed = 0
    safe_names = [Path(fn).name for fn in filenames if fn]
    for fn in safe_names:
        fp = RECORDINGS_DIR / fn
        if fp.exists():
            try:
                fp.unlink()
                removed += 1
            except Exception:
                pass
    if safe_names:
        with get_conn() as conn:
            placeholders = ",".join("?" for _ in safe_names)
            conn.execute(f"UPDATE call_records SET recording_file = NULL WHERE recording_file IN ({placeholders})", safe_names)
    return removed


# ---------- Privacy Blacklist ----------
def list_blacklist() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM blacklist_rules ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def add_blacklist_rule(pattern: str, label: str = "", block_calls: bool = True, block_sms: bool = True) -> Dict[str, Any]:
    pat = pattern.strip()
    ts = int(time.time())
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO blacklist_rules (pattern, label, block_calls, block_sms, created_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(pattern) DO UPDATE SET label=excluded.label, block_calls=excluded.block_calls, block_sms=excluded.block_sms""",
            (pat, label.strip(), 1 if block_calls else 0, 1 if block_sms else 0, ts),
        )
        row = conn.execute("SELECT * FROM blacklist_rules WHERE pattern = ?", (pat,)).fetchone()
        return dict(row)


def batch_delete_blacklist(ids: List[int]) -> int:
    if not ids:
        return 0
    with get_conn() as conn:
        placeholders = ",".join("?" for _ in ids)
        cur = conn.execute(f"DELETE FROM blacklist_rules WHERE id IN ({placeholders})", ids)
        return cur.rowcount


def match_blacklist(phone: str, kind: str = "call") -> Optional[Dict[str, Any]]:
    clean = phone.strip()
    rules = list_blacklist()
    for r in rules:
        if kind == "call" and not r["block_calls"]:
            continue
        if kind == "sms" and not r["block_sms"]:
            continue
        pat = r["pattern"].strip()
        matched = False
        if pat.endswith("*"):
            matched = clean.startswith(pat[:-1])
        else:
            matched = clean == pat
        if matched:
            with get_conn() as conn:
                conn.execute("UPDATE blacklist_rules SET hit_count = hit_count + 1 WHERE id = ?", (r["id"],))
            return r
    return None


# ---------- Hotspot MAC Blacklist ----------
def list_hotspot_blacklist() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM hotspot_blacklist ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def add_hotspot_blacklist(mac: str, device_name: str = "") -> Dict[str, Any]:
    norm = mac.strip().upper()
    ts = int(time.time())
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO hotspot_blacklist (mac, device_name, created_at) VALUES (?, ?, ?)
               ON CONFLICT(mac) DO UPDATE SET device_name=excluded.device_name""",
            (norm, device_name.strip() or "已拦截设备", ts),
        )
        row = conn.execute("SELECT * FROM hotspot_blacklist WHERE mac = ?", (norm,)).fetchone()
        return dict(row)


def batch_delete_hotspot_blacklist(ids: List[int]) -> int:
    if not ids:
        return 0
    with get_conn() as conn:
        placeholders = ",".join("?" for _ in ids)
        cur = conn.execute(f"DELETE FROM hotspot_blacklist WHERE id IN ({placeholders})", ids)
        return cur.rowcount


# ---------- Persistent Auth Sessions (survives Docker/server restarts!) ----------
def save_session(token: str, device_name: str) -> Dict[str, Any]:
    now = int(time.time())
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO auth_sessions (token, device_name, created_at, last_seen) VALUES (?, ?, ?, ?)",
            (token, device_name, now, now),
        )
    return {"token_preview": token[:8] + "...", "device_name": device_name, "created_at": now, "last_seen": now}


def verify_session_token(token: str) -> bool:
    if not token:
        return False
    with get_conn() as conn:
        row = conn.execute("SELECT token FROM auth_sessions WHERE token = ?", (token,)).fetchone()
        if not row:
            return False
        conn.execute("UPDATE auth_sessions SET last_seen = ? WHERE token = ?", (int(time.time()), token))
        return True


def revoke_other_sessions(current_token: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM auth_sessions WHERE token != ?", (current_token,))


# ---------- Soft Router: DNS Rewrites / Port Forwards / WOL Devices ----------
def list_dns_rewrites() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM dns_rewrites ORDER BY id ASC").fetchall()]


def add_dns_rewrite(domain: str, answer: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO dns_rewrites (domain, answer, enabled) VALUES (?, ?, 1) ON CONFLICT(domain) DO UPDATE SET answer=excluded.answer",
            (domain.strip(), answer.strip()),
        )
    return list_dns_rewrites()


def toggle_dns_rewrite(rid: int, enabled: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE dns_rewrites SET enabled = ? WHERE id = ?", (1 if enabled else 0, rid))


def delete_dns_rewrite(rid: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM dns_rewrites WHERE id = ?", (rid,))


def list_port_forwards() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM port_forwards ORDER BY id ASC").fetchall()]


def add_port_forward(name: str, proto: str, ext_port: int, int_ip: str, int_port: int) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO port_forwards (name, proto, ext_port, int_ip, int_port, enabled) VALUES (?, ?, ?, ?, ?, 1)",
            (name.strip(), proto.lower(), ext_port, int_ip.strip(), int_port),
        )
    return list_port_forwards()


def toggle_port_forward(pid: int, enabled: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE port_forwards SET enabled = ? WHERE id = ?", (1 if enabled else 0, pid))


def delete_port_forward(pid: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM port_forwards WHERE id = ?", (pid,))


def list_wol_devices() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM wol_devices ORDER BY id ASC").fetchall()]


def add_wol_device(name: str, mac: str, ip: str = "") -> List[Dict[str, Any]]:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO wol_devices (name, mac, ip) VALUES (?, ?, ?) ON CONFLICT(mac) DO UPDATE SET name=excluded.name, ip=excluded.ip",
            (name.strip(), mac.strip().upper(), ip.strip()),
        )
    return list_wol_devices()


def delete_wol_device(wid: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM wol_devices WHERE id = ?", (wid,))


def list_ethernet_nics() -> List[Dict[str, Any]]:
    # On real Linux hosts, also enrich from /sys/class/net/e* when available
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM ethernet_nics ORDER BY iface ASC").fetchall()]
    sys_net = Path("/sys/class/net")
    if sys_net.exists():
        known = {r["iface"] for r in rows}
        for p in sorted(sys_net.iterdir()):
            if p.name.startswith(("en", "eth")) and p.name not in known:
                try:
                    mac = (p / "address").read_text().strip().upper()
                    carrier = (p / "carrier").read_text().strip() == "1"
                    spd = (p / "speed").read_text().strip() + "Mb/s"
                except Exception:
                    mac, carrier, spd = "", False, "auto"
                rows.append({"iface": p.name, "label": f"Linux RJ45 ({p.name})", "role": "lan", "speed_mode": "auto", "speed_actual": spd, "link_up": 1 if carrier else 0, "mac": mac, "ip": ""})
    return rows


def update_ethernet_nic(iface: str, role: str, speed_mode: str = "auto") -> List[Dict[str, Any]]:
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO ethernet_nics (iface, label, role, speed_mode) VALUES (?, ?, ?, ?)
               ON CONFLICT(iface) DO UPDATE SET role=excluded.role, speed_mode=excluded.speed_mode""",
            (iface, f"RJ45 ({iface})", role, speed_mode),
        )
    return list_ethernet_nics()


# ---------- Call Records ----------
def add_call_record(
    phone: str, direction: str, duration_sec: int = 0, recording_file: Optional[str] = None, note: str = ""
) -> Dict[str, Any]:
    ts = int(time.time())
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO call_records (phone, direction, duration_sec, recording_file, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (phone, direction, duration_sec, recording_file, note, ts),
        )
        return {
            "id": cur.lastrowid,
            "phone": phone,
            "direction": direction,
            "duration_sec": duration_sec,
            "recording_file": recording_file,
            "note": note,
            "created_at": ts,
        }


def get_call_records(filter_type: str = "all") -> List[Dict[str, Any]]:
    cmap = get_contact_map()
    with get_conn() as conn:
        if filter_type == "recorded":
            rows = conn.execute(
                "SELECT * FROM call_records WHERE recording_file IS NOT NULL ORDER BY created_at DESC LIMIT 100"
            ).fetchall()
        elif filter_type in ("in", "out", "missed", "voicemail"):
            rows = conn.execute(
                "SELECT * FROM call_records WHERE direction = ? ORDER BY created_at DESC LIMIT 100",
                (filter_type,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM call_records ORDER BY created_at DESC LIMIT 100").fetchall()

    result = []
    for r in rows:
        item = dict(r)
        c = cmap.get(item["phone"])
        item["name"] = c["name"] if c else item["phone"]
        item["location"] = guess_location(item["phone"])
        result.append(item)
    return result


def update_call_note(call_id: int, note: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE call_records SET note = ? WHERE id = ?", (note, call_id))


def prune_old_recordings(days: int) -> int:
    cutoff = time.time() - max(1, days) * 86400
    removed = 0
    if RECORDINGS_DIR.exists():
        for f in RECORDINGS_DIR.glob("*.wav"):
            if f.stat().st_mtime < cutoff:
                try:
                    f.unlink()
                    removed += 1
                except Exception:
                    pass
    return removed


# ---------- Contacts & Rules ----------
def list_contacts() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM contacts ORDER BY starred DESC, id ASC").fetchall()
        return [dict(r) for r in rows]


def upsert_contact(name: str, phone: str, tag: str = "normal", starred: int = 0, note: str = "") -> Dict[str, Any]:
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO contacts (name, phone, tag, starred, note) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(phone) DO UPDATE SET name=excluded.name, tag=excluded.tag, starred=excluded.starred, note=excluded.note""",
            (name, phone, tag, starred, note),
        )
        row = conn.execute("SELECT * FROM contacts WHERE phone = ?", (phone,)).fetchone()
        return dict(row)


def delete_contact(contact_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))


def list_rules() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM sms_rules ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]


def toggle_rule(rule_id: int, enabled: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE sms_rules SET enabled = ? WHERE id = ?", (1 if enabled else 0, rule_id))


def add_rule(name: str, keyword: str, action: str, reply_text: str = "") -> Dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO sms_rules (name, keyword, action, reply_text, enabled) VALUES (?, ?, ?, ?, 1)",
            (name, keyword, action, reply_text),
        )
        return {"id": cur.lastrowid, "name": name, "keyword": keyword, "action": action, "reply_text": reply_text, "enabled": 1}


def delete_rule(rule_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM sms_rules WHERE id = ?", (rule_id,))


def get_storage_stats() -> Dict[str, Any]:
    db_size = DB_PATH.stat().st_size if DB_PATH.exists() else 0
    rec_files = list(RECORDINGS_DIR.glob("*.wav")) if RECORDINGS_DIR.exists() else []
    rec_size = sum(f.stat().st_size for f in rec_files)
    return {
        "db_bytes": db_size,
        "recordings_count": len(rec_files),
        "recordings_bytes": rec_size,
        "total_bytes": db_size + rec_size,
    }


def export_backup() -> Dict[str, Any]:
    with get_conn() as conn:
        return {
            "exported_at": int(time.time()),
            "settings": get_all_settings(),
            "sim_slots": list_sim_slots(),
            "esim_profiles": list_esim_profiles(),
            "contacts": [dict(r) for r in conn.execute("SELECT * FROM contacts").fetchall()],
            "sms_messages": [dict(r) for r in conn.execute("SELECT * FROM sms_messages").fetchall()],
            "call_records": [dict(r) for r in conn.execute("SELECT * FROM call_records").fetchall()],
            "sms_rules": [dict(r) for r in conn.execute("SELECT * FROM sms_rules").fetchall()],
        }
