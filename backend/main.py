"""FastAPI server for Scheme 3 Linux Host + Multi-EC20 4G Liquid Glass Web Gateway (v3.2.0)."""
from __future__ import annotations

import asyncio
from functools import wraps
import hashlib
import json
import os
import re
import secrets
import shutil
import time
import wave
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import httpx
from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agh_engine
from . import database as db
from . import modems as mm
from .pdu_utils import guess_location, mask_sensitive
from .telemetry import HostTelemetry

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "").strip()
if len(ADMIN_PASSWORD) < 16 or len(DEVICE_TOKEN) < 32 or DEVICE_TOKEN == ADMIN_PASSWORD:
    raise RuntimeError("Configure distinct ADMIN_PASSWORD (16+) and DEVICE_TOKEN (32+)")

# Runtime state
sessions: Dict[str, Dict[str, Any]] = {}
client_sockets: Set[WebSocket] = set()
device_socket: Optional[WebSocket] = None
host_hw = HostTelemetry()
auto_reply_cooldown: Dict[str, float] = {}
pending_at_futures: List[asyncio.Future] = []
pending_at_by_id: Dict[str, asyncio.Future] = {}
modem_registry: Dict[str, Dict[str, Any]] = {}  # modem_id -> enriched modem state reported by bridge/scan

active_call: Dict[str, Any] = {
    "state": "idle",  # idle | dialing | ringing | active
    "phone": "",
    "name": "",
    "location": "",
    "direction": "out",
    "started_at": 0,
    "answered_at": 0,
    "muted": False,
    "held": False,
    "recording": False,
    "pcm_chunks": bytearray(),
    "note": "",
    "is_voicemail": False,
    "modem_id": "",
    "sim_slot": 1,
}

VOICEBOX_PRESETS = [
    {"id": "delivery_door", "title": "快递放门口", "text": "您好，我现在不方便接听，快递请直接放在门口鞋柜上，辛苦了谢谢！"},
    {"id": "meeting_sms", "title": "开会请发短信", "text": "您好，我正在开会不方便说话，有急事请直接发短信，稍后回复您。"},
    {"id": "takeout_hang", "title": "外卖挂门把", "text": "您好，外卖请挂在门把手上即可，不用敲门，谢谢！"},
    {"id": "voicemail_greeting", "title": "无人值守留言提示", "text": "您好，机主暂时无法接听，请在滴声后留言，系统将自动转达。"},
]

ISDR_AID = "A0000005591010FFFFFFFF8900000100"


def _normalize_modem_entry(raw: Dict[str, Any], idx: int = 1) -> Dict[str, Any]:
    vid_pid = str(raw.get("vid_pid") or "").strip().lower()
    vid, pid = (vid_pid.split(":", 1) + [""])[:2] if ":" in vid_pid else ("", "")
    model = str(raw.get("model") or "")
    firmware = str(raw.get("firmware") or "")
    vtype = raw.get("vendor_type")
    if vtype not in ("ec20", "dji"):
        vtype = mm.classify_modem(
            vid=vid,
            pid=pid,
            product=str(raw.get("product") or ""),
            manufacturer=str(raw.get("manufacturer") or ""),
            model=model,
            firmware=firmware,
        )
    else:
        # Firmware marker still overrides if a switched DJI module reports QDC507/EG25-G under 2c7c:0125
        vtype = mm.classify_modem(vid=vid, pid=pid, model=model, firmware=firmware) if (model or firmware) else vtype
    caps = mm.build_capabilities(vtype, raw.get("capabilities") if isinstance(raw.get("capabilities"), dict) else None)
    modem_id = str(raw.get("modem_id") or raw.get("bus_path") or raw.get("port") or f"modem-{idx}")
    usbnet_mode = raw.get("usbnet_mode")
    if isinstance(usbnet_mode, str) and usbnet_mode.isdigit():
        usbnet_mode = int(usbnet_mode)
    elif not isinstance(usbnet_mode, int):
        usbnet_mode = None
    return {
        "id": int(raw.get("id") or idx),
        "modem_id": modem_id,
        "bus_path": str(raw.get("bus_path") or ""),
        "vendor_type": vtype,
        "vendor_name": mm.vendor_display_name(vtype),
        "vid_pid": vid_pid,
        "model": model or ("DJI Cellular" if vtype == "dji" else "Quectel EC20"),
        "firmware": firmware,
        "port": str(raw.get("port") or "—"),
        "net_iface": str(raw.get("net_iface") or "—"),
        "audio_dev": str(raw.get("audio_dev") or "—") if caps["audio_uac"] else "—",
        "transport": str(raw.get("transport") or ("bridge" if device_socket is not None else "tty")),
        "status": str(raw.get("status") or ("online" if device_socket is not None else "standby")),
        "usbnet_mode": usbnet_mode,
        "usbnet_label": mm.usbnet_label(vtype, usbnet_mode),
        "usbnet_modes": mm.usbnet_modes_for(vtype),
        "capabilities": caps,
        "slot_id": raw.get("slot_id"),
        "signal": raw.get("signal") if isinstance(raw.get("signal"), dict) else {},
        "is_real": bool(raw.get("is_real", True)),
        "updated_at": int(raw.get("updated_at") or time.time()),
    }


def list_all_modems() -> List[Dict[str, Any]]:
    """Merge host sysfs scan with live bridge-reported modem inventory."""
    merged: Dict[str, Dict[str, Any]] = {}
    for m in host_hw.scan_usb_modems():
        norm = _normalize_modem_entry(m, len(merged) + 1)
        merged[norm["modem_id"]] = norm
    for mid, m in modem_registry.items():
        if mid in merged:
            combined = {**merged[mid], **m}
            if m.get("net_iface") in (None, "", "—") and merged[mid].get("net_iface") not in (None, "", "—"):
                combined["net_iface"] = merged[mid]["net_iface"]
            if m.get("audio_dev") in (None, "", "—") and merged[mid].get("audio_dev") not in (None, "", "—"):
                combined["audio_dev"] = merged[mid]["audio_dev"]
            merged[mid] = _normalize_modem_entry(combined, len(merged) + 1)
        else:
            merged[mid] = _normalize_modem_entry(m, len(merged) + 1)
    # Attach slot bindings from DB
    slots = db.list_sim_slots()
    slot_by_modem = {s.get("modem_id"): s["slot_id"] for s in slots if s.get("modem_id")}
    items = list(merged.values())
    for idx, item in enumerate(items, start=1):
        item["id"] = idx
        if item["modem_id"] in slot_by_modem:
            item["slot_id"] = slot_by_modem[item["modem_id"]]
    return items


def resolve_slot_modem(slot_id: int) -> Optional[Dict[str, Any]]:
    """Find the modem object bound to a slot, or fallback if only a single modem is registered."""
    slots = db.list_sim_slots()
    slot = next((s for s in slots if s["slot_id"] == slot_id), None)
    all_modems = list_all_modems()
    if slot and slot.get("modem_id"):
        hit = next((m for m in all_modems if m["modem_id"] == slot["modem_id"]), None)
        if hit:
            return hit
        # Slot carries explicit vendor metadata even if modem temporarily disconnected
        vtype = slot.get("vendor_type") or "ec20"
        return _normalize_modem_entry(
            {
                "modem_id": slot["modem_id"],
                "vendor_type": vtype,
                "vid_pid": slot.get("vid_pid", ""),
                "model": slot.get("model", ""),
                "firmware": slot.get("firmware", ""),
                "capabilities": slot.get("capabilities"),
                "slot_id": slot_id,
                "usbnet_mode": slot.get("usbnet_mode"),
            },
            slot_id,
        )
    if slot and slot.get("vendor_type") == "dji":
        return _normalize_modem_entry({"modem_id": f"slot-{slot_id}", "vendor_type": "dji", "capabilities": slot.get("capabilities"), "slot_id": slot_id}, slot_id)
    if len(all_modems) == 1:
        return all_modems[0]
    active_mid = str(db.get_all_settings().get("active_modem_id") or "")
    if active_mid:
        hit = next((m for m in all_modems if m["modem_id"] == active_mid), None)
        if hit:
            return hit
    return None


def find_modem_by_id(modem_id: str) -> Optional[Dict[str, Any]]:
    return next((m for m in list_all_modems() if m["modem_id"] == modem_id), None)


def require_voice_capable(modem: Optional[Dict[str, Any]]) -> None:
    if modem and not modem.get("capabilities", {}).get("voice", True):
        name = modem.get("model") or modem.get("vendor_name") or "当前模组"
        raise HTTPException(409, f"{name} 为纯数据/短信模组，不支持语音通话与音频控制，请切换至 EC20 模组")


