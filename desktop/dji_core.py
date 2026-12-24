"""Pure Python DJI 4G protocol constants, strict identity filter, USB mode maps, and AT parsers."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

DJI_VID = 0x2CA3
DJI_PID = 0x4006
SWITCHED_VID = 0x2C7C
SWITCHED_PID = 0x0125

_DJI_MARKERS = ("qdc507", "dji", "baiwang", "eg25-g", "eg25g")
_REJECTED_MARKERS = ("ec20", "ec25", "ec21")

USBNET_MODES: List[Dict[str, Any]] = [
    {"code": 0, "key": "dji", "title": "短信 / AT 模式 (0)", "summary": "默认私有描述符，适合短信、信号查询与 AT 控制"},
    {"code": 1, "key": "rndis", "title": "RNDIS USB 网卡 (1)", "summary": "Windows / Linux / Android 通用远程 NDIS 网卡"},
    {"code": 2, "key": "ecm", "title": "CDC-ECM (2)", "summary": "以太网控制模型"},
    {"code": 3, "key": "ncm", "title": "CDC-NCM (3)", "summary": "网络控制模型（较新内核）"},
    {"code": 4, "key": "mbim", "title": "MBIM (4)", "summary": "移动宽带接口模型（实验性）"},
]

OTP_RADAR_TTL_SECONDS = 30


def is_allowed_dji_device(
    vendor_id: int,
    product_id: int,
    product_name: str = "",
    model: str = "",
    firmware: str = "",
) -> bool:
    """Accept only DJI 4G modules; explicitly reject plain Quectel EC20/EC25/EC21."""
    text = f"{product_name} {model} {firmware}".lower()
    if any(m in text for m in _REJECTED_MARKERS):
        return False
    if vendor_id == DJI_VID:
        return True
    if vendor_id == SWITCHED_VID and product_id == SWITCHED_PID:
        return any(m in text for m in _DJI_MARKERS)
    return False


def usbnet_mode_info(code: Optional[int]) -> Optional[Dict[str, Any]]:
    if code is None:
        return None
    return next((m for m in USBNET_MODES if m["code"] == code), None)


def has_ok(resp: str) -> bool:
    return any(ln.strip().upper() == "OK" for ln in (resp or "").splitlines())


def has_error(resp: str) -> bool:
    return "ERROR" in (resp or "").upper()


def parse_model_firmware(ati: str, cgmr: str = "") -> Tuple[str, str]:
    model = ""
    fw = ""
    for raw in (ati or "").splitlines():
        ln = raw.strip()
        if not ln or ln.upper() in ("OK", "ATI") or ln.upper().startswith("AT"):
            continue
        if ln.lower().startswith("revision:"):
            fw = ln.split(":", 1)[1].strip()
        elif not model and ln.lower() not in ("quectel", "fibocom", "zte"):
            model = ln
    if not fw and cgmr:
        for raw in cgmr.splitlines():
            ln = raw.strip()
            if ln and ln.upper() not in ("OK", "AT+CGMR") and not ln.upper().startswith("AT"):
                fw = ln
                break
    return model, fw


def parse_csq(resp: str) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    m = re.search(r"\+CSQ:\s*(\d+)\s*,\s*(\d+)", resp or "")
    if not m:
        return None, None, None
    rssi = int(m.group(1))
    if rssi < 0 or rssi > 31:
        return None, None, 0
    dbm = -113 + 2 * rssi
    bars = 4 if rssi >= 20 else 3 if rssi >= 14 else 2 if rssi >= 8 else 1 if rssi > 0 else 0
    return rssi, dbm, bars


def parse_servingcell(resp: str) -> Dict[str, Any]:
    m = re.search(r'\+QENG:\s*"servingcell"[^\r\n]*', resp or "")
    if not m:
        return {}
    parts = [p.strip().strip('"') for p in m.group(0).split(",")]
    if len(parts) < 17 or parts[2].upper() != "LTE":
        return {}
    out: Dict[str, Any] = {
        "band": f"LTE B{parts[9]}" if parts[9] else "",
        "cell_id": parts[6],
    }
    try:
        out["rsrp"] = int(parts[13])
    except ValueError:
        pass
    try:
        out["sinr"] = int(parts[16])
    except ValueError:
        pass
    return out


def parse_qnwinfo_band(resp: str) -> str:
    m = re.search(r'\+QNWINFO:\s*"[^"]*"\s*,\s*"[^"]*"\s*,\s*"([^"]*)"\s*,\s*\d+', resp or "")
    return m.group(1) if m else ""


def parse_usbnet_mode(resp: str) -> Optional[int]:
    m = re.search(r'\+QCFG:\s*"usbnet"\s*,\s*(\d+)', resp or "", re.IGNORECASE)
    return int(m.group(1)) if m else None


def parse_cpin_ready(resp: str) -> Optional[bool]:
    up = (resp or "").upper()
    if "+CPIN:" in up:
        return "READY" in up
    if "CME ERROR: 10" in up:
        return False
    return None


def parse_carrier(resp: str) -> str:
    m = re.search(r'\+COPS:\s*\d+\s*,\s*\d+\s*,\s*"([^"]*)"', resp or "")
    if not m:
        return ""
    raw = m.group(1).strip()
    return {
        "46000": "中国移动", "46002": "中国移动", "46004": "中国移动", "46007": "中国移动", "46008": "中国移动",
        "46001": "中国联通", "46006": "中国联通", "46009": "中国联通",
        "46003": "中国电信", "46005": "中国电信", "46011": "中国电信",
        "46015": "中国广电",
    }.get(raw, raw)


def resolve_auto_apn(carrier: str, iccid: str = "") -> str:
    c = (carrier or "").lower()
    if "联通" in carrier or "unicom" in c or iccid.startswith(("898601", "898606", "898609")):
        return "3gnet"
    if "电信" in carrier or "telecom" in c or iccid.startswith(("898603", "898611")):
        return "ctnet"
    if "广电" in carrier or "cbn" in c or iccid.startswith("898615"):
        return "cbnet"
    return "cmnet"


def parse_imei(resp: str) -> str:
    m = re.search(r"\b(\d{15})\b", resp or "")
    return m.group(1) if m else ""


def parse_iccid(resp: str) -> str:
    m = re.search(r"(?:\+QCCID:\s*|\+CCID:\s*|\b)(89\d{16,20})\b", resp or "")
    return m.group(1) if m else ""


def parse_apn(resp: str) -> str:
    m = re.search(r'\+CGDCONT:\s*1\s*,\s*"[^"]*"\s*,\s*"([^"]*)"', resp or "")
    return m.group(1).strip() if m else ""


def parse_clcc(resp: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r'\+CLCC:\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*\d+\s*,\s*\d+(?:\s*,\s*"([^"]*)")?', resp or ""):
        out.append({"index": int(m.group(1)), "dir": int(m.group(2)), "state": int(m.group(3)), "phone": m.group(4) or ""})
    return out


def parse_cmgl_pdu(resp: str) -> List[Dict[str, Any]]:
    out = []
    for m in re.finditer(r"\+CMGL:\s*(\d+)\s*,\s*(\d+)\s*,[^,]*,\s*(\d+)\s*\r?\n([0-9A-Fa-f]+)", resp or ""):
        out.append({"index": int(m.group(1)), "stat": int(m.group(2)), "pdu": m.group(4).strip()})
    return out


def extract_otp(text: str) -> Tuple[Optional[str], Optional[str]]:
    if not text:
        return None, None
    m = re.search(r"(?:验证码|校验码|动态码|确认码|安全码|code|OTP)[^\dA-Za-z]{0,8}(\d{4,8})", text, re.IGNORECASE)
    if not m:
        m = re.search(r"(\d{4,8})[^\d]{0,12}(?:为您的|是您的|验证码|校验码|动态码|有效)", text)
    if not m:
        return None, None
    sm = re.search(r"【([^】]{2,18})】|\[([^\]]{2,18})\]", text)
    sig = (sm.group(1) or sm.group(2)) if sm else "短信验证"
    return m.group(1), sig


def mask_phone(phone: str) -> str:
    return re.sub(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)", r"\1****\2", phone or "")


def mask_id(val: str) -> str:
    return f"{val[:4]}{'*' * (len(val) - 8)}{val[-4:]}" if val and len(val) >= 10 else (val or "")
