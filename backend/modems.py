"""Multi-vendor cellular modem classification, capabilities, USB mode maps, and AT response parsers."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

QUECTEL_VID = "2c7c"
QUECTEL_EC20_PIDS = {"0125", "0121", "0191", "0195", "0296"}
DJI_VID = "2ca3"
DJI_CELLULAR_PIDS = {"4006"}

# Firmware/product markers identifying DJI-customized cellular hardware even after VID/PID changes
_DJI_MARKERS = ("qdc507", "dji", "baiwang", "eg25-g", "eg25g")
_EC20_MARKERS = ("ec20", "ec25", "ec21")

# Vendor-specific AT+QCFG="usbnet",<mode> mappings
# Note: mode 0 has completely different semantics on EC20 vs DJI customized firmware!
USBNET_MODES: Dict[str, List[Dict[str, Any]]] = {
    "ec20": [
        {"code": 0, "key": "qmi", "label": "QMI (高吞吐)"},
        {"code": 1, "key": "ecm", "label": "ECM (Linux 免驱)"},
        {"code": 2, "key": "mbim", "label": "MBIM"},
        {"code": 3, "key": "rndis", "label": "RNDIS"},
    ],
    "dji": [
        {"code": 0, "key": "dji", "label": "短信/AT 私有模式 (0)"},
        {"code": 1, "key": "rndis", "label": "USB 网卡模式 (1)"},
        {"code": 2, "key": "ecm", "label": "CDC-ECM (2)"},
        {"code": 3, "key": "ncm", "label": "CDC-NCM (3)"},
        {"code": 4, "key": "mbim", "label": "MBIM (4)"},
    ],
}

# Settings keys that require voice/UAC hardware (unsupported on DJI data-only cellular modules)
VOICE_ONLY_SETTING_KEYS = {
    "volte_enabled",
    "ec20_audio_mode",
    "hw_echo_cancel",
    "wideband_16k",
    "speaker_gain",
    "mic_gain",
    "clir_hide_caller_id",
}

EC20_ONLY_SETTING_KEYS = {
    "ec20_audio_mode",
    "hw_echo_cancel",
    "wideband_16k",
}


def normalize_vid_pid(vid: str = "", pid: str = "") -> str:
    v = (vid or "").strip().lower().removeprefix("0x")
    p = (pid or "").strip().lower().removeprefix("0x")
    if v and p:
        return f"{v.zfill(4)}:{p.zfill(4)}"
    return ""


def classify_modem(
    vid: str = "",
    pid: str = "",
    product: str = "",
    manufacturer: str = "",
    model: str = "",
    firmware: str = "",
) -> str:
    """Return 'dji' or 'ec20' using USB VID/PID and ATI/CGMR/descriptor strings."""
    v = (vid or "").strip().lower().removeprefix("0x")
    text = " ".join(x for x in (product, manufacturer, model, firmware) if x).lower()

    if v == DJI_VID:
        return "dji"
    if any(m in text for m in _DJI_MARKERS):
        return "dji"
    if any(m in text for m in _EC20_MARKERS):
        return "ec20"
    if v == QUECTEL_VID:
        return "ec20"
    return "ec20"


def vendor_display_name(vendor_type: str) -> str:
    return "DJI 4G" if vendor_type == "dji" else "EC20"


def build_capabilities(vendor_type: str, probed: Optional[Dict[str, Any]] = None) -> Dict[str, bool]:
    """Compute strict per-modem hardware capability flags."""
    if vendor_type == "dji":
        caps = {
            "voice": False,
            "sms": True,
            "data": True,
            "audio_uac": False,
            "esim_apdu": True,
            "esim_native": False,
            "usbnet_switch": True,
            "qdsim": False,
            "signal": True,
        }
    else:
        caps = {
            "voice": True,
            "sms": True,
            "data": True,
            "audio_uac": True,
            "esim_apdu": True,
            "esim_native": False,
            "usbnet_switch": True,
            "qdsim": True,
            "signal": True,
        }
    if probed:
        for k, v in probed.items():
            if k in caps and isinstance(v, bool):
                # Never falsely promote DJI voice/UAC hardware
                if vendor_type == "dji" and k in ("voice", "audio_uac", "qdsim"):
                    caps[k] = False
                else:
                    caps[k] = v
    return caps


def usbnet_modes_for(vendor_type: str) -> List[Dict[str, Any]]:
    vt = "dji" if vendor_type == "dji" else "ec20"
    return [dict(item) for item in USBNET_MODES[vt]]


def usbnet_code(vendor_type: str, mode_or_key: Any) -> Optional[int]:
    """Resolve either an integer mode code or symbolic key ('qmi','ecm','rndis','dji','ncm','mbim')."""
    modes = USBNET_MODES["dji" if vendor_type == "dji" else "ec20"]
    valid_codes = {m["code"] for m in modes}
    if isinstance(mode_or_key, bool):
        return None
    if isinstance(mode_or_key, int):
        return mode_or_key if mode_or_key in valid_codes else None
    s = str(mode_or_key).strip().lower()
    if s.isdigit():
        num = int(s)
        return num if num in valid_codes else None
    for m in modes:
        if m["key"] == s:
            return m["code"]
    return None


def usbnet_label(vendor_type: str, code: Optional[int]) -> str:
    if code is None:
        return "—"
    for m in USBNET_MODES["dji" if vendor_type == "dji" else "ec20"]:
        if m["code"] == code:
            return m["label"]
    return f"模式 {code}"


def usbnet_key(vendor_type: str, code: Optional[int]) -> Optional[str]:
    if code is None:
        return None
    for m in USBNET_MODES["dji" if vendor_type == "dji" else "ec20"]:
        if m["code"] == code:
            return m["key"]
    return None


# ---------- Real AT response parsers ----------

def has_at_ok(reply: str) -> bool:
    return any(line.strip().upper() == "OK" for line in (reply or "").splitlines())


def parse_csq(resp: str) -> Dict[str, Optional[int]]:
    """Parse +CSQ: <rssi>,<ber> into csq, dbm (approx), and 0-4 signal bars."""
    m = re.search(r"\+CSQ:\s*(\d+)\s*,\s*(\d+)", resp or "")
    if not m:
        return {"csq": None, "rsrp_est": None, "bars": None}
    rssi = int(m.group(1))
    if rssi == 99 or rssi < 0 or rssi > 31:
        return {"csq": None, "rsrp_est": None, "bars": 0}
    dbm = -113 + 2 * rssi
    if rssi >= 20:
        bars = 4
    elif rssi >= 14:
        bars = 3
    elif rssi >= 8:
        bars = 2
    elif rssi > 0:
        bars = 1
    else:
        bars = 0
    return {"csq": rssi, "rsrp_est": dbm, "bars": bars}


def parse_servingcell(resp: str) -> Dict[str, Any]:
    """Parse Quectel AT+QENG=\"servingcell\" LTE metrics."""
    out: Dict[str, Any] = {}
    m = re.search(r'\+QENG:\s*"servingcell"[^\r\n]*', resp or "")
    if not m:
        return out
    parts = [p.strip().strip('"') for p in m.group(0).split(",")]
    # Expected LTE format:
    # +QENG: "servingcell","NOCONN","LTE","FDD",460,00,cellid,pcid,earfcn,band,ulbw,dlbw,tac,rsrp,rsrq,rssi,sinr,...
    if len(parts) >= 17 and parts[2].upper() == "LTE":
        out["network_type"] = "LTE"
        out["duplex"] = parts[3]
        out["cell_id"] = parts[6]
        try:
            out["pci"] = int(parts[7])
        except ValueError:
            pass
        if parts[9]:
            out["band"] = f"LTE BAND {parts[9]}"
        try:
            out["rsrp"] = int(parts[13])
        except ValueError:
            pass
        try:
            out["rsrq"] = int(parts[14])
        except ValueError:
            pass
        try:
            out["sinr"] = int(parts[16])
        except ValueError:
            pass
    return out