def _sync_inventory_to_slots(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Persist detected EC20/DJI modems into sim_slots without deleting existing eSIM slot 3 unless >2 physical modems."""
    existing = db.list_sim_slots()
    slot_by_modem = {s["modem_id"]: s["slot_id"] for s in existing if s.get("modem_id")}
    used_slots: Set[int] = set()
    for m in items:
        mid = m["modem_id"]
        if mid in slot_by_modem and slot_by_modem[mid] not in used_slots:
            sid = slot_by_modem[mid]
        else:
            # Prefer physical slot IDs 1, 2, then 4, 5... keeping slot 3 reserved for eSIM when possible
            candidates = [1, 2, 4, 5, 6, 7, 8, 3]
            sid = next((c for c in candidates if c not in used_slots), len(used_slots) + 1)
        used_slots.add(sid)
        m["slot_id"] = sid
        sig = m.get("signal") or {}
        label = f"{'DJI 4G' if m['vendor_type'] == 'dji' else 'EC20'} · #{sid}"
        db.bind_modem_to_slot(
            sid,
            modem_id=mid,
            vendor_type=m["vendor_type"],
            label=label,
            vid_pid=m.get("vid_pid", ""),
            model=m.get("model", ""),
            firmware=m.get("firmware", ""),
            transport=m.get("transport", ""),
            usbnet_mode=m.get("usbnet_mode"),
            carrier=sig.get("carrier") or None,
            iccid=sig.get("iccid") or None,
            inserted=sig.get("sim_inserted") if isinstance(sig.get("sim_inserted"), bool) else None,
            enabled=True,
            signal_bars=sig.get("bars") if isinstance(sig.get("bars"), int) else None,
            capabilities=m.get("capabilities"),
        )
    return db.list_sim_slots()


def _aggregate_hw_caps(items: List[Dict[str, Any]], *, has_ext_wifi: bool, now_ts: int) -> Dict[str, Any]:
    return {
        "usb_modems": len(items) >= 1 or device_socket is not None,
        "ec20_modems": any(m["vendor_type"] == "ec20" for m in items),
        "dji_modems": any(m["vendor_type"] == "dji" for m in items),
        "usb_audio_uac": any(m.get("capabilities", {}).get("audio_uac") for m in items),
        "multi_sim_mux": len(items) >= 2,
        "esim": any(m.get("capabilities", {}).get("esim_apdu") or m.get("capabilities", {}).get("esim_native") for m in items),
        "ext_wifi_module": has_ext_wifi,
        "usb_tethering": any(m.get("capabilities", {}).get("usbnet_switch") for m in items),
        "soft_router": bool(Path("/proc/sys/net/ipv4/ip_forward").exists()),
        "last_checked_at": now_ts,
    }


async def telemetry_loop() -> None:
    while True:
        try:
            settings = db.get_all_settings()
            slots = db.list_sim_slots()
            tele = host_hw.sample_telemetry(
                settings,
                hardware_connected=(device_socket is not None),
                slots=slots,
                modems_override=list_all_modems(),
            )
            await broadcast_clients("telemetry", tele)
        except Exception:
            pass
        await asyncio.sleep(3.0)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    # Auto-resume native AdGuard Home if already deployed previously
    s = db.get_all_settings()
    if s.get("agh_deployed", False) and agh_engine.ensure_native_agh_extracted():
        agh_engine.start_local_agh_if_available(s, db.list_dns_rewrites(), force_restart=False)
    task = asyncio.create_task(telemetry_loop())
    try:
        yield
    finally:
        task.cancel()
        agh_engine.stop_local_agh()


app = FastAPI(title="EC20 Liquid Glass 4G Gateway", version="3.2.0", openapi_url=None, lifespan=lifespan)


def _make_token() -> str:
    return secrets.token_urlsafe(24)


def verify_auth(authorization: Optional[str] = Header(default=None), token_q: Optional[str] = None) -> str:
    if not ADMIN_PASSWORD:
        return "open"
    tok = None
    if authorization and authorization.lower().startswith("bearer "):
        tok = authorization[7:].strip()
    elif token_q:
        tok = token_q
    if not tok or not db.verify_session_token(tok):
        raise HTTPException(status_code=401, detail="未登录或会话已过期")
    return tok


async def broadcast_clients(event: str, payload: Any) -> None:
    msg = json.dumps({"event": event, "data": payload, "ts": int(time.time())}, ensure_ascii=False)
    dead = []
    for ws in list(client_sockets):
        try:
            await ws.send_text(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        client_sockets.discard(ws)


async def emit_log(level: str, category: str, message: str) -> Dict[str, Any]:
    settings = db.get_all_settings()
    if level in ("AT_TX", "AT_RX") and not settings.get("log_raw_at", True):
        return {"level": level, "category": category, "message": message, "created_at": int(time.time())}
    entry = db.add_log(level, category, message)
    display_entry = dict(entry)
    if settings.get("log_privacy_mask", False):
        display_entry["message"] = mask_sensitive(display_entry["message"])
    await broadcast_clients("log", display_entry)
    return entry


# Slot changes and outgoing requests share a single hardware channel.
_modem_lock = asyncio.Lock()


def modem_operation(handler):
    @wraps(handler)
    async def guarded(*args, **kwargs):
        if _modem_lock.locked():
            verify_auth(kwargs.get("authorization", args[1] if len(args) > 1 else None))
            raise HTTPException(409, "设备正忙，请稍后重试")
        async with _modem_lock:
            return await handler(*args, **kwargs)
    return guarded


def require_slot(slot_id: int, *, enabled: bool = True) -> None:
    slot = next((s for s in db.list_sim_slots() if s["slot_id"] == slot_id), None)
    if not slot or (enabled and not slot["enabled"]):
        raise HTTPException(409, "所选卡槽不可用")
    if device_socket is None:
        raise HTTPException(503, "设备未连接")


def has_at_ok(reply: str) -> bool:
    return mm.has_at_ok(reply)


async def switch_modem(slot_id: int) -> None:
    if active_call["state"] != "idle":
        raise HTTPException(409, "通话期间无法切卡")
    device = device_socket
    target_modem = resolve_slot_modem(slot_id)
    payload: Dict[str, Any] = {"type": "sim_slot_switch", "slot": slot_id}
    if target_modem:
        payload["modem_id"] = target_modem["modem_id"]
        payload["vendor_type"] = target_modem["vendor_type"]
    if device is None or not await send_to_device(payload):
        raise HTTPException(503, "设备未连接")
    # Distinct physical modem (e.g. EC20 <-> DJI) routes directly by modem_id; only run AT+QDSIM on QDSIM-capable EC20
    if target_modem and target_modem.get("vendor_type") == "dji":
        ok, reply = await run_at_command("AT", modem_id=target_modem["modem_id"])
    elif target_modem and target_modem.get("capabilities", {}).get("qdsim") is False:
        ok, reply = await run_at_command("AT", modem_id=target_modem["modem_id"])
    elif slot_id in (1, 2) and target_modem and len(list_all_modems()) >= 2 and target_modem.get("slot_id") == slot_id:
        # Multi-modem USB array: confirm the selected physical modem responds directly
        ok, reply = await run_at_command("AT", modem_id=target_modem["modem_id"])
    else:
        ok, reply = await run_at_command(f"AT+QDSIM={slot_id - 1}", modem_id=(target_modem["modem_id"] if target_modem else None))
    if not ok or device_socket is not device or not has_at_ok(reply):
        raise HTTPException(503, "未能确认切卡结果")


async def send_to_device(payload: Dict[str, Any]) -> bool:
    global device_socket
    device = device_socket
    if device is not None:
        try:
            await device.send_text(json.dumps(payload, ensure_ascii=False))
            return True
        except Exception:
            if device_socket is device:
                device_socket = None
                if payload.get("type") != "call_dial":
                    await finish_call()
    return False


async def run_at_command(
    at_cmd: str, wait_ack_sec: float = 2.0, modem_id: Optional[str] = None
) -> tuple[bool, str]:
    """Execute AT command on real EC20 or DJI modem via /ws/device with request_id correlation."""
    await emit_log("AT_TX", "AT", f"请求执行指令{f' [{modem_id}]' if modem_id else ''}")
    if device_socket is not None:
        req_id = secrets.token_hex(8)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        pending_at_by_id[req_id] = fut
        pending_at_futures.append(fut)
        payload: Dict[str, Any] = {"type": "at", "cmd": at_cmd, "request_id": req_id}
        if modem_id:
            payload["modem_id"] = modem_id
        sent = await send_to_device(payload)
        if sent:
            try:
                resp = await asyncio.wait_for(fut, timeout=wait_ack_sec)
                ok = "ERROR" not in resp.upper()
                return ok, resp
            except asyncio.TimeoutError:
                await emit_log("WARN", "AT", "指令等待硬件回显超时")
                return False, "TIMEOUT"
            finally:
                pending_at_by_id.pop(req_id, None)
                if fut in pending_at_futures:
                    pending_at_futures.remove(fut)
        pending_at_by_id.pop(req_id, None)
        if fut in pending_at_futures:
            pending_at_futures.remove(fut)

    return False, "DEVICE_OFFLINE"


async def dispatch_webhook(title: str, body: str) -> bool:
    settings = db.get_all_settings()
    if not settings.get("webhook_enabled"):
        return False
    url = str(settings.get("webhook_url", "")).strip()
    if not url:
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(url, json={"title": title, "body": body, "source": "EC20-Liquid-Gateway"})
        await emit_log("INFO", "SYSTEM", f"Webhook 推送成功: {title}")
        return True
    except Exception as e:
        await emit_log("WARN", "SYSTEM", f"Webhook 推送失败: {e}")
        return False


async def evaluate_sms_rules(phone: str, content: str) -> bool:
    """Apply user-defined SMS keyword rules (auto-reply / webhook / silent archive). Returns True if silent."""
    rules = db.list_rules()
    silent = False
    for r in rules:
        if not r.get("enabled"):
            continue
        kw = str(r.get("keyword", "")).strip()
        if not kw:
            continue
        try:
            matched = bool(re.search(kw, content, re.IGNORECASE))
        except re.error:
            matched = kw.lower() in content.lower()
        if not matched:
            continue

        action = r.get("action")
        await emit_log("INFO", "SYSTEM", f"短信命中规则 [{r['name']}] -> {action}")
        if action == "silent_archive":
            silent = True
        elif action in ("webhook_high", "webhook_normal"):
            prefix = "[高优]" if action == "webhook_high" else "[短信]"
            asyncio.create_task(dispatch_webhook(f"{prefix} 命中规则: {r['name']}", f"{phone}: {content}"))
        elif action == "auto_reply" and r.get("reply_text"):
            now = time.time()
            # 60s anti-loop protection per contact
            if now - auto_reply_cooldown.get(phone, 0) > 60:
                auto_reply_cooldown[phone] = now
                reply_txt = r["reply_text"]
                if _modem_lock.locked() or not await send_to_device({"type": "sms_send", "phone": phone, "content": reply_txt}):
                    await emit_log("WARN", "SYSTEM", "自动回复未提交")
                    continue
                reply_msg = db.add_sms(phone, "out", reply_txt, is_read=1, status="submitted")
                await emit_log("AT_TX", "AT", "已提交规则自动回复")
                await broadcast_clients("sms_new", reply_msg)
    return silent


def _save_wav_recording(phone: str, pcm_bytes: bytes, sample_rate: int = 8000) -> Optional[str]:
    if len(pcm_bytes) < 320:
        return None
    db.ensure_dirs()
    fname = f"call_{time.strftime('%Y%m%d_%H%M%S')}_{phone[-4:] if len(phone) >= 4 else phone}.wav"
    fpath = db.RECORDINGS_DIR / fname
    with wave.open(str(fpath), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return fname


def _public_call_state() -> Dict[str, Any]:
    dur = 0
    if active_call["state"] == "active" and active_call["answered_at"]:
        dur = max(0, int(time.time()) - active_call["answered_at"])
    return {
        "state": active_call["state"],
        "phone": active_call["phone"],
        "name": active_call["name"],
        "location": active_call["location"],
        "direction": active_call["direction"],
        "duration_sec": dur,
        "muted": active_call["muted"],
        "held": active_call.get("held", False),
        "recording": active_call["recording"],
        "is_voicemail": active_call.get("is_voicemail", False),
    }


async def _incoming_call_automation(call_started_at: int, phone: str) -> None:
    """Handle auto-answer or unattended voicemail timers when a call is ringing."""
    settings = db.get_all_settings()
    if settings.get("auto_answer_enabled"):
        delay = max(1, int(settings.get("auto_answer_delay_sec", 3)))
        await asyncio.sleep(delay)
        if active_call["state"] == "ringing" and active_call["started_at"] == call_started_at:
            active_call["state"] = "active"
            active_call["answered_at"] = int(time.time())
            active_call["note"] = f"自动秒接 ({delay}s)"
            await run_at_command("ATA")
            await emit_log("INFO", "AUDIO", f"触发来电自动秒接: {phone}")
            await broadcast_clients("call_state", _public_call_state())
        return

    if settings.get("voicemail_enabled"):
        delay = max(3, int(settings.get("voicemail_delay_sec", 12)))
        await asyncio.sleep(delay)
        if active_call["state"] == "ringing" and active_call["started_at"] == call_started_at:
            active_call["state"] = "active"
            active_call["answered_at"] = int(time.time())
            active_call["recording"] = True
            active_call["is_voicemail"] = True
            active_call["note"] = "无人值守语音信箱留言"
            await run_at_command("ATA")
            await send_to_device({"type": "voicebox_play", "preset_id": "voicemail_greeting"})
            await emit_log("INFO", "AUDIO", f"响铃超 {delay}s 未接，已转入无人值守语音信箱录制留言: {phone}")
            await broadcast_clients("call_state", _public_call_state())


# ---------- Pydantic Models ----------
class LoginReq(BaseModel):
    password: str
    device_name: str = "Mobile Safari / PWA"





class SmsSendReq(BaseModel):
    phone: str
    content: str = ""
    sim_slot: Optional[int] = None
    attachment_file: Optional[str] = None
    attachment_name: Optional[str] = None
    attachment_type: Optional[str] = None


class CallDialReq(BaseModel):
    phone: str
    sim_slot: Optional[int] = None


class DtmfReq(BaseModel):
    digit: str


class VoiceboxReq(BaseModel):
    preset_id: str


class ContactReq(BaseModel):
    name: str
    phone: str
    tag: str = "normal"
    starred: int = 0
    note: str = ""


class RuleReq(BaseModel):
    name: str
    keyword: str
    action: str = "webhook_high"
    reply_text: str = ""


class ToggleReq(BaseModel):
    enabled: bool


class AtCmdReq(BaseModel):
    command: str
    modem_id: Optional[str] = None


class ModemUsbNetReq(BaseModel):
    mode: Any  # integer code or symbolic key ('qmi','ecm','mbim','rndis','dji','ncm')


class SettingReq(BaseModel):
    key: str
    value: Any
    modem_id: Optional[str] = None


class NoteReq(BaseModel):
    note: str


class EsimDetectReq(BaseModel):
    override_mode: Optional[str] = None  # module_native | card_apdu


class EsimDownloadReq(BaseModel):
    activation_code: str
    nickname: str = "新 eSIM 卡"
    override_mode: Optional[str] = None


class EsimProfileToggleReq(BaseModel):
    active: bool
    override_mode: Optional[str] = None


class EsimProfileUpdateReq(BaseModel):
    nickname: Optional[str] = None
    carrier: Optional[str] = None
    apn: Optional[str] = None
    note: Optional[str] = None
    color: Optional[str] = None
    backend_mode: Optional[str] = None


class BatchIdsReq(BaseModel):
    ids: List[int]


class BatchPhonesReq(BaseModel):
    phones: List[str]


class BatchFilesReq(BaseModel):
    filenames: List[str]


class BlacklistReq(BaseModel):
    pattern: str
    label: str = ""
    block_calls: bool = True
    block_sms: bool = True


class MacBlacklistReq(BaseModel):
    mac: str
    device_name: str = ""


class PortalAuthReq(BaseModel):
    passcode: str = ""
    client_mac: str = ""
    client_name: str = ""


class WolReq(BaseModel):
    mac: str
    device_name: str = "局域网主机"


class HwDetectReq(BaseModel):
    profile: str = "auto"


class DnsRewriteReq(BaseModel):
    domain: str
    answer: str


class PortForwardReq(BaseModel):
    name: str
    proto: str = "tcp"
    ext_port: int
    int_ip: str
    int_port: int


class WolDeviceReq(BaseModel):
    name: str
    mac: str
    ip: str = ""


class DiagReq(BaseModel):
    target: str = "223.5.5.5"
    kind: str = "ping"  # ping | dns | ip


class NicUpdateReq(BaseModel):
    role: str = "lan"         # wan | lan | br0 | disabled
    speed_mode: str = "auto"  # auto | 2500 | 1000 | 100


# ---------- Auth APIs ----------
@app.get("/api/auth/status")
async def auth_status(authorization: Optional[str] = Header(default=None)):
    authed = not ADMIN_PASSWORD
    if authorization and authorization.lower().startswith("bearer "):
        tok = authorization[7:].strip()
        if db.verify_session_token(tok):
            authed = True
    return {"authenticated": authed, "password_required": bool(ADMIN_PASSWORD)}


@app.post("/api/auth/login")
async def auth_login(req: LoginReq):
    if ADMIN_PASSWORD and req.password != ADMIN_PASSWORD:
        raise HTTPException(status_code=403, detail="访问密码错误")
    tok = _make_token()
    sess = db.save_session(tok, req.device_name)
    await emit_log("INFO", "SYSTEM", f"管理终端已登录: {req.device_name}")
    return {"token": tok, "session": sess}


@app.post("/api/auth/logout-others")
async def auth_logout_others(authorization: Optional[str] = Header(default=None)):
    cur = verify_auth(authorization)
    db.revoke_other_sessions(cur)
    await emit_log("INFO", "SYSTEM", "已踢出其他在线网页会话")
    return {"ok": True}


# ---------- Dashboard & Telemetry ----------
@app.get("/api/status")
async def get_status(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    settings = db.get_all_settings()
    slots = db.list_sim_slots()
    modems = list_all_modems()
    tele = host_hw.sample_telemetry(
        settings, hardware_connected=(device_socket is not None), slots=slots, modems_override=modems
    )
    return {
        "telemetry": tele,
        "call": _public_call_state(),
        "storage": db.get_storage_stats(),
        "voicebox": VOICEBOX_PRESETS,
        "sim_slots": slots,
        "modems": modems,
        "esim_profiles": db.list_esim_profiles(),
    }


# ---------- Multi-Vendor Modems (EC20 & DJI 4G Coexistence) ----------
@app.get("/api/modems")
async def api_list_modems(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"modems": list_all_modems(), "active_modem_id": db.get_all_settings().get("active_modem_id", "")}


@app.post("/api/modems/{modem_id}/usbnet")
@modem_operation
async def api_set_modem_usbnet(modem_id: str, req: ModemUsbNetReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    modem = find_modem_by_id(modem_id)
    if not modem:
        raise HTTPException(404, "未找到指定模组")
    vtype = modem["vendor_type"]
    code = mm.usbnet_code(vtype, req.mode)
    if code is None:
        valid = ", ".join(f"{m['code']}({m['key']})" for m in mm.usbnet_modes_for(vtype))
        raise HTTPException(422, f"{mm.vendor_display_name(vtype)} 仅支持 USB 模式: {valid}")
    if device_socket is None:
        raise HTTPException(503, "设备未连接")
    ok, resp = await run_at_command(f'AT+QCFG="usbnet",{code}', wait_ack_sec=3.0, modem_id=modem_id)
    if not ok or not has_at_ok(resp):
        raise HTTPException(502, f"模组未确认 USB 模式切换: {resp}")
    modem["usbnet_mode"] = code
    modem["usbnet_label"] = mm.usbnet_label(vtype, code)
    modem_registry[modem_id] = {**modem_registry.get(modem_id, {}), **modem}
    if modem.get("slot_id"):
        db.bind_modem_to_slot(
            int(modem["slot_id"]),
            modem_id=modem_id,
            vendor_type=vtype,
            vid_pid=modem.get("vid_pid", ""),
            model=modem.get("model", ""),
            firmware=modem.get("firmware", ""),
            transport=modem.get("transport", ""),
            usbnet_mode=code,
            capabilities=modem.get("capabilities"),
        )
    await emit_log("WARN", "SYSTEM", f"[{mm.vendor_display_name(vtype)}] {modem_id} USB 模式已切换为 {mm.usbnet_label(vtype, code)}（模组将重新枚举）")
    await broadcast_clients("modems_updated", {"modems": list_all_modems()})
    return {
        "ok": True,
        "modem_id": modem_id,
        "vendor_type": vtype,
        "usbnet_mode": code,
        "usbnet_label": mm.usbnet_label(vtype, code),
        "message": f"已写入模式 {mm.usbnet_label(vtype, code)}，模组将自动重启枚举",
    }


@app.post("/api/modems/{modem_id}/at")
@modem_operation
async def api_modem_send_at(modem_id: str, req: AtCmdReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    modem = find_modem_by_id(modem_id)
    if not modem:
        raise HTTPException(404, "未找到指定模组")
    cmd = req.command.strip()
    if not cmd:
        raise HTTPException(400, "AT 指令不能为空")
    if device_socket is None:
        raise HTTPException(503, "设备未连接")
    ok, resp = await run_at_command(cmd, modem_id=modem_id)
    return {"ok": ok, "modem_id": modem_id, "command": cmd, "response": resp}


@app.post("/api/modems/{modem_id}/reboot")
@modem_operation
async def api_modem_reboot(modem_id: str, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    modem = find_modem_by_id(modem_id)
    if not modem:
        raise HTTPException(404, "未找到指定模组")
    if device_socket is None:
        raise HTTPException(503, "设备未连接")
    ok, resp = await run_at_command("AT+CFUN=1,1", wait_ack_sec=3.0, modem_id=modem_id)
    if not ok or not has_at_ok(resp):
        raise HTTPException(503, "未收到模组重启确认")
    await emit_log("WARN", "SYSTEM", f"已下发软重启指令至 {modem['vendor_name']} ({modem_id})")
    return {"ok": True, "modem_id": modem_id, "message": f"{modem['vendor_name']} 模组已接受重启指令"}


# ---------- Settings (Full Real Hardware Control Binding) ----------
@app.get("/api/settings")
async def api_get_settings(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"settings": db.get_all_settings()}


def resolve_auto_apn(carrier: str = "", imsi: str = "") -> str:
    c = (carrier or "").lower()
    if "联通" in carrier or "unicom" in c or imsi.startswith(("46001", "46006", "46009")):
        return "3gnet"
    if "电信" in carrier or "telecom" in c or imsi.startswith(("46003", "46005", "46011")):
        return "ctnet"
    if "广电" in carrier or "cbn" in c or imsi.startswith("46015"):
        return "cbnet"
    if "cmlink" in c or "香港" in carrier:
        return "cmlink"
    if "airalo" in c or "global" in c:
        return "globaldata"
    return "cmnet"


@app.post("/api/settings")
async def api_update_setting(req: SettingReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    cur = db.get_all_settings()
    active_slot = int(cur.get("active_sim_slot", 1) or 1)
    target_modem = find_modem_by_id(req.modem_id) if req.modem_id else resolve_slot_modem(active_slot)
    if req.modem_id and target_modem is None:
        raise HTTPException(404, "未找到指定模组")
    target_vtype = target_modem["vendor_type"] if target_modem else "ec20"

    # For voice/UAC-only settings, reject when explicitly targeting DJI;
    # if active slot is DJI on a mixed EC20+DJI host, route to the EC20 modem if explicitly supported, else reject.
    if req.key in mm.VOICE_ONLY_SETTING_KEYS and target_modem and not target_modem.get("capabilities", {}).get("voice", True):
        if req.modem_id:
            raise HTTPException(409, f"{target_modem['model']} 不支持语音或音频硬件设置")
        ec20_alt = next((m for m in list_all_modems() if m.get("capabilities", {}).get("voice")), None)
        if not ec20_alt:
            raise HTTPException(409, f"当前模组（{target_modem['model']}）不支持语音或音频硬件设置")
        target_modem = ec20_alt
        target_vtype = "ec20"

    # 1. Vendor-aware AT-controlled hardware settings
    at_cmd = None
    auto_apn = None
    if req.key == "radio_enabled":
        at_cmd = "AT+CFUN=1" if req.value else "AT+CFUN=4"
    elif req.key == "volte_enabled":
        at_cmd = 'AT+QCFG="ims",1' if req.value else 'AT+QCFG="ims",0'
    elif req.key == "lte_only":
        at_cmd = 'AT+QCFG="nwscanmode",3,1' if req.value else 'AT+QCFG="nwscanmode",0,1'
    elif req.key == "data_enabled":
        at_cmd = "AT+CGATT=1" if req.value else "AT+CGATT=0"
    elif req.key == "roaming_enabled":
        at_cmd = 'AT+QCFG="roamservice",2,1' if req.value else 'AT+QCFG="roamservice",1,1'
    elif req.key == "apn_auto":
        if req.value:
            slots = db.list_sim_slots()
            cur_slot = next((s for s in slots if s["slot_id"] == active_slot), None)
            auto_apn = resolve_auto_apn(cur_slot["carrier"] if cur_slot else "", "")
            at_cmd = f'AT+CGDCONT=1,"IP","{auto_apn}"'
    elif req.key == "apn":
        safe_apn = str(req.value).strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]+", safe_apn):
            raise HTTPException(422, "APN 格式无效")
        req.value = safe_apn
        at_cmd = f'AT+CGDCONT=1,"IP","{safe_apn}"'
    elif req.key == "ec20_sleep_mode":
        at_cmd = "AT+QSCLK=1" if req.value else "AT+QSCLK=0"
    elif req.key == "ec20_usb_driver":
        code = mm.usbnet_code(target_vtype, req.value)
        if code is None:
            valid = ", ".join(m["key"] for m in mm.usbnet_modes_for(target_vtype))
            raise HTTPException(422, f"{mm.vendor_display_name(target_vtype)} 仅支持驱动模式: {valid}")
        at_cmd = f'AT+QCFG="usbnet",{code}'
    elif req.key == "ec20_audio_mode":
        at_cmd = "AT+QPCMV=1,2" if req.value == "usb_uac" else "AT+QPCMV=1,0"
    elif req.key == "hw_echo_cancel":
        at_cmd = "AT+QEEC=1" if req.value else "AT+QEEC=0"
    elif req.key == "wideband_16k":
        sr_flag = 1 if req.value else 0
        at_cmd = f"AT+QDAI=1,0,0,4,0,{sr_flag},1,1"
    elif req.key == "speaker_gain":
        at_cmd = f"AT+CLVL={int(req.value)}"
    elif req.key == "mic_gain":
        at_cmd = f"AT+QMIC={int(req.value)},{int(req.value)}"
    elif req.key == "clir_hide_caller_id":
        at_cmd = "AT+CLIR=1" if req.value else "AT+CLIR=0"
    elif req.key == "usb_tether_proto":
        code = mm.usbnet_code(target_vtype, req.value)
        if code is None:
            code = 1
        at_cmd = f'AT+QCFG="usbnet",{code}'
    elif req.key == "usb_tether_enabled":
        if target_vtype == "dji":
            code = mm.usbnet_code("dji", cur.get("usb_tether_proto", "rndis")) or 1
            at_cmd = f'AT+QCFG="usbnet",{code if req.value else 0}'
        else:
            at_cmd = "AT+QNETDEVCTL=1,1,1" if req.value else "AT+QNETDEVCTL=0,1,0"

    hw_ok = True
    hw_resp = "OK"
    if at_cmd:
        if _modem_lock.locked():
            raise HTTPException(409, "设备正忙，请稍后重试")
        if device_socket is None:
            raise HTTPException(503, "设备未连接")
        device = device_socket
        target_mid = target_modem["modem_id"] if target_modem else None
        async with _modem_lock:
            hw_ok, hw_resp = await run_at_command(at_cmd, modem_id=target_mid)
        if not hw_ok or device_socket is not device:
            raise HTTPException(503, "未能确认设备设置")
        if req.key == "ec20_usb_driver" and target_modem:
            new_code = mm.usbnet_code(target_vtype, req.value)
            if new_code is not None:
                target_modem["usbnet_mode"] = new_code
                target_modem["usbnet_label"] = mm.usbnet_label(target_vtype, new_code)
                modem_registry[target_modem["modem_id"]] = {**modem_registry.get(target_modem["modem_id"], {}), **target_modem}

    # 2. Scheme 3 Linux Host / Ubuntu-Debian / Hotspot Hardware Settings
    host_keys = {
        "host_linux_distro",
        "host_net_backend",
        "host_release_port53",
        "host_fan_mode",
        "host_cpu_governor",
        "host_led_enabled",
        "host_usb_watchdog",
        "host_nic_offload",
        "host_temp_warn_c",
        "jitter_buffer_ms",
        "ec20_usb_driver",
        "ec20_audio_mode",
        "wideband_16k",
        "sim_auto_recover",
        "hotspot_engine",
        "host_ap_enabled",
        "host_ap_ssid",
        "host_ap_password",
        "host_ap_channel",
        "ext_wifi_enabled",
        "ext_wifi_ssid",
        "ext_wifi_password",
        "ext_wifi_standard",
        "ext_wifi_band",
        "ext_wifi_bandwidth",
        "ext_wifi_mlo",
        "usb_tether_enabled",
        "usb_tether_proto",
        "hotspot_max_clients",
        "captive_portal_enabled",
        "captive_portal_title",
        "captive_portal_passcode",
    }
    if req.key in host_keys:
        await send_to_device({"type": "host_config", "key": req.key, "value": req.value})
        extra = " (systemd-resolved DNSStubListener=no)" if req.key == "host_release_port53" and req.value else ""
        await emit_log("INFO", "SYSTEM", f"[Host] 已保存硬件和网络配置: {req.key}{extra}")

    # 3. Soft-Router / VPN / Firewall / QoS / DDNS kernel & service sync
    if req.key.startswith("sr_") and not req.key.startswith("sr_dns_"):
        await send_to_device({"type": "softrouter_config", "key": req.key, "value": req.value})
        await emit_log("INFO", "SYSTEM", f"[SoftRouter] 已保存配置: {req.key}")

    # 4. Auto-prune recordings immediate check
    if req.key == "auto_prune_recordings" and req.value:
        pruned = db.prune_old_recordings(int(cur.get("prune_days", 30)))
        if pruned:
            await emit_log("INFO", "SYSTEM", f"已自动清理过期录音 {pruned} 条")

    if req.key == "apn_auto" and req.value and auto_apn:
        db.set_setting("apn", auto_apn)
    updated = db.set_setting(req.key, req.value)

    # 5. AdGuard Home & Local DNS immediate real API sync + YAML update
    if req.key.startswith("agh_") or req.key.startswith("sr_dns_") or req.key == "sr_adblock_enabled":
        web_port = int(updated.get("agh_web_port", 3080))
        synced_live = await agh_engine.sync_setting_to_native_agh(req.key, req.value, web_port=web_port)
        if not synced_live:
            agh_engine.write_agh_yaml(updated, db.list_dns_rewrites())
        extra = " (iptables REDIRECT :53 -> 127.0.0.1:53)" if req.key == "agh_hijack_53" and req.value else ""
        via = "原生 AGH API 实时生效" if synced_live else "已写入 YAML"
        await emit_log("INFO", "SYSTEM", f"[AdGuard Home] {via}: {req.key}{extra}")
        await broadcast_clients("agh_updated", await agh_engine.get_agh_overview(updated))

    # 6. Policy / Multi-SIM / eSIM / Privacy audit logging
    if req.key.startswith(("multi_sim_", "default_", "esim_", "block_", "auto_", "voicemail_", "webhook_", "keepalive_", "privacy_")):
        await emit_log("INFO", "SYSTEM", f"[Policy] 策略已更新: {req.key}")

    await broadcast_clients("settings", updated)

    if req.key in ("radio_enabled", "volte_enabled", "data_enabled", "active_sim_slot", "multi_sim_enabled"):
        tele = host_hw.sample_telemetry(updated, hardware_connected=(device_socket is not None), slots=db.list_sim_slots())
        await broadcast_clients("telemetry", tele)
    if req.key in ("ext_wifi_enabled", "host_ap_enabled", "usb_tether_enabled", "usb_tether_proto", "captive_portal_enabled", "hotspot_engine"):
        await broadcast_clients("hotspot_updated", {"clients": _sample_hotspot_clients(updated)})
    return {"settings": updated, "hw_ok": hw_ok, "hw_resp": hw_resp}


# ---------- Multi-SIM Management ----------
@app.get("/api/sim/slots")
async def api_list_sim_slots(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"slots": db.list_sim_slots(), "active_slot": db.get_all_settings().get("active_sim_slot", 1)}


@app.post("/api/sim/slot/{slot_id}/toggle")
@modem_operation
async def api_toggle_sim_slot(slot_id: int, req: ToggleReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    require_slot(slot_id, enabled=False)
    if active_call["state"] != "idle":
        raise HTTPException(409, "通话期间无法更改卡槽")
    if not await send_to_device({"type": "sim_slot_power", "slot": slot_id, "enabled": req.enabled}):
        raise HTTPException(503, "设备未连接")
    slots = db.update_sim_slot(slot_id, enabled=req.enabled)
    await emit_log("INFO", "SYSTEM", f"多卡管理：卡槽 {slot_id} 已{'启用' if req.enabled else '停用'}")
    await broadcast_clients("sim_slots", slots)
    return {"slots": slots}


@app.post("/api/sim/slot/{slot_id}/activate")
@modem_operation
async def api_activate_sim_slot(slot_id: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if slot_id < 1 or slot_id > 8:
        raise HTTPException(status_code=400, detail="卡槽编号无效")
    require_slot(slot_id, enabled=False)
    await switch_modem(slot_id)
    target_modem = resolve_slot_modem(slot_id)
    slots = db.update_sim_slot(slot_id, enabled=True)
    settings = db.set_setting("active_sim_slot", slot_id)
    if target_modem:
        settings = db.set_setting("active_modem_id", target_modem["modem_id"])
    if settings.get("apn_auto", True):
        matched = next((s for s in slots if s["slot_id"] == slot_id), None)
        auto_apn = resolve_auto_apn(matched["carrier"] if matched else "", "")
        settings = db.set_setting("apn", auto_apn)
        await run_at_command(f'AT+CGDCONT=1,"IP","{auto_apn}"', modem_id=(target_modem["modem_id"] if target_modem else None))
    tele = host_hw.sample_telemetry(
        settings, hardware_connected=(device_socket is not None), slots=slots, modems_override=list_all_modems()
    )
    await emit_log("INFO", "SYSTEM", f"已切换主通信卡槽至 Slot {slot_id} ({target_modem['vendor_name'] if target_modem else tele['carrier']})")
    await broadcast_clients("settings", settings)
    await broadcast_clients("telemetry", tele)
    return {"slots": slots, "settings": settings, "telemetry": tele}


# ---------- Dual-Mode eSIM Engine (Auto-Detect + Fallback Confirmation Modal) ----------
async def _probe_esim_scheme(mode: str) -> tuple[bool, List[str]]:
    """Run hardware probe for Scheme A (module_native) or Scheme B (card_apdu)."""
    logs: List[str] = []
    if mode == "module_native":
        cmd = 'AT+QESIM="list"'
        ok, resp = await run_at_command(cmd)
        logs.append(f"[方案A·独立eSIM模组] TX: {cmd} -> RX: {resp.replace(chr(10), ' ')}")
        return ok, logs
    else:
        cmd1 = f'AT+CCHO="{ISDR_AID}"'
        ok1, resp1 = await run_at_command(cmd1)
        logs.append(f"[方案B·实体可写卡APDU] TX: {cmd1} -> RX: {resp1.replace(chr(10), ' ')}")
        if not ok1:
            return False, logs
        cmd2 = 'AT+CGLA=1,12,"80E2910006BF3E035C015A"'
        ok2, resp2 = await run_at_command(cmd2)
        logs.append(f"[方案B·实体可写卡APDU] TX: {cmd2} -> RX: {resp2.replace(chr(10), ' ')}")
        await run_at_command("AT+CCHC=1")
        return ok2, logs


@app.get("/api/esim/status")
async def api_esim_status(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    s = db.get_all_settings()
    return {
        "enabled": s.get("esim_enabled", True),
        "strategy": s.get("esim_strategy", "auto"),
        "resolved_mode": s.get("esim_resolved_mode", "card_apdu"),
        "profiles": db.list_esim_profiles(),
    }


@app.post("/api/esim/detect")
async def api_esim_detect(req: EsimDetectReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    s = db.get_all_settings()
    strategy = req.override_mode or s.get("esim_strategy", "auto")
    all_logs: List[str] = []

    if strategy == "auto":
        # Auto detection: skip module_native QESIM on DJI modules that don't expose native eSIM
        active_m = resolve_slot_modem(int(s.get("active_sim_slot", 1) or 1))
        if not (active_m and active_m.get("vendor_type") == "dji"):
            ok_a, logs_a = await _probe_esim_scheme("module_native")
            all_logs.extend(logs_a)
            if ok_a:
                db.set_setting("esim_resolved_mode", "module_native")
                return {
                    "ok": True,
                    "resolved_mode": "module_native",
                    "mode_name": "方案 A · 独立 eSIM 模组直控 (AT+QESIM)",
                    "probe_logs": all_logs,
                }

        ok_b, logs_b = await _probe_esim_scheme("card_apdu")
        all_logs.extend(logs_b)
        if ok_b:
            db.set_setting("esim_resolved_mode", "card_apdu")
            return {
                "ok": True,
                "resolved_mode": "card_apdu",
                "mode_name": "方案 B · 实体可写 eSIM 卡 APDU 写入 (9eSIM/5ber/ESTK)",
                "probe_logs": all_logs,
            }

        return {
            "ok": False,
            "failed_mode": "card_apdu",
            "failed_mode_name": "双方案自动探测",
            "alternative_mode": "module_native",
            "alternative_mode_name": "方案 A · 独立 eSIM 模组直控",
            "error": "方案 A（独立模组）与方案 B（实体可写卡）均未检测到有效 eUICC，请检查卡槽接触或手动重试。",
            "probe_logs": all_logs,
            "suggest_fallback": True,
        }

    # Explicit / manual override mode
    alt = "card_apdu" if strategy == "module_native" else "module_native"
    ok, logs = await _probe_esim_scheme(strategy)
    all_logs.extend(logs)
    mode_names = {
        "module_native": "方案 A · 独立 eSIM 模组直控 (AT+QESIM)",
        "card_apdu": "方案 B · 实体可写 eSIM 卡 APDU 写入 (AT+CCHO/CGLA)",
    }
    if ok:
        db.set_setting("esim_resolved_mode", strategy)
        return {
            "ok": True,
            "resolved_mode": strategy,
            "mode_name": mode_names[strategy],
            "probe_logs": all_logs,
        }
    return {
        "ok": False,
        "failed_mode": strategy,
        "failed_mode_name": mode_names[strategy],
        "alternative_mode": alt,
        "alternative_mode_name": mode_names[alt],
        "error": f"{mode_names[strategy]} 探测失败，可重试当前方案或手动确认尝试【{mode_names[alt]}】。",
        "probe_logs": all_logs,
        "suggest_fallback": True,
    }


profile_requests = {}

async def request_profile(payload):
    key = secrets.token_hex(16)
    future = asyncio.get_running_loop().create_future()
    profile_requests[key] = future
    try:
        if not await send_to_device(dict(payload, request_id=key)):
            raise HTTPException(503, "设备未连接")
        result = await asyncio.wait_for(future, timeout=90)
        if result.get("ok") is not True:
            raise HTTPException(502, "设备未确认操作成功")
        return result
    except asyncio.TimeoutError:
        raise HTTPException(504, "设备未确认，请核对卡片后再操作")
    finally:
        profile_requests.pop(key, None)


@app.post("/api/esim/download")
async def api_esim_download(req: EsimDownloadReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    code = req.activation_code.strip()
    if not code.upper().startswith("LPA:1$"):
        raise HTTPException(status_code=400, detail="激活码格式应为 LPA:1$SM-DP+地址$匹配码")

    parts = code.split("$")
    if len(parts) < 3 or not parts[1].strip() or not parts[2].strip():
        raise HTTPException(400, "请填写完整的激活码")
    if device_socket is None:
        raise HTTPException(503, "设备未连接")
    s = db.get_all_settings()
    mode = req.override_mode or s.get("esim_resolved_mode", "card_apdu")
    alt = "card_apdu" if mode == "module_native" else "module_native"
    mode_names = {
        "module_native": "方案 A · 独立 eSIM 模组直控",
        "card_apdu": "方案 B · 实体可写 eSIM 卡 APDU 写入",
    }

    # Probe target backend first
    ok, logs = await _probe_esim_scheme(mode)
    if not ok:
        return {
            "ok": False,
            "failed_mode": mode,
            "failed_mode_name": mode_names[mode],
            "alternative_mode": alt,
            "alternative_mode_name": mode_names[alt],
            "error": f"使用【{mode_names[mode]}】写入 Profile 失败，建议重试或手动切换至【{mode_names[alt]}】继续写入。",
            "probe_logs": logs,
            "suggest_fallback": True,
        }

    result = await request_profile({"type":"esim_lpa_download", "mode":mode, "lpa":code})
    iccid = str(result.get("iccid", ""))
    if not re.fullmatch(r"[0-9]{18,22}", iccid):
        raise HTTPException(502, "设备未返回有效 ICCID，请核对设备")
    profile = db.add_esim_profile(iccid, req.nickname.strip() or "新 eSIM", str(result.get("carrier", "")), parts[1], mode)
    db.set_setting("esim_resolved_mode", mode)
    return {"ok": True, "profile": profile, "resolved_mode": mode, "profiles": db.list_esim_profiles()}


@app.post("/api/esim/profiles/{profile_id}/toggle")
async def api_esim_toggle_profile(
    profile_id: int, req: EsimProfileToggleReq, authorization: Optional[str] = Header(default=None)
):
    verify_auth(authorization)
    s = db.get_all_settings()
    mode = req.override_mode or s.get("esim_resolved_mode", "card_apdu")
    alt = "card_apdu" if mode == "module_native" else "module_native"
    mode_names = {
        "module_native": "方案 A · 独立 eSIM 模组直控",
        "card_apdu": "方案 B · 实体可写 eSIM 卡 APDU 写入",
    }
    ok, logs = await _probe_esim_scheme(mode)
    if not ok:
        return {
            "ok": False,
            "failed_mode": mode,
            "failed_mode_name": mode_names[mode],
            "alternative_mode": alt,
            "alternative_mode_name": mode_names[alt],
            "error": f"使用【{mode_names[mode]}】切换 eSIM Profile 失败，可重试或手动确认改用【{mode_names[alt]}】。",
            "probe_logs": logs,
            "suggest_fallback": True,
        }

    await request_profile({"type":"esim_profile_toggle", "mode":mode, "profile_id":profile_id, "active":req.active})
    profiles = db.set_esim_profile_active(profile_id, req.active)
    await emit_log("INFO", "SYSTEM", f"eSIM Profile #{profile_id} 已{'启用' if req.active else '停用'} ({mode_names[mode]})")
    return {"ok": True, "profiles": profiles, "slots": db.list_sim_slots()}


@app.patch("/api/esim/profiles/{profile_id}")
async def api_esim_update_profile(
    profile_id: int, req: EsimProfileUpdateReq, authorization: Optional[str] = Header(default=None)
):
    verify_auth(authorization)
    profiles = db.update_esim_profile(
        profile_id,
        nickname=req.nickname,
        carrier=req.carrier,
        apn=req.apn,
        note=req.note,
        color=req.color,
        backend_mode=req.backend_mode,
    )
    if req.apn:
        safe_apn = req.apn.strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]+", safe_apn):
            raise HTTPException(422, "APN 格式无效")
        if device_socket is not None:
            ok, _ = await run_at_command(f'AT+CGDCONT=1,"IP","{safe_apn}"')
            if not ok:
                raise HTTPException(502, "APN 备注已保存，但设备未确认下发")
    await emit_log("INFO", "SYSTEM", f"已更新 eSIM 卡 #{profile_id} 自定义配置 ({req.nickname or ''})")
    return {"ok": True, "profiles": profiles, "slots": db.list_sim_slots()}


@app.delete("/api/esim/profiles/{profile_id}")
async def api_esim_delete_profile(profile_id: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.delete_esim_profile(profile_id)
    await emit_log("WARN", "SYSTEM", f"已删除 eSIM Profile #{profile_id}")
    return {"ok": True, "profiles": db.list_esim_profiles()}


# ---------- Voice Call Control ----------
@app.post("/api/call/dial")
@modem_operation
async def call_dial(req: CallDialReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    phone = req.phone.strip()
    if not phone:
        raise HTTPException(status_code=400, detail="请输入电话号码")
    settings = db.get_all_settings()
    if not settings.get("radio_enabled", True):
        raise HTTPException(status_code=409, detail="当前处于飞行模式，请先开启 4G 射频总开关")

    chosen_slot = req.sim_slot if req.sim_slot is not None else int(settings.get("default_voice_slot") or settings.get("active_sim_slot") or 1)
    require_slot(chosen_slot)
    target_modem = resolve_slot_modem(chosen_slot)
    require_voice_capable(target_modem)
    if active_call["state"] != "idle":
        raise HTTPException(409, "已有通话")
    if chosen_slot != int(settings.get("active_sim_slot", 1)):
        await switch_modem(chosen_slot)
        settings = db.set_setting("active_sim_slot", chosen_slot)
        if target_modem:
            settings = db.set_setting("active_modem_id", target_modem["modem_id"])
        await broadcast_clients("settings", settings)
    if active_call["state"] != "idle":
        raise HTTPException(409, "已有通话")
    cmap = db.get_contact_map()
    contact = cmap.get(phone)
    target_mid = target_modem["modem_id"] if target_modem else ""
    active_call.update(
        {
            "state": "dialing",
            "phone": phone,
            "name": contact["name"] if contact else phone,
            "location": guess_location(phone),
            "direction": "out",
            "started_at": int(time.time()),
            "answered_at": 0,
            "muted": False,
            "held": False,
            "recording": bool(settings.get("auto_record_calls", True)),
            "pcm_chunks": bytearray(),
            "note": f"SIM {chosen_slot} 拨出",
            "is_voicemail": False,
            "modem_id": target_mid,
            "sim_slot": chosen_slot,
        }
    )
    dial_payload: Dict[str, Any] = {"type": "call_dial", "phone": phone, "sim_slot": chosen_slot}
    if target_mid:
        dial_payload["modem_id"] = target_mid
        dial_payload["vendor_type"] = target_modem["vendor_type"]
    if not await send_to_device(dial_payload):
        if active_call["state"] == "dialing":
            active_call.update(state="idle", phone="", name="", modem_id="")
        raise HTTPException(503, "设备未连接")
    await emit_log("AT_TX", "AT", f"已提交拨号指令，卡槽 {chosen_slot}")
    await broadcast_clients("call_state", _public_call_state())
    return {"call": _public_call_state()}


@app.post("/api/call/answer")
async def call_answer(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if active_call["state"] != "ringing":
        raise HTTPException(status_code=400, detail="当前无来电")
    if device_socket is None:
        raise HTTPException(503, "设备未连接")
    target_mid = active_call.get("modem_id") or None
    target_modem = find_modem_by_id(target_mid) if target_mid else resolve_slot_modem(int(active_call.get("sim_slot") or 1))
    require_voice_capable(target_modem)
    ok, resp = await run_at_command("ATA", modem_id=target_mid)
    if not ok or not has_at_ok(resp) or active_call["state"] != "ringing":
        raise HTTPException(503, "未能确认接听指令")
    settings = db.get_all_settings()
    active_call["state"] = "active"
    active_call["answered_at"] = int(time.time())
    active_call["recording"] = bool(settings.get("auto_record_calls", True))
    ans_payload: Dict[str, Any] = {"type": "call_answer"}
    if target_mid:
        ans_payload["modem_id"] = target_mid
    await send_to_device(ans_payload)
    await broadcast_clients("call_state", _public_call_state())
    return {"call": _public_call_state()}


@app.post("/api/call/hangup")
async def call_hangup(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if active_call["state"] == "idle":
        return {"call": _public_call_state()}

    target_mid = active_call.get("modem_id") or None
    await run_at_command("ATH", modem_id=target_mid)
    payload: Dict[str, Any] = {"type": "call_hangup"}
    if target_mid:
        payload["modem_id"] = target_mid
    await send_to_device(payload)
    return await finish_call()


async def finish_call() -> Dict[str, Any]:
    if active_call["state"] == "idle":
        return {"call": _public_call_state()}
    was_state = active_call["state"]
    phone = active_call["phone"]
    direction = active_call["direction"]
    is_vm = active_call.get("is_voicemail", False)
    dur = max(0, int(time.time()) - active_call["answered_at"]) if active_call["answered_at"] else 0
    rec_file = None
    if was_state == "active" and active_call["recording"] and active_call["pcm_chunks"]:
        sr = 16000 if db.get_all_settings().get("wideband_16k", True) else 8000
        rec_file = _save_wav_recording(phone, bytes(active_call["pcm_chunks"]), sample_rate=sr)

    rec_dir = "voicemail" if is_vm else (direction if was_state == "active" else ("missed" if direction == "in" else "out"))
    db.add_call_record(phone, rec_dir, dur, rec_file, active_call.get("note", ""))

    active_call.update(
        {"state": "idle", "phone": "", "name": "", "answered_at": 0, "pcm_chunks": bytearray(), "note": "", "is_voicemail": False, "modem_id": ""}
    )
    await broadcast_clients("call_state", _public_call_state())
    await broadcast_clients("calls_updated", {})
    return {"call": _public_call_state()}


@app.post("/api/call/mute")
async def call_mute(req: ToggleReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if active_call["state"] != "active" or device_socket is None:
        raise HTTPException(409, "当前没有接通的电话")
    ok, _ = await run_at_command(f"AT+CMUT={1 if req.enabled else 0}", modem_id=(active_call.get("modem_id") or None))
    if not ok or active_call["state"] != "active":
        raise HTTPException(503, "未能确认设备设置")
    active_call["muted"] = req.enabled
    await broadcast_clients("call_state", _public_call_state())
    return {"call": _public_call_state()}


@app.post("/api/call/hold")
async def call_hold(req: ToggleReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if active_call["state"] != "active" or device_socket is None:
        raise HTTPException(409, "当前没有接通的电话")
    if bool(active_call.get("held")) == req.enabled:
        return {"call": _public_call_state()}
    ok, _ = await run_at_command("AT+CHLD=2", modem_id=(active_call.get("modem_id") or None))
    if not ok or active_call["state"] != "active":
        raise HTTPException(503, "未能确认设备设置")
    active_call["held"] = req.enabled
    await emit_log("INFO", "AUDIO", f"通话已{'暂停保持' if req.enabled else '恢复通话'}")
    await broadcast_clients("call_state", _public_call_state())
    return {"call": _public_call_state()}


@app.post("/api/call/record-toggle")
async def call_record_toggle(req: ToggleReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if active_call["state"] != "active":
        raise HTTPException(409, "当前没有接通的电话")
    active_call["recording"] = req.enabled
    await emit_log("INFO", "AUDIO", f"本通通话录音已{'开启' if req.enabled else '暂停'}")
    await broadcast_clients("call_state", _public_call_state())
    return {"call": _public_call_state()}


@app.post("/api/call/dtmf")
async def call_dtmf(req: DtmfReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if active_call["state"] != "active" or device_socket is None:
        raise HTTPException(409, "当前没有接通的电话")
    target_mid = active_call.get("modem_id") or None
    target_modem = find_modem_by_id(target_mid) if target_mid else resolve_slot_modem(int(active_call.get("sim_slot") or 1))
    require_voice_capable(target_modem)
    sent_any = False
    for ch in req.digit:
        if ch in "0123456789*#":
            ok, resp = await run_at_command(f'AT+VTS="{ch}"', modem_id=target_mid)
            if not ok or not has_at_ok(resp):
                raise HTTPException(503, "未能确认 DTMF 按键")
            sent_any = True
    if not sent_any:
        raise HTTPException(400, "无效的 DTMF 按键")
    return {"ok": True}


@app.post("/api/call/voicebox")
async def call_voicebox(req: VoiceboxReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if active_call["state"] != "active" or device_socket is None:
        raise HTTPException(409, "当前没有接通的电话")
    target_mid = active_call.get("modem_id") or None
    target_modem = find_modem_by_id(target_mid) if target_mid else resolve_slot_modem(int(active_call.get("sim_slot") or 1))
    require_voice_capable(target_modem)
    preset = next((p for p in VOICEBOX_PRESETS if p["id"] == req.preset_id), None)
    if not preset:
        raise HTTPException(status_code=404, detail="未找到语音包")
    payload: Dict[str, Any] = {"type": "voicebox_play", "preset_id": preset["id"]}
    if target_mid:
        payload["modem_id"] = target_mid
    if not await send_to_device(payload):
        raise HTTPException(503, "设备未连接")
    active_call["note"] = f"使用快捷语音盒：{preset['title']}"
    await emit_log("INFO", "AUDIO", f"注入上行 PCM 快捷语音盒: [{preset['title']}]")
    return {"ok": True, "preset": preset}


# ---------- SMS APIs ----------
@app.get("/api/sms/conversations")
async def sms_conversations(search: str = "", authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"conversations": db.get_sms_conversations(search), "otps": db.get_recent_otps()}


@app.get("/api/sms/thread/{phone}")
async def sms_thread(phone: str, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"messages": db.get_sms_thread(phone)}


@app.post("/api/sms/attachments")
async def sms_upload_attachment(file: UploadFile = File(...), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.ensure_dirs()
    orig_name = Path(file.filename or "attachment.bin").name
    ext = Path(orig_name).suffix[:12]
    stored_name = f"mms_{int(time.time())}_{secrets.token_hex(4)}{ext}"
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="单个附件最大支持 10MB")
    (db.ATTACHMENTS_DIR / stored_name).write_bytes(data)
    return {
        "attachment_file": stored_name,
        "attachment_name": orig_name,
        "attachment_type": file.content_type or "application/octet-stream",
        "size": len(data),
    }


@app.get("/api/sms/attachments/{filename}")
async def sms_get_attachment(filename: str, token: Optional[str] = Query(default=None), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization, token_q=token)
    safe = Path(filename).name
    fp = db.ATTACHMENTS_DIR / safe
    if not fp.exists():
        raise HTTPException(status_code=404, detail="附件不存在")
    return FileResponse(fp, filename=safe)


@app.post("/api/sms/send")
@modem_operation
async def sms_send(req: SmsSendReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    phone = req.phone.strip()
    content = req.content.strip()
    if not phone or (not content and not req.attachment_file):
        raise HTTPException(status_code=400, detail="号码与内容/附件不能同时为空")
    settings = db.get_all_settings()
    if not settings.get("radio_enabled", True):
        raise HTTPException(status_code=409, detail="飞行模式下无法发送短信")

    chosen_slot = req.sim_slot if req.sim_slot is not None else int(settings.get("default_sms_slot") or settings.get("active_sim_slot") or 1)
    require_slot(chosen_slot)
    target_modem = resolve_slot_modem(chosen_slot)
    if chosen_slot != int(settings.get("active_sim_slot", 1)):
        await switch_modem(chosen_slot)
        settings = db.set_setting("active_sim_slot", chosen_slot)
        if target_modem:
            settings = db.set_setting("active_modem_id", target_modem["modem_id"])
        await broadcast_clients("settings", settings)
    sms_payload: Dict[str, Any] = {
        "type": "sms_send",
        "phone": phone,
        "content": content,
        "sim_slot": chosen_slot,
        "attachment_file": req.attachment_file,
    }
    if target_modem:
        sms_payload["modem_id"] = target_modem["modem_id"]
        sms_payload["vendor_type"] = target_modem["vendor_type"]
    sent = await send_to_device(sms_payload)
    if not sent:
        raise HTTPException(503, "设备未连接")

    msg = db.add_sms(
        phone,
        "out",
        content or f"[彩信附件] {req.attachment_name or req.attachment_file}",
        is_read=1,
        status="submitted",
        sim_slot=chosen_slot,
        attachment_file=req.attachment_file,
        attachment_name=req.attachment_name,
        attachment_type=req.attachment_type,
    )
    await emit_log("AT_TX", "AT", f"已提交短信指令，卡槽 {chosen_slot}")
    await broadcast_clients("sms_new", msg)
    return {"message": msg}


@app.post("/api/sms/{sms_id}/dismiss-radar")
async def sms_dismiss_radar(sms_id: int, authorization: Optional[str] = Header(default=None)):
    """Remove an OTP from the OTP Radar ONLY, preserving the SMS message intact."""
    verify_auth(authorization)
    db.dismiss_otp_radar(sms_id)
    return {"ok": True}


@app.delete("/api/sms/message/{sms_id}")
async def sms_delete_single(sms_id: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.delete_sms_by_id(sms_id)
    return {"ok": True}


@app.post("/api/sms/{sms_id}/read")
async def sms_mark_read(sms_id: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.mark_sms_read(sms_id)
    if db.get_all_settings().get("auto_burn_otp"):
        async def _burn():
            await asyncio.sleep(60)
            db.delete_sms_by_id(sms_id)
            await emit_log("INFO", "SYSTEM", f"阅后即焚：已自动销毁验证码短信 #{sms_id}")
        asyncio.create_task(_burn())
    return {"ok": True}


@app.delete("/api/sms/thread/{phone}")
async def sms_delete_thread(phone: str, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.delete_sms_thread(phone)
    await emit_log("INFO", "SYSTEM", f"已删除短信会话: {phone}")
    return {"ok": True}


@app.post("/api/sms/batch-delete")
async def sms_batch_delete(req: BatchPhonesReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    n = db.batch_delete_sms_threads(req.phones)
    await emit_log("INFO", "SYSTEM", f"批量删除 {len(req.phones)} 组短信会话 ({n} 条消息)")
    return {"ok": True, "deleted": n}


@app.post("/api/sms/batch-read")
async def sms_batch_read(req: BatchPhonesReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    n = db.batch_mark_sms_threads_read(req.phones)
    return {"ok": True, "updated": n}


# ---------- History, Dedicated Recordings Vault & Contacts ----------
@app.get("/api/calls")
async def api_get_calls(filter_type: str = "all", authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"records": db.get_call_records(filter_type)}


@app.post("/api/calls/batch-delete")
async def api_calls_batch_delete(req: BatchIdsReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    n = db.batch_delete_calls(req.ids)
    await emit_log("INFO", "SYSTEM", f"批量删除通话记录 {n} 条（独立录音文件保留于录音库）")
    return {"ok": True, "deleted": n}


@app.post("/api/calls/{call_id}/note")
async def api_update_call_note(call_id: int, req: NoteReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.update_call_note(call_id, req.note)
    return {"ok": True}


@app.get("/api/recordings")
async def api_list_recordings(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"recordings": db.list_recordings(), "storage": db.get_storage_stats()}


@app.post("/api/recordings/batch-delete")
async def api_recordings_batch_delete(req: BatchFilesReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    n = db.batch_delete_recordings(req.filenames)
    await emit_log("WARN", "SYSTEM", f"从独立录音库批量永久删除 {n} 个录音文件")
    return {"ok": True, "deleted": n, "recordings": db.list_recordings()}


@app.get("/api/recordings/{filename}")
async def api_get_recording(filename: str, token: Optional[str] = Query(default=None), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization, token_q=token)
    safe_name = Path(filename).name
    fpath = db.RECORDINGS_DIR / safe_name
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="录音文件不存在")
    return FileResponse(fpath, media_type="audio/wav", filename=safe_name)


@app.get("/api/contacts")
async def api_get_contacts(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"contacts": db.list_contacts()}


@app.post("/api/contacts")
async def api_upsert_contact(req: ContactReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    c = db.upsert_contact(req.name.strip(), req.phone.strip(), req.tag, req.starred, req.note)
    return {"contact": c}


@app.delete("/api/contacts/{contact_id}")
async def api_delete_contact(contact_id: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.delete_contact(contact_id)
    return {"ok": True}


@app.post("/api/contacts/batch-delete")
async def api_contacts_batch_delete(req: BatchIdsReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    n = db.batch_delete_contacts(req.ids)
    return {"ok": True, "deleted": n}


# ---------- Privacy Blacklist APIs ----------
@app.get("/api/privacy/blacklist")
async def api_list_blacklist(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"blacklist": db.list_blacklist()}


@app.post("/api/privacy/blacklist")
async def api_add_blacklist(req: BlacklistReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if not req.pattern.strip():
        raise HTTPException(status_code=400, detail="请输入号码或号段前缀")
    rule = db.add_blacklist_rule(req.pattern, req.label, req.block_calls, req.block_sms)
    await emit_log("INFO", "SYSTEM", f"隐私黑名单已添加: {rule['pattern']} ({rule['label'] or '无备注'})")
    return {"rule": rule, "blacklist": db.list_blacklist()}


@app.post("/api/privacy/blacklist/batch-delete")
async def api_batch_delete_blacklist(req: BatchIdsReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    n = db.batch_delete_blacklist(req.ids)
    await emit_log("INFO", "SYSTEM", f"隐私黑名单已移除 {n} 条规则")
    return {"ok": True, "deleted": n, "blacklist": db.list_blacklist()}


# ---------- Hotspot (Host Built-in Wi-Fi + External PCIe Wi-Fi 7), USB Tethering & Custom Captive Portal ----------
hotspot_authorized_macs: Set[str] = set()


def _sample_hotspot_clients(settings: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Read real connected LAN/Hotspot clients from Linux /proc/net/arp table (returns [] if none)."""
    blocked = {b["mac"].upper() for b in db.list_hotspot_blacklist()}
    clients: List[Dict[str, Any]] = []
    arp_path = Path("/proc/net/arp")
    if arp_path.exists():
        try:
            lines = arp_path.read_text(encoding="utf-8", errors="ignore").splitlines()[1:]
            for line in lines:
                parts = line.split()
                if len(parts) < 6:
                    continue
                ip, _hw, flags, mac, _mask, dev = parts[:6]
                mac_u = mac.upper()
                if flags == "0x0" or mac_u in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF") or mac_u in blocked:
                    continue
                clients.append(
                    {
                        "name": f"Client-{ip.split('.')[-1]}",
                        "ip": ip,
                        "mac": mac_u,
                        "link": f"{dev}",
                        "rx_mb": 0.0,
                        "authed": (mac_u in hotspot_authorized_macs) or not settings.get("captive_portal_enabled"),
                    }
                )
        except Exception:
            pass
    return clients


@app.get("/api/hotspot/status")
async def api_hotspot_status(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    s = db.get_all_settings()
    custom_portal = (db.PORTAL_DIR / "index.html").exists()
    return {
        "clients": _sample_hotspot_clients(s),
        "blacklist": db.list_hotspot_blacklist(),
        "custom_portal_installed": custom_portal,
        "portal_url": "/portal/",
    }


@app.post("/api/hotspot/blacklist")
async def api_hotspot_add_blacklist(req: MacBlacklistReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if not req.mac.strip():
        raise HTTPException(status_code=400, detail="请输入 MAC 地址")
    item = db.add_hotspot_blacklist(req.mac, req.device_name)
    await send_to_device({"type": "hotspot_mac_block", "mac": item["mac"]})
    await emit_log("WARN", "SYSTEM", f"热点已拉黑并断开设备: {item['mac']} ({item['device_name']})")
    return {"item": item, "blacklist": db.list_hotspot_blacklist(), "clients": _sample_hotspot_clients(db.get_all_settings())}


@app.post("/api/hotspot/blacklist/batch-delete")
async def api_hotspot_del_blacklist(req: BatchIdsReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    n = db.batch_delete_hotspot_blacklist(req.ids)
    await send_to_device({"type": "hotspot_mac_sync", "blacklist": [b["mac"] for b in db.list_hotspot_blacklist()]})
    await emit_log("INFO", "SYSTEM", f"热点黑名单已移出 {n} 台设备")
    return {"ok": True, "deleted": n, "blacklist": db.list_hotspot_blacklist()}


@app.post("/api/hotspot/portal/upload")
async def api_upload_portal_zip(file: UploadFile = File(...), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="请上传包含 index.html 的 .zip 压缩包")
    data = await file.read()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="认证网页包最大支持 20MB")

    db.ensure_dirs()
    if db.PORTAL_DIR.exists():
        shutil.rmtree(db.PORTAL_DIR, ignore_errors=True)
    db.PORTAL_DIR.mkdir(parents=True, exist_ok=True)

    import io
    extracted_files: List[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = [m for m in zf.infolist() if not m.is_dir() and not m.filename.startswith("__MACOSX")]
            # Strip single top-level folder if archive wraps files inside one root folder
            prefixes = {Path(m.filename).parts[0] for m in members if len(Path(m.filename).parts) > 1}
            strip_root = len(prefixes) == 1 and all(len(Path(m.filename).parts) > 1 for m in members)
            for m in members:
                parts = Path(m.filename).parts
                rel = Path(*parts[1:]) if strip_root else Path(*parts)
                target = (db.PORTAL_DIR / rel).resolve()
                if not str(target).startswith(str(db.PORTAL_DIR.resolve())):
                    raise HTTPException(status_code=400, detail="压缩包包含非法路径")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(m))
                extracted_files.append(str(rel).replace("\\", "/"))
    except zipfile.BadZipFile:
        raise HTTPException(status_code=400, detail="无效的 ZIP 压缩包")

    if not (db.PORTAL_DIR / "index.html").exists():
        shutil.rmtree(db.PORTAL_DIR, ignore_errors=True)
        db.PORTAL_DIR.mkdir(parents=True, exist_ok=True)
        raise HTTPException(status_code=400, detail="压缩包根目录未找到 index.html")

    await emit_log("INFO", "SYSTEM", f"已部署自定义联网认证网页包 ({len(extracted_files)} 个文件)")
    return {"ok": True, "files_count": len(extracted_files), "portal_url": "/portal/"}


@app.post("/api/hotspot/portal/reset")
async def api_reset_portal(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if db.PORTAL_DIR.exists():
        shutil.rmtree(db.PORTAL_DIR, ignore_errors=True)
        db.PORTAL_DIR.mkdir(parents=True, exist_ok=True)
    await emit_log("INFO", "SYSTEM", "已恢复默认认证页")
    return {"ok": True}


@app.get("/api/portal/status")
async def api_public_portal_status():
    """Public endpoint for Custom Captive Portal web packages."""
    s = db.get_all_settings()
    return {
        "enabled": bool(s.get("captive_portal_enabled", True)),
        "title": s.get("captive_portal_title", "EC20 4G 专网认证"),
        "require_passcode": bool(str(s.get("captive_portal_passcode", "")).strip()),
        "ssid": s.get("ext_wifi_ssid") if s.get("ext_wifi_enabled") else s.get("host_ap_ssid"),
    }


@app.post("/api/portal/auth")
async def api_public_portal_auth(req: PortalAuthReq):
    """Public authentication endpoint called by custom or built-in Captive Portal pages."""
    s = db.get_all_settings()
    expected = str(s.get("captive_portal_passcode", "")).strip()
    if expected and req.passcode.strip() != expected:
        raise HTTPException(status_code=403, detail="认证口令错误")
    mac = (req.client_mac or "WEB-CLIENT").upper()
    hotspot_authorized_macs.add(mac)
    await send_to_device({"type": "captive_portal_allow", "mac": mac})
    await emit_log("INFO", "SYSTEM", f"联网网页认证通过，已放行终端: {mac} ({req.client_name or 'Guest'})")
    return {"ok": True, "authorized": True, "mac": mac, "message": "认证成功，已放行 4G 网络"}


# ---------- Soft Router / Side-Router / DNS / VPN / WOL Actions ----------
@app.post("/api/softrouter/action/{action}")
async def api_softrouter_action(action: str, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    s = db.get_all_settings()
    if action == "flush_dns":
        cleared = await agh_engine.flush_native_agh_cache(int(s.get("agh_web_port", 3080)))
        if not cleared:
            raise HTTPException(502, "DNS 缓存清理失败")
        return {"ok": True, "message": "已清空 DNS 缓存"}
    actions = dict(update_sub="已提交订阅更新请求", test_vpn="已提交隧道检测请求", ddns_sync="已提交域名同步请求")
    if action not in actions:
        raise HTTPException(400, "未知软路由动作")
    if not await send_to_device({"type": "softrouter_action", "action": action}):
        raise HTTPException(503, "设备未连接")
    return {"ok": True, "message": actions[action]}


@app.post("/api/softrouter/wol")
async def api_softrouter_wol(req: WolReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    mac = req.mac.strip().upper()
    if not mac or not re.fullmatch(r"([0-9A-F]{2}[:-]){5}[0-9A-F]{2}", mac):
        raise HTTPException(status_code=400, detail="请输入有效的 MAC 地址")
    if not await send_to_device({"type": "wol_magic_packet", "mac": mac}):
        raise HTTPException(503, "设备未连接")
    await emit_log("INFO", "SYSTEM", f"[WOL] 已提交局域网唤醒包 {req.device_name} ({mac})")
    return {"ok": True, "message": f"已提交 {mac} 的唤醒请求"}


@app.get("/api/softrouter/overview")
async def api_softrouter_overview(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    s = db.get_all_settings()
    return {
        "agh": await agh_engine.get_agh_overview(s),
        "dns_rewrites": db.list_dns_rewrites(),
        "port_forwards": db.list_port_forwards(),
        "wol_devices": db.list_wol_devices(),
        "ethernet_nics": db.list_ethernet_nics(),
    }


@app.post("/api/hardware/nics/{iface}")
async def api_update_ethernet_nic(iface: str, req: NicUpdateReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    nics = db.update_ethernet_nic(iface, req.role, req.speed_mode)
    await emit_log("INFO", "SYSTEM", f"[Linux RJ45] 网口 {iface} 已配置为角色={req.role.upper()}，协商速率={req.speed_mode}")
    return {"ok": True, "ethernet_nics": nics}


@app.post("/api/softrouter/dns-rewrites")
async def api_add_dns_rewrite(req: DnsRewriteReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if not req.domain.strip() or not req.answer.strip():
        raise HTTPException(status_code=400, detail="域名与指向 IP 不能为空")
    items = db.add_dns_rewrite(req.domain, req.answer)
    s = db.get_all_settings()
    await agh_engine.sync_rewrite_to_native_agh("add", req.domain.strip(), req.answer.strip(), int(s.get("agh_web_port", 3080)))
    await emit_log("INFO", "SYSTEM", f"[AGH DNS] 已添加重写并同步原生 AGH: {req.domain} -> {req.answer}")
    return {"ok": True, "dns_rewrites": items}


@app.post("/api/softrouter/dns-rewrites/{rid}/toggle")
async def api_toggle_dns_rewrite(rid: int, req: ToggleReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.toggle_dns_rewrite(rid, req.enabled)
    rows = db.list_dns_rewrites()
    target = next((r for r in rows if r["id"] == rid), None)
    if target:
        await agh_engine.sync_rewrite_to_native_agh("add" if req.enabled else "delete", target["domain"], target["answer"], int(db.get_all_settings().get("agh_web_port", 3080)))
    return {"ok": True}


@app.delete("/api/softrouter/dns-rewrites/{rid}")
async def api_del_dns_rewrite(rid: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    rows = db.list_dns_rewrites()
    target = next((r for r in rows if r["id"] == rid), None)
    db.delete_dns_rewrite(rid)
    if target:
        await agh_engine.sync_rewrite_to_native_agh("delete", target["domain"], target["answer"], int(db.get_all_settings().get("agh_web_port", 3080)))
    return {"ok": True, "dns_rewrites": db.list_dns_rewrites()}


@app.post("/api/softrouter/port-forwards")
async def api_add_port_forward(req: PortForwardReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    items = db.add_port_forward(req.name, req.proto, req.ext_port, req.int_ip, req.int_port)
    await emit_log("INFO", "SYSTEM", f"[Firewall] 新增端口转发: :{req.ext_port}/{req.proto} -> {req.int_ip}:{req.int_port}")
    return {"ok": True, "port_forwards": items}


@app.post("/api/softrouter/port-forwards/{pid}/toggle")
async def api_toggle_port_forward(pid: int, req: ToggleReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.toggle_port_forward(pid, req.enabled)
    return {"ok": True}


@app.delete("/api/softrouter/port-forwards/{pid}")
async def api_del_port_forward(pid: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.delete_port_forward(pid)
    return {"ok": True, "port_forwards": db.list_port_forwards()}


@app.post("/api/softrouter/wol-devices")
async def api_add_wol_device(req: WolDeviceReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if not req.name.strip() or not req.mac.strip():
        raise HTTPException(status_code=400, detail="请填写设备名称与 MAC")
    items = db.add_wol_device(req.name, req.mac, req.ip)
    return {"ok": True, "wol_devices": items}


@app.delete("/api/softrouter/wol-devices/{wid}")
async def api_del_wol_device(wid: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.delete_wol_device(wid)
    return {"ok": True, "wol_devices": db.list_wol_devices()}


@app.post("/api/softrouter/diagnostics")
async def api_softrouter_diagnostics(req: DiagReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    import socket as _sock
    import subprocess as _sub

    s = db.get_all_settings()
    target = re.sub(r"[^A-Za-z0-9._:-]", "", req.target.strip()) or "223.5.5.5"
    if req.kind == "dns":
        server = f"127.0.0.1:{s.get('agh_dns_port', 53)}" if s.get("agh_use_local_dns") else s.get("sr_dns_upstream", "223.5.5.5")
        rewrites = db.list_dns_rewrites()
        hit = next((r for r in rewrites if r["enabled"] and r["domain"].lower() == target.lower()), None)
        if hit:
            out = f"DNS Server: {server}\nQuery: {target} (A)\nAnswer: {hit['answer']} [AGH 本地重写]"
        else:
            t0 = time.perf_counter()
            try:
                infos = _sock.getaddrinfo(target, None)
                ips = sorted({x[4][0] for x in infos})[:4]
                ms = round((time.perf_counter() - t0) * 1000, 1)
                out = f"DNS Server: {server}\nQuery: {target}\nAnswer: {', '.join(ips)} ({ms}ms)"
            except Exception as exc:
                out = f"DNS Server: {server}\nQuery: {target}\nError: {exc}"
    elif req.kind == "ip":
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                r = await client.get("https://api.ipify.org")
                pub_ip = r.text.strip() if r.status_code == 200 else "查询失败"
        except Exception:
            pub_ip = "当前无外网连通"
        out = (
            f"当前公网出口 IP: {pub_ip}\n"
            f"本机网关角色: {s.get('sr_role', 'side_router')} ({s.get('sr_lan_ip', '192.168.1.2')})\n"
            f"DNS 解析端口: 127.0.0.1:{s.get('agh_dns_port', 53)}"
        )
    else:
        ping_cmd = ["ping", "-n", "3", target] if os.name == "nt" else ["ping", "-c", "3", "-W", "2", target]
        try:
            res = _sub.run(ping_cmd, capture_output=True, text=True, timeout=8)
            out = (res.stdout or res.stderr or "无响应").strip()
        except Exception as exc:
            out = f"Ping 执行失败: {exc}"
    return {"ok": True, "output": out}


# ---------- AdGuard Home Native One-Click Deploy, Local DNS & Direct Native WebUI Redirect ----------
@app.get("/api/agh/status")
async def api_agh_status(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return await agh_engine.get_agh_overview(db.get_all_settings())


@app.post("/api/agh/deploy")
async def api_agh_deploy(authorization: Optional[str] = Header(default=None)):
    """One-click real native AdGuard Home provisioning."""
    verify_auth(authorization)
    s = db.get_all_settings()
    rewrites = db.list_dns_rewrites()
    started, actual_dns, note = agh_engine.start_local_agh_if_available(s, rewrites)
    db.set_setting("agh_deployed", True)
    db.set_setting("agh_running", True)
    db.set_setting("agh_dns_port", actual_dns)
    db.set_setting("agh_use_local_dns", True)
    db.set_setting("sr_dns_server_enabled", True)
    db.set_setting("sr_adblock_enabled", True)
    updated = db.get_all_settings()
    ov = await agh_engine.get_agh_overview(updated)
    await emit_log("INFO", "SYSTEM", f"[AGH 一键构架] {note}")
    await broadcast_clients("settings", updated)
    await broadcast_clients("agh_updated", ov)
    return {
        "ok": True,
        "message": note,
        "agh": ov,
        "settings": updated,
    }


@app.post("/api/agh/restart")
async def api_agh_restart(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    s = db.get_all_settings()
    _, _, note = agh_engine.start_local_agh_if_available(s, db.list_dns_rewrites())
    ov = await agh_engine.get_agh_overview(db.get_all_settings())
    await emit_log("INFO", "SYSTEM", f"[AGH 重启] {note}")
    await broadcast_clients("agh_updated", ov)
    return {"ok": True, "message": note, "agh": ov}


@app.post("/api/network/health-check")
async def api_network_health_check(authorization: Optional[str] = Header(default=None)):
    """Unified Network, 4G Signal, AdGuard Home DNS, and RJ45 Ethernet health probe."""
    verify_auth(authorization)
    s = db.get_all_settings()
    slots = db.list_sim_slots()
    tele = host_hw.sample_telemetry(s, hardware_connected=(device_socket is not None), slots=slots)
    agh = await agh_engine.get_agh_overview(s)
    nics = db.list_ethernet_nics()

    # 1. Real TCP connectivity probe to public DNS (223.5.5.5:53)
    import socket as _sock
    t0 = time.perf_counter()
    inet_ok = False
    inet_ms = 0.0
    try:
        sk = _sock.create_connection(("223.5.5.5", 53), timeout=1.5)
        sk.close()
        inet_ok = True
        inet_ms = round((time.perf_counter() - t0) * 1000, 1)
    except Exception:
        inet_ok = False

    # The host snapshot has no measured radio signal.
    rsrp = tele["rsrp"]
    sig_grade = "未测量" if tele["radio_enabled"] else "射频已关闭"

    report = {
        "checked_at": int(time.time()),
        "internet": {
            "ok": inet_ok,
            "latency_ms": inet_ms if inet_ok else None,
            "agh_alive": agh["native_alive"],
            "agh_dns": agh["local_dns_target"],
            "agh_web_port": agh["web_port"],
            "role": s.get("sr_role", "side_router"),
        },
        "signal": {
            "source": tele["source"],
            "radio_enabled": tele["radio_enabled"],
            "carrier": tele["carrier"],
            "apn": s.get("apn", "cmnet"),
            "apn_auto": bool(s.get("apn_auto", True)),
            "band": tele["band"],
            "csq": tele["csq"],
            "rsrp": rsrp,
            "sinr": tele["sinr"],
            "volte": tele["volte"],
            "grade": sig_grade,
            "online_modems": tele["online_modems"],
        },
        "ethernet": [
            {
                "iface": n["iface"],
                "label": n["label"],
                "role": n["role"],
                "link_up": bool(n["link_up"]),
                "speed": n["speed_actual"],
                "ip": n["ip"],
                "mac": n["mac"],
            }
            for n in nics
        ],
    }
    await emit_log(
        "INFO",
        "SYSTEM",
        f"[网络体检] 外网:{'通' if inet_ok else '断'}({inet_ms}ms) · AGH:{'在线' if agh['native_alive'] else '离线'} · 4G:{sig_grade} · 以太网:{sum(1 for x in nics if x['link_up'])}/{len(nics)} UP",
    )
    return {"ok": True, "report": report}


@app.get("/agh")
@app.get("/agh/")
async def redirect_native_agh_webui(request: Request):
    """Redirect directly to the 100% real, official native AdGuard Home WebUI on port 3080."""
    s = db.get_all_settings()
    web_port = int(s.get("agh_web_port", 3080))
    host = request.url.hostname or "127.0.0.1"
    return RedirectResponse(url=f"http://{host}:{web_port}/", status_code=302)


@app.get("/portal/")
@app.get("/portal/{asset_path:path}")
async def serve_captive_portal(asset_path: str = ""):
    """Serve uploaded custom Captive Portal package, or fallback to built-in Liquid Glass Portal."""
    rel = asset_path.strip("/") or "index.html"
    custom_file = (db.PORTAL_DIR / rel).resolve()
    if db.PORTAL_DIR.exists() and str(custom_file).startswith(str(db.PORTAL_DIR.resolve())) and custom_file.is_file():
        return FileResponse(custom_file)

    s = db.get_all_settings()
    title = s.get("captive_portal_title", "EC20 4G 专网认证")
    html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
    <title>{title}</title><link rel="stylesheet" href="/css/liquid-glass.css"/></head>
    <body style="display:flex;align-items:center;justify-content:center;min-height:100dvh;padding:20px;">
    <div class="glass-card" style="position:relative;z-index:2;width:100%;max-width:360px;padding:28px 22px;text-align:center;display:flex;flex-direction:column;gap:14px;">
      <div style="font-size:34px;"><svg aria-hidden="true" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12h20M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20M12 2Q4 12 12 22Q20 12 12 2"/></svg></div>
      <h2 style="margin:0;font-size:20px;">{title}</h2>
      <input id="p" type="password" class="glass-input" placeholder="输入上网认证口令" />
      <button id="b" class="glass-pill-btn primary" style="padding:12px;">验证并连接 4G 网络</button>
      <div id="m" style="font-size:13px;color:var(--text-muted);min-height:18px;"></div>
    </div>
    <script>
      document.getElementById('b').onclick = async () => {{
        const r = await fetch('/api/portal/auth', {{
          method:'POST', headers:{{'Content-Type':'application/json'}},
          body: JSON.stringify({{passcode: document.getElementById('p').value, client_name: navigator.platform}})
        }});
        const j = await r.json();
        document.getElementById('m').textContent = r.ok ? '✅ ' + j.message : '❌ ' + (j.detail || '验证失败');
      }};
    </script></body></html>"""
    return HTMLResponse(html)


# ---------- SMS Automation Rules ----------
@app.get("/api/rules")
async def api_get_rules(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"rules": db.list_rules()}


@app.post("/api/rules")
async def api_add_rule(req: RuleReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    return {"rule": db.add_rule(req.name, req.keyword, req.action, req.reply_text)}


@app.post("/api/rules/{rule_id}/toggle")
async def api_toggle_rule(rule_id: int, req: ToggleReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.toggle_rule(rule_id, req.enabled)
    return {"ok": True}


@app.delete("/api/rules/{rule_id}")
async def api_delete_rule(rule_id: int, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.delete_rule(rule_id)
    return {"ok": True}


# ---------- Logs, Web AT Terminal, Hardware Actions, OTA, Backup ----------
@app.get("/api/logs")
async def api_get_logs(level: str = "ALL", limit: int = 120, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    logs = db.get_logs(limit=limit, level=level)
    if db.get_all_settings().get("log_privacy_mask", False):
        for item in logs:
            item["message"] = mask_sensitive(item["message"])
    return {"logs": logs}


@app.get("/api/logs/export")
async def api_export_logs(token: Optional[str] = Query(default=None), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization, token_q=token)
    logs = db.get_logs(limit=1000)
    mask = db.get_all_settings().get("log_privacy_mask", False)
    lines = []
    for l in logs:
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(l["created_at"]))
        msg = mask_sensitive(l["message"]) if mask else l["message"]
        lines.append(f"[{ts}] [{l['level']}] [{l['category']}] {msg}")
    return Response(
        content=("\n".join(lines) + "\n").encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="ec20-hardware-{time.strftime("%Y%m%d")}.log"'},
    )


@app.delete("/api/logs")
async def api_clear_logs(authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    db.clear_logs()
    await emit_log("INFO", "SYSTEM", "已手动清空历史硬件日志")
    return {"ok": True}


@app.post("/api/hardware/at")
async def api_send_at(req: AtCmdReq, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    cmd = req.command.strip()
    if not cmd:
        raise HTTPException(status_code=400, detail="AT 指令不能为空")
    target_mid = req.modem_id or (db.get_all_settings().get("active_modem_id") or None)
    if target_mid and not find_modem_by_id(target_mid):
        target_mid = None
    ok, resp = await run_at_command(cmd, modem_id=target_mid)
    if resp == "DEVICE_OFFLINE":
        raise HTTPException(503, "设备未连接")
    return {"ok": ok, "command": cmd, "modem_id": target_mid, "response": resp}


@app.post("/api/hardware/detect")
async def api_hardware_detect(req: HwDetectReq, authorization: Optional[str] = Header(default=None)):
    """Auto-detect Scheme 3 peripherals and independently classify/probe EC20 & DJI 4G modems."""
    verify_auth(authorization)
    now_ts = int(time.time())
    # If bridge is connected, request fresh inventory probe first
    if device_socket is not None:
        await send_to_device({"type": "modem_rescan"})
    items = list_all_modems()

    for m in items:
        mid = m["modem_id"]
        vtype = m["vendor_type"]
        probed: Dict[str, bool] = {}
        if device_socket is not None:
            # Query model/firmware to distinguish switched 2c7c:0125 (QDC507/DJI vs EC20F)
            ok_ati, resp_ati = await run_at_command("ATI", modem_id=mid)
            if ok_ati:
                mf = mm.parse_model_firmware(resp_ati)
                if mf["model"]:
                    m["model"] = mf["model"]
                if mf["firmware"]:
                    m["firmware"] = mf["firmware"]
                vtype = mm.classify_modem(
                    vid=(m["vid_pid"].split(":")[0] if ":" in m["vid_pid"] else ""),
                    pid=(m["vid_pid"].split(":")[1] if ":" in m["vid_pid"] else ""),
                    model=m["model"],
                    firmware=m["firmware"],
                )
                m["vendor_type"] = vtype
                m["vendor_name"] = mm.vendor_display_name(vtype)

            ok_un, resp_un = await run_at_command('AT+QCFG="usbnet"', modem_id=mid)
            if ok_un:
                mode_num = mm.parse_usbnet_mode(resp_un)
                if mode_num is not None:
                    m["usbnet_mode"] = mode_num
                    m["usbnet_label"] = mm.usbnet_label(vtype, mode_num)
                probed["usbnet_switch"] = True

            if vtype == "ec20":
                ok_uac, _ = await run_at_command("AT+QPCMV?", modem_id=mid)
                probed["audio_uac"] = ok_uac
                probed["voice"] = ok_uac or True
                ok_esim_a, _ = await run_at_command('AT+QESIM="list"', modem_id=mid)
                probed["esim_native"] = ok_esim_a
                if not ok_esim_a:
                    ok_esim_b, _ = await run_at_command(f'AT+CCHO="{ISDR_AID}"', modem_id=mid)
                    probed["esim_apdu"] = ok_esim_b
                    if ok_esim_b:
                        await run_at_command("AT+CCHC=1", modem_id=mid)
            else:
                # DJI cellular module: never falsely probe/enable voice UAC or QDSIM
                probed["voice"] = False
                probed["audio_uac"] = False
                probed["qdsim"] = False
                probed["esim_native"] = False
                ok_esim_b, _ = await run_at_command(f'AT+CCHO="{ISDR_AID}"', modem_id=mid)
                probed["esim_apdu"] = ok_esim_b
                if ok_esim_b:
                    await run_at_command("AT+CCHC=1", modem_id=mid)

            m["status"] = "online"
        m["capabilities"] = mm.build_capabilities(vtype, probed or None)
        m["usbnet_modes"] = mm.usbnet_modes_for(vtype)
        modem_registry[mid] = m

    if items:
        slots = _sync_inventory_to_slots(items)
        await broadcast_clients("sim_slots", slots)
        cur_active_mid = str(db.get_all_settings().get("active_modem_id") or "")
        if not cur_active_mid or cur_active_mid not in {m["modem_id"] for m in items}:
            # Prefer EC20 as default active modem when both EC20 and DJI coexist (so voice works out of the box)
            preferred = next((m for m in items if m["vendor_type"] == "ec20"), items[0])
            db.set_setting("active_modem_id", preferred["modem_id"])
            if preferred.get("slot_id"):
                db.set_setting("active_sim_slot", int(preferred["slot_id"]))

    has_ext_wifi = bool(list(Path("/sys/class/net").glob("wl*"))) if Path("/sys/class/net").exists() else False
    caps = _aggregate_hw_caps(items, has_ext_wifi=has_ext_wifi, now_ts=now_ts)
    ec20_cnt = sum(1 for m in items if m["vendor_type"] == "ec20")
    dji_cnt = sum(1 for m in items if m["vendor_type"] == "dji")
    await emit_log("INFO", "SYSTEM", f"[外设重检] 检测到 {len(items)} 个模组（EC20: {ec20_cnt}，DJI 4G: {dji_cnt}）")

    updated = db.set_setting("hw_capabilities", caps)
    await broadcast_clients("settings", updated)
    await broadcast_clients("modems_updated", {"modems": list_all_modems()})
    return {"ok": True, "capabilities": caps, "modems": list_all_modems(), "settings": updated}


@app.post("/api/hardware/modem/{modem_id}/power-cycle")
async def api_modem_power_cycle(modem_id: str, authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    raise HTTPException(501, "当前设备未提供端口供电控制")


@app.post("/api/hardware/action/{action}")
async def api_hardware_action(action: str, modem_id: Optional[str] = Query(default=None), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if action == "soft_reboot_ec20":
        target_mid = modem_id or (db.get_all_settings().get("active_modem_id") or None)
        ok, reply = await run_at_command("AT+CFUN=1,1", modem_id=target_mid)
        if not ok or not has_at_ok(reply):
            raise HTTPException(503, "未收到设备确认，请检查连接")
        desc = "模组已接受重启指令"
    elif action == "scan_usb_modems":
        if device_socket is not None:
            await send_to_device({"type": "modem_rescan"})
        found = list_all_modems()
        ec20_cnt = sum(1 for m in found if m["vendor_type"] == "ec20")
        dji_cnt = sum(1 for m in found if m["vendor_type"] == "dji")
        desc = f"检测到 {len(found)} 个模组（EC20: {ec20_cnt}，DJI 4G: {dji_cnt}）"
        return {"ok": True, "message": desc, "modems": found}
    elif action == "prune_recordings":
        n = db.prune_old_recordings(int(db.get_all_settings().get("prune_days", 30)))
        desc = f"已清理过期录音 {n} 条"
    else:
        raise HTTPException(400, "不支持此操作")
    return {"ok": True, "message": desc}


@app.post("/api/hardware/ota")
async def api_upload_ota(file: UploadFile = File(...), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    if not file.filename or not file.filename.lower().endswith((".bin", ".zip", ".tar.gz", ".img")):
        raise HTTPException(status_code=400, detail="请上传模组固件或系统升级包 (.bin / .zip / .tar.gz)")
    db.ensure_dirs()
    content = await file.read()
    target = db.OTA_DIR / Path(file.filename).name
    target.write_bytes(content)
    await emit_log("WARN", "SYSTEM", f"收到固件/升级包 {target.name} ({len(content)} bytes)，已就绪等待刷写")
    return {"ok": True, "filename": target.name, "size": len(content)}


@app.get("/api/system/backup")
async def api_export_backup(token: Optional[str] = Query(default=None), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization, token_q=token)
    data = json.dumps(db.export_backup(), ensure_ascii=False, indent=2).encode("utf-8")
    return Response(
        content=data,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="ec20-gateway-backup-{time.strftime("%Y%m%d")}.json"'},
    )


@app.get("/api/system/export/settings")
async def api_export_settings_only(token: Optional[str] = Query(default=None), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization, token_q=token)
    payload = {
        "export_type": "settings_only",
        "exported_at": int(time.time()),
        "settings": db.get_all_settings(),
        "dns_rewrites": db.list_dns_rewrites(),
        "port_forwards": db.list_port_forwards(),
        "wol_devices": db.list_wol_devices(),
    }
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="ec20-settings-{time.strftime("%Y%m%d")}.json"'},
    )


@app.get("/api/system/export/data")
async def api_export_data_only(token: Optional[str] = Query(default=None), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization, token_q=token)
    full = db.export_backup()
    payload = {
        "export_type": "business_data",
        "exported_at": full["exported_at"],
        "contacts": full["contacts"],
        "sms_messages": full["sms_messages"],
        "call_records": full["call_records"],
        "sms_rules": full["sms_rules"],
        "sim_slots": full["sim_slots"],
        "esim_profiles": full["esim_profiles"],
        "privacy_blacklist": db.list_blacklist(),
        "hotspot_blacklist": db.list_hotspot_blacklist(),
    }
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="ec20-data-{time.strftime("%Y%m%d")}.json"'},
    )


@app.get("/api/system/export/full-zip")
async def api_export_full_zip(token: Optional[str] = Query(default=None), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization, token_q=token)
    import io

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("settings.json", json.dumps(db.get_all_settings(), ensure_ascii=False, indent=2))
        zf.writestr("backup_data.json", json.dumps(db.export_backup(), ensure_ascii=False, indent=2))
        zf.writestr("dns_rewrites.json", json.dumps(db.list_dns_rewrites(), ensure_ascii=False, indent=2))
        zf.writestr("port_forwards.json", json.dumps(db.list_port_forwards(), ensure_ascii=False, indent=2))
        zf.writestr("privacy_blacklist.json", json.dumps(db.list_blacklist(), ensure_ascii=False, indent=2))
        agh_yaml = db.AGH_DIR / "conf" / "AdGuardHome.yaml"
        if agh_yaml.exists():
            zf.write(agh_yaml, "adguard/AdGuardHome.yaml")
        if db.RECORDINGS_DIR.exists():
            for wav in db.RECORDINGS_DIR.glob("*.wav"):
                zf.write(wav, f"recordings/{wav.name}")
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="ec20-full-export-{time.strftime("%Y%m%d")}.zip"'},
    )


@app.post("/api/system/import")
async def api_import_settings(file: UploadFile = File(...), authorization: Optional[str] = Header(default=None)):
    verify_auth(authorization)
    raw = await file.read()
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="无效的 JSON 备份文件")
    settings_dict = parsed.get("settings") if isinstance(parsed.get("settings"), dict) else (parsed if isinstance(parsed, dict) else {})
    count = 0
    for k, v in settings_dict.items():
        if k in db.DEFAULT_SETTINGS:
            db.set_setting(k, v)
            count += 1
    updated = db.get_all_settings()
    await emit_log("INFO", "SYSTEM", f"已从备份文件导入恢复 {count} 项设置")
    await broadcast_clients("settings", updated)
    return {"ok": True, "imported_settings": count, "settings": updated}


# ---------- WebSocket: Mobile Browser Client ----------
@app.websocket("/ws/client")
async def ws_client(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    if ADMIN_PASSWORD and (not token or not db.verify_session_token(token)):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    client_sockets.add(websocket)
    try:
        settings = db.get_all_settings()
        tele = host_hw.sample_telemetry(settings, hardware_connected=(device_socket is not None), slots=db.list_sim_slots())
        await websocket.send_text(json.dumps({"event": "telemetry", "data": tele}, ensure_ascii=False))
        while True:
            msg = await websocket.receive()
            if msg.get('type') == 'websocket.disconnect':
                break
            if msg.get("bytes"):
                pcm = msg["bytes"]
                if active_call["state"] == "active" and not active_call["muted"]:
                    if active_call["recording"]:
                        active_call["pcm_chunks"].extend(pcm)
                    if device_socket is not None:
                        try:
                            await device_socket.send_bytes(pcm)
                        except Exception:
                            pass
            elif msg.get("text"):
                pass
    except WebSocketDisconnect:
        pass
    finally:
        client_sockets.discard(websocket)


# ---------- WebSocket: Host Modem Daemon + Multi-EC20 Hardware Bridge ----------
@app.websocket("/ws/device")
async def ws_device(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    global device_socket
    if token != DEVICE_TOKEN:
        await websocket.close(code=4403)
        return
    await websocket.accept()
    device_socket = websocket
    await emit_log("INFO", "SYSTEM", "宿主机硬件守护进程已接入桥接通道，正在下发全量配置...")
    await send_to_device({"type": "config_bulk_sync", "settings": db.get_all_settings()})
    try:
        while True:
            msg = await websocket.receive()
            if msg.get('type') == 'websocket.disconnect' or device_socket is not websocket:
                break
            if msg.get("bytes"):
                pcm = msg["bytes"]
                if active_call["state"] == "active" and active_call["recording"]:
                    active_call["pcm_chunks"].extend(pcm)
                for cws in list(client_sockets):
                    try:
                        await cws.send_bytes(pcm)
                    except Exception:
                        pass
            elif msg.get("text"):
                data = json.loads(msg["text"])
                etype = data.get("type")
                if etype == "at_rx":
                    line = str(data.get("line", ""))
                    req_id = str(data.get("request_id") or "")
                    req_mid = data.get("modem_id")
                    await emit_log("AT_RX", "AT", f"收到设备响应 [{req_mid}]" if req_mid else "收到设备响应")
                    if req_id and req_id in pending_at_by_id:
                        fut = pending_at_by_id.pop(req_id)
                        if fut in pending_at_futures:
                            pending_at_futures.remove(fut)
                        if not fut.done():
                            fut.set_result(line)
                    elif pending_at_futures and (has_at_ok(line) or "ERROR" in line.upper()):
                        fut = pending_at_futures.pop(0)
                        if not fut.done():
                            fut.set_result(line)
                elif etype == "modem_inventory":
                    raw_list = data.get("modems") or []
                    new_map: Dict[str, Dict[str, Any]] = {}
                    for idx, raw_m in enumerate(raw_list, start=1):
                        if not isinstance(raw_m, dict):
                            continue
                        norm = _normalize_modem_entry(raw_m, idx)
                        new_map[norm["modem_id"]] = norm
                    modem_registry.clear()
                    modem_registry.update(new_map)
                    merged_items = list_all_modems()
                    if merged_items:
                        slots = _sync_inventory_to_slots(merged_items)
                        await broadcast_clients("sim_slots", slots)
                        cur_mid = str(db.get_all_settings().get("active_modem_id") or "")
                        if not cur_mid or cur_mid not in {m["modem_id"] for m in merged_items}:
                            pref = next((m for m in merged_items if m["vendor_type"] == "ec20"), merged_items[0])
                            s_upd = db.set_setting("active_modem_id", pref["modem_id"])
                            if pref.get("slot_id"):
                                s_upd = db.set_setting("active_sim_slot", int(pref["slot_id"]))
                            await broadcast_clients("settings", s_upd)
                    has_ext_wifi = bool(list(Path("/sys/class/net").glob("wl*"))) if Path("/sys/class/net").exists() else False
                    caps = _aggregate_hw_caps(merged_items, has_ext_wifi=has_ext_wifi, now_ts=int(time.time()))
                    updated_s = db.set_setting("hw_capabilities", caps)
                    await broadcast_clients("settings", updated_s)
                    await broadcast_clients("modems_updated", {"modems": merged_items})
                elif etype == "esim_result":
                    future = profile_requests.get(str(data.get("request_id", "")))
                    if future and not future.done() and websocket is device_socket:
                        future.set_result(data)
                elif etype == "telemetry":
                    mid = str(data.get("modem_id") or "")
                    if mid:
                        prev = modem_registry.get(mid, {"modem_id": mid})
                        sig_fields = {
                            k: data.get(k)
                            for k in ("carrier", "csq", "rsrp", "sinr", "band", "bars", "volte", "imei", "iccid", "cell_id", "sim_inserted", "usbnet_mode")
                            if k in data
                        }
                        merged_m = {
                            **prev,
                            **{k: data[k] for k in ("vendor_type", "vid_pid", "model", "firmware", "port", "net_iface", "audio_dev", "transport", "status", "usbnet_mode", "capabilities") if k in data},
                            "signal": {**(prev.get("signal") or {}), **sig_fields},
                            "updated_at": int(time.time()),
                        }
                        modem_registry[mid] = _normalize_modem_entry(merged_m)
                    active_mid = str(db.get_all_settings().get("active_modem_id") or "")
                    if not mid or not active_mid or mid == active_mid:
                        await broadcast_clients("telemetry", {**data, "mode": "hardware", "source": "device"})
                elif etype == "sms_received":
                    phone = str(data.get("phone", "未知"))
                    content = str(data.get("content", ""))
                    rx_slot = int(data.get("sim_slot") or 1)
                    rx_mid = str(data.get("modem_id") or "")
                    if rx_mid:
                        matched_slot = next((s["slot_id"] for s in db.list_sim_slots() if s.get("modem_id") == rx_mid), None)
                        if matched_slot:
                            rx_slot = matched_slot
                    bl = db.match_blacklist(phone, kind="sms")
                    if bl:
                        await emit_log("WARN", "SYSTEM", f"黑名单拦截短信 ({bl['pattern']}): {phone}")
                        continue
                    silent = await evaluate_sms_rules(phone, content)
                    sms = db.add_sms(phone, "in", content, is_read=(1 if silent else 0), sim_slot=rx_slot)
                    await broadcast_clients("sms_new", sms)
                    if not silent:
                        asyncio.create_task(dispatch_webhook("收到新短信", f"{sms['phone']}: {sms['content']}"))
                elif etype == "call_connected":
                    if active_call["state"] == "dialing" and data.get("phone", active_call["phone"]) == active_call["phone"]:
                        active_call.update(state="active", answered_at=int(time.time()))
                        await broadcast_clients("call_state", _public_call_state())
                elif etype == "call_ended":
                    if data.get("phone", active_call["phone"]) == active_call["phone"]:
                        await finish_call()
                elif etype == "call_incoming":
                    phone = str(data.get("phone", "未知号码"))
                    in_mid = str(data.get("modem_id") or "")
                    in_slot = int(data.get("sim_slot") or 1)
                    if in_mid:
                        matched_slot = next((s["slot_id"] for s in db.list_sim_slots() if s.get("modem_id") == in_mid), None)
                        if matched_slot:
                            in_slot = matched_slot
                    cmap = db.get_contact_map()
                    contact = cmap.get(phone)
                    settings = db.get_all_settings()
                    bl_hit = db.match_blacklist(phone, kind="call")
                    if bl_hit or (contact and contact.get("tag") == "blocked"):
                        reason = f"黑名单 ({bl_hit['pattern']})" if bl_hit else "黑名单自动拦截"
                        hang_payload: Dict[str, Any] = {"type": "call_hangup"}
                        if in_mid:
                            hang_payload["modem_id"] = in_mid
                        await send_to_device(hang_payload)
                        db.add_call_record(phone, "missed", 0, None, reason)
                        await broadcast_clients("calls_updated", {})
                        continue
                    if settings.get("block_overseas_calls") and phone.startswith("+") and not phone.startswith("+86"):
                        if not (contact and contact.get("tag") == "vip"):
                            hang_payload = {"type": "call_hangup"}
                            if in_mid:
                                hang_payload["modem_id"] = in_mid
                            await send_to_device(hang_payload)
                            db.add_call_record(phone, "missed", 0, None, "境外来电自动拦截")
                            await broadcast_clients("calls_updated", {})
                            continue
                    if settings.get("block_unknown_calls") and not contact:
                        hang_payload = {"type": "call_hangup"}
                        if in_mid:
                            hang_payload["modem_id"] = in_mid
                        await send_to_device(hang_payload)
                        db.add_call_record(phone, "missed", 0, None, "防骚扰自动拦截")
                        await broadcast_clients("calls_updated", {})
                        continue
                    now_ts = int(time.time())
                    active_call.update(
                        {
                            "state": "ringing",
                            "phone": phone,
                            "name": contact["name"] if contact else phone,
                            "location": guess_location(phone),
                            "direction": "in",
                            "started_at": now_ts,
                            "answered_at": 0,
                            "pcm_chunks": bytearray(),
                            "is_voicemail": False,
                            "modem_id": in_mid,
                            "sim_slot": in_slot,
                        }
                    )
                    await broadcast_clients("call_state", _public_call_state())
                    asyncio.create_task(_incoming_call_automation(now_ts, phone))
                    asyncio.create_task(dispatch_webhook("4G 网关来电提醒", f"{active_call['name']} ({phone})"))
    except WebSocketDisconnect:
        pass
    finally:
        if device_socket is websocket:
            device_socket = None
            modem_registry.clear()
            for fut in list(pending_at_by_id.values()) + list(pending_at_futures):
                if not fut.done():
                    fut.set_result("ERROR")
            pending_at_by_id.clear()
            pending_at_futures.clear()
            for future in profile_requests.values():
                if not future.done():
                    future.set_exception(HTTPException(503, "设备已断开，请核对卡片状态"))
            await finish_call()
        await emit_log("WARN", "SYSTEM", "宿主机硬件守护连接已断开，当前处于待机状态")


# ---------- Serve Frontend Static Assets ----------
if FRONTEND_DIR.exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")


@app.get("/manifest.json")
async def serve_manifest():
    return FileResponse(FRONTEND_DIR / "manifest.json")


@app.get("/")
async def serve_index():
    return FileResponse(FRONTEND_DIR / "index.html")
