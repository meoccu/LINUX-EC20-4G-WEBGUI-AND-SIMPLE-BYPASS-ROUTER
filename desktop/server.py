"""FastAPI local backend for DJI 4G Desktop App (Windows & Linux GUI)."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import dji_core as core
from . import dji_db as db
from . import dji_pdu as pdu
from .dji_modem import DjiDesktopModem


def _resolve_ui_dir() -> Path:
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        candidate = Path(bundle_root) / "desktop" / "ui"
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parent / "ui"


UI_DIR = _resolve_ui_dir()

logs: List[Dict[str, Any]] = []
active_call: Dict[str, Any] = {
    "phase": "idle",  # idle | dialing | ringing | active
    "phone": "",
    "incoming": False,
    "answered_at": 0,
    "muted": False,
    "held": False,
    "audio_available": False,
    "hint": "",
}


def append_log(level: str, message: str) -> None:
    logs.append({"ts": int(time.time()), "level": level, "message": message})
    if len(logs) > 250:
        del logs[: len(logs) - 250]


modem = DjiDesktopModem(on_log=append_log)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    modem.scan_and_connect()
    try:
        yield
    finally:
        modem.close()


app = FastAPI(title="DJI 4G Desktop", version="1.0.0-dji", lifespan=lifespan, openapi_url=None)


class SettingReq(BaseModel):
    key: str
    value: Any


class SmsSendReq(BaseModel):
    phone: str
    body: str


class PhoneReq(BaseModel):
    phone: str


class ModeReq(BaseModel):
    mode: int


class AtReq(BaseModel):
    command: str


class ApnReq(BaseModel):
    apn: str


class BlacklistReq(BaseModel):
    pattern: str
    label: str = ""
    block_calls: bool = True
    block_sms: bool = True


class IdsReq(BaseModel):
    ids: List[int]


class PhonesReq(BaseModel):
    phones: List[str]


class DtmfReq(BaseModel):
    digit: str


@app.get("/api/status")
def api_status():
    return {
        "telemetry": modem.read_telemetry(),
        "call": active_call,
        "settings": db.get_settings(),
    }


@app.post("/api/modem/rescan")
def api_rescan():
    connected = modem.scan_and_connect()
    return {"connected": connected, "telemetry": modem.read_telemetry()}


@app.post("/api/modem/usbnet")
def api_usbnet(req: ModeReq):
    info = core.usbnet_mode_info(req.mode)
    if info is None:
        raise HTTPException(422, "不支持的 DJI USB 模式")
    if not modem.is_open():
        raise HTTPException(503, "DJI 4G 模块未连接")
    resp = modem.send_at(f'AT+QCFG="usbnet",{req.mode}', 3.0)
    if not core.has_ok(resp):
        raise HTTPException(502, f"模组未确认切换: {resp}")
    append_log("WARN", f"已切换 USB 模式为 {info['title']}，模组将重新枚举")
    return {"ok": True, "mode": info, "message": f"已写入 {info['title']}，数秒后自动重连"}


@app.post("/api/modem/radio")
def api_radio(req: SettingReq):
    if not modem.is_open():
        raise HTTPException(503, "DJI 4G 模块未连接")
    on = bool(req.value)
    resp = modem.send_at("AT+CFUN=1" if on else "AT+CFUN=4", 2.5)
    if not core.has_ok(resp):
        raise HTTPException(502, "射频开关指令未获确认")
    return {"ok": True, "radio_enabled": on}


@app.post("/api/modem/apn")
def api_apn(req: ApnReq):
    clean = req.apn.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", clean):
        raise HTTPException(422, "APN 格式无效")
    if not modem.is_open():
        raise HTTPException(503, "DJI 4G 模块未连接")
    resp = modem.send_at(f'AT+CGDCONT=1,"IP","{clean}"', 2.5)
    if not core.has_ok(resp):
        raise HTTPException(502, "APN 下发失败")
    db.set_setting("auto_apn", False)
    db.set_setting("manual_apn", clean)
    return {"ok": True, "apn": clean}


@app.post("/api/modem/apn-auto")
def api_apn_auto():
    t = modem.read_telemetry()
    apn = core.resolve_auto_apn(t.get("carrier", ""), t.get("iccid", ""))
    db.set_setting("auto_apn", True)
    if not modem.is_open():
        return {"ok": True, "apn": apn, "message": "已开启自适应 APN（连接模组后生效）"}
    resp = modem.send_at(f'AT+CGDCONT=1,"IP","{apn}"', 2.5)
    if not core.has_ok(resp):
        raise HTTPException(502, "自适应 APN 下发失败")
    return {"ok": True, "apn": apn, "message": f"已自适应 APN: {apn}"}


@app.post("/api/modem/reboot")
def api_reboot():
    if not modem.is_open():
        raise HTTPException(503, "DJI 4G 模块未连接")
    resp = modem.send_at("AT+CFUN=1,1", 3.0)
    if not core.has_ok(resp):
        raise HTTPException(502, "重启指令未获确认")
    return {"ok": True, "message": "已发送重启指令"}


@app.post("/api/modem/at")
def api_at(req: AtReq):
    if not modem.is_open():
        raise HTTPException(503, "DJI 4G 模块未连接")
    cmd = req.command.strip()
    if not cmd:
        raise HTTPException(400, "AT 指令不能为空")
    resp = modem.send_at(cmd, 3.0)
    return {"ok": core.has_ok(resp), "command": cmd, "response": resp}


@app.get("/api/sms")
def api_list_sms():
    return {"messages": db.list_sms()}


@app.post("/api/sms/poll")
def api_poll_sms():
    if not modem.is_open():
        raise HTTPException(503, "DJI 4G 模块未连接")
    if not core.has_ok(modem.send_at("AT+CMGF=0", 1.5)):
        raise HTTPException(502, "切换 PDU 模式失败")
    raw = modem.send_at("AT+CMGL=0", 2.5)
    items = core.parse_cmgl_pdu(raw)
    added = 0
    settings = db.get_settings()
    for it in items:
        decoded = pdu.decode_deliver_pdu(it["pdu"])
        if not decoded:
            continue
        if db.matches_blacklist(decoded["sender"], is_call=False):
            append_log("WARN", f"黑名单已拦截短信: {decoded['sender']}")
        else:
            db.add_sms(decoded["sender"], decoded["body"], incoming=True, status="received")
            added += 1
        if settings.get("auto_clear_modem_sms"):
            modem.send_at(f"AT+CMGD={it['index']}", 1.5)
    return {"added": added, "messages": db.list_sms()}


@app.post("/api/sms/send")
def api_send_sms(req: SmsSendReq):
    phone = req.phone.strip()
    body = req.body.strip()
    if not phone or not body:
        raise HTTPException(400, "请填写号码与短信内容")
    if not modem.is_open():
        raise HTTPException(503, "DJI 4G 模块未连接")
    if not core.has_ok(modem.send_at("AT+CMGF=0", 1.5)):
        raise HTTPException(502, "切换 PDU 模式失败")
    hex_pdu, tpdu_len = pdu.encode_submit_pdu(phone, body)
    prompt = modem.send_at(f"AT+CMGS={tpdu_len}", 2.5)
    if ">" not in prompt:
        raise HTTPException(502, "模组未接受发送请求")
    resp = modem.send_at(hex_pdu + "\x1a", 8.0)
    if not core.has_ok(resp):
        raise HTTPException(502, f"发送失败: {resp[:60]}")
    msg = db.add_sms(phone, body, incoming=False, status="submitted")
    return {"ok": True, "message": msg}


@app.post("/api/sms/{sms_id}/dismiss-radar")
def api_dismiss_otp(sms_id: int):
    db.dismiss_otp(sms_id)
    return {"ok": True}


@app.post("/api/sms/read/{phone}")
def api_read_thread(phone: str):
    db.mark_thread_read(phone)
    return {"ok": True}


@app.post("/api/sms/delete-threads")
def api_delete_threads(req: PhonesReq):
    db.delete_threads(req.phones)
    return {"ok": True}


@app.post("/api/call/dial")
def api_dial(req: PhoneReq):
    phone = "".join(ch for ch in req.phone.strip() if ch.isdigit() or ch in "+*#")
    if not phone:
        raise HTTPException(400, "请输入电话号码")
    if not modem.is_open():
        raise HTTPException(503, "DJI 4G 模块未连接")
    if active_call["phase"] != "idle":
        raise HTTPException(409, "当前已有通话")
    resp = modem.send_at(f"ATD{phone};", 3.5)
    if not core.has_ok(resp):
        raise HTTPException(502, "模组未接受拨号指令（固件可能不支持语音呼叫）")
    active_call.update(
        phase="dialing",
        phone=phone,
        incoming=False,
        answered_at=0,
        muted=False,
        held=False,
        audio_available=modem.voice_audio_ready,
        hint="呼叫中" if modem.voice_audio_ready else "信令已拨出（未检测到 USB 音频流）",
    )
    return {"call": active_call}


@app.post("/api/call/hangup")
def api_hangup():
    if active_call["phase"] == "idle":
        return {"call": active_call}
    if modem.is_open():
        modem.send_at("ATH", 2.0)
    dur = max(0, int(time.time()) - active_call["answered_at"]) if active_call["answered_at"] else 0
    db.add_call(active_call["phone"], "in" if active_call["incoming"] else "out", dur, active_call["hint"])
    active_call.update(phase="idle", phone="", incoming=False, answered_at=0, muted=False, held=False, hint="")
    return {"call": active_call}


@app.post("/api/call/mute")
def api_mute():
    if active_call["phase"] != "active" or not modem.is_open():
        raise HTTPException(409, "当前未接通")
    target = not active_call["muted"]
    if not core.has_ok(modem.send_at(f"AT+CMUT={1 if target else 0}", 1.5)):
        raise HTTPException(502, "静音未获确认")
    active_call["muted"] = target
    return {"call": active_call}


@app.post("/api/call/hold")
def api_hold():
    if active_call["phase"] != "active" or not modem.is_open():
        raise HTTPException(409, "当前未接通")
    if not core.has_ok(modem.send_at("AT+CHLD=2", 1.5)):
        raise HTTPException(502, "保持未获确认")
    active_call["held"] = not active_call["held"]
    return {"call": active_call}


@app.post("/api/call/dtmf")
def api_dtmf(req: DtmfReq):
    if active_call["phase"] != "active" or not modem.is_open():
        raise HTTPException(409, "当前未接通")
    ch = req.digit[:1]
    if ch not in "0123456789*#":
        raise HTTPException(400, "无效按键")
    if not core.has_ok(modem.send_at(f'AT+VTS="{ch}"', 1.5)):
        raise HTTPException(502, "DTMF 未获确认")
    return {"ok": True}


@app.get("/api/calls")
def api_list_calls():
    return {"calls": db.list_calls()}


@app.post("/api/calls/delete")
def api_delete_calls(req: IdsReq):
    db.delete_calls(req.ids)
    return {"ok": True}


@app.get("/api/blacklist")
def api_list_bl():
    return {"blacklist": db.list_blacklist()}


@app.post("/api/blacklist")
def api_add_bl(req: BlacklistReq):
    if not req.pattern.strip():
        raise HTTPException(400, "请输入号码或前缀")
    db.add_blacklist(req.pattern, req.label, req.block_calls, req.block_sms)
    return {"blacklist": db.list_blacklist()}


@app.delete("/api/blacklist/{bid}")
def api_del_bl(bid: int):
    db.delete_blacklist(bid)
    return {"blacklist": db.list_blacklist()}


@app.get("/api/settings")
def api_get_settings():
    return {"settings": db.get_settings()}


@app.post("/api/settings")
def api_set_setting(req: SettingReq):
    if req.key not in db.DEFAULT_SETTINGS:
        raise HTTPException(400, "未知设置项")
    return {"settings": db.set_setting(req.key, req.value)}


@app.get("/api/logs")
def api_logs():
    return {"logs": logs}


@app.delete("/api/logs")
def api_clear_logs():
    logs.clear()
    return {"ok": True}


@app.get("/api/export")
def api_export():
    payload = json.dumps(db.export_backup(), ensure_ascii=False, indent=2).encode("utf-8")
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="dji-4g-backup.json"'},
    )


if UI_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="static")


@app.get("/")
def serve_index():
    return FileResponse(UI_DIR / "index.html")