def parse_qnwinfo(resp: str) -> Dict[str, Any]:
    m = re.search(r'\+QNWINFO:\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*(\d+)', resp or "")
    if not m:
        return {}
    return {
        "access_tech": m.group(1),
        "plmn": m.group(2),
        "band": m.group(3),
        "channel": int(m.group(4)),
    }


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


def parse_cops_operator(resp: str) -> Optional[str]:
    m = re.search(r'\+COPS:\s*\d+\s*,\s*\d+\s*,\s*"([^"]*)"', resp or "")
    if not m:
        return None
    val = m.group(1).strip()
    plmn_map = {
        "46000": "中国移动",
        "46002": "中国移动",
        "46004": "中国移动",
        "46007": "中国移动",
        "46008": "中国移动",
        "46001": "中国联通",
        "46006": "中国联通",
        "46009": "中国联通",
        "46003": "中国电信",
        "46005": "中国电信",
        "46011": "中国电信",
        "46015": "中国广电",
    }
    return plmn_map.get(val, val or None)


def parse_imei(resp: str) -> Optional[str]:
    m = re.search(r"\b(\d{15})\b", resp or "")
    return m.group(1) if m else None


def parse_iccid(resp: str) -> Optional[str]:
    m = re.search(r"(?:\+QCCID:\s*|\+CCID:\s*|\b)(89\d{16,20})\b", resp or "")
    return m.group(1) if m else None


def parse_model_firmware(ati_resp: str, cgmr_resp: str = "") -> Dict[str, str]:
    lines = [
        ln.strip()
        for ln in (ati_resp or "").splitlines()
        if ln.strip() and ln.strip().upper() not in ("OK", "ATI") and not ln.strip().upper().startswith("AT")
    ]
    model = ""
    firmware = ""
    for ln in lines:
        if ln.lower().startswith("revision:"):
            firmware = ln.split(":", 1)[1].strip()
        elif not model and ln.lower() not in ("quectel", "fibocom", "zte"):
            model = ln
    if not firmware and cgmr_resp:
        cg_lines = [
            ln.strip()
            for ln in cgmr_resp.splitlines()
            if ln.strip() and ln.strip().upper() not in ("OK", "AT+CGMR") and not ln.strip().upper().startswith("AT")
        ]
        if cg_lines:
            firmware = cg_lines[0]
    return {"model": model, "firmware": firmware}


def parse_apn(resp: str) -> Optional[str]:
    m = re.search(r'\+CGDCONT:\s*1\s*,\s*"[^"]*"\s*,\s*"([^"]*)"', resp or "")
    return m.group(1).strip() if m else None
