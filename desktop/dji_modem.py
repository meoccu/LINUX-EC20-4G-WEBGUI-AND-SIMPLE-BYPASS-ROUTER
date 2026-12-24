"""Cross-platform (Windows & Linux) DJI 4G USB/Serial AT manager (strictly rejects EC20)."""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from . import dji_core as core

try:
    import serial  # type: ignore
    import serial.tools.list_ports  # type: ignore
except ImportError:
    serial = None

try:
    import usb.core  # type: ignore
    import usb.util  # type: ignore
except ImportError:
    usb = None


class DjiDesktopModem:
    def __init__(self, on_log: Callable[[str, str], None]) -> None:
        self._on_log = on_log
        self._lock = threading.Lock()
        self._serial = None
        self._usb_dev = None
        self._usb_iface: Optional[int] = None
        self._ep_out: Optional[int] = None
        self._ep_in: Optional[int] = None

        self.state: str = "disconnected"  # disconnected | connected | rejected_non_dji | error
        self.status_text: str = "未检测到 DJI 4G 模块"
        self.transport: str = ""
        self.vid_pid: str = ""
        self.port_info: str = ""
        self.has_usb_audio: bool = False
        self.voice_audio_ready: bool = False

    def is_open(self) -> bool:
        return self._serial is not None or (self._usb_dev is not None and self._ep_out is not None and self._ep_in is not None)

    def close(self) -> None:
        with self._lock:
            if self._serial is not None:
                try:
                    self._serial.close()
                except Exception:
                    pass
                self._serial = None
            if self._usb_dev is not None and self._usb_iface is not None and usb is not None:
                try:
                    usb.util.release_interface(self._usb_dev, self._usb_iface)
                except Exception:
                    pass
            self._usb_dev = None
            self._usb_iface = None
            self._ep_out = None
            self._ep_in = None
            if self.state == "connected":
                self.state = "disconnected"
                self.status_text = "未检测到 DJI 4G 模块"

    def scan_and_connect(self) -> bool:
        if self.is_open():
            if core.has_ok(self.send_at("AT", 1.2)):
                return True
            self.close()

        # 1. Try serial ports (COM* on Windows, /dev/ttyACM* / /dev/ttyUSB* on Linux)
        if serial is not None:
            for p in serial.tools.list_ports.comports():
                vid = p.vid or 0
                pid = p.pid or 0
                if vid not in (core.DJI_VID, core.SWITCHED_VID):
                    continue
                if vid == core.SWITCHED_VID and pid != core.SWITCHED_PID:
                    continue
                try:
                    ser = serial.Serial(p.device, 115200, timeout=1.0, write_timeout=1.5)
                    try:
                        ser.dtr = True
                        ser.rts = True
                    except Exception:
                        pass
                    self._serial = ser
                    if not core.has_ok(self.send_at("AT", 1.0)):
                        self.close()
                        continue
                    ati = self.send_at("ATI", 1.5)
                    model, fw = core.parse_model_firmware(ati)
                    if not core.is_allowed_dji_device(vid, pid, p.description or "", model, fw):
                        self._on_log("WARN", f"已拒绝非 DJI 模组: {p.device} ({vid:04x}:{pid:04x} {model})")
                        self.close()
                        self.state = "rejected_non_dji"
                        self.status_text = f"仅支持 DJI 4G（已拒绝 {model or p.device}）"
                        return False
                    self.vid_pid = f"{vid:04x}:{pid:04x}"
                    self.port_info = p.device
                    self.transport = "serial"
                    self.state = "connected"
                    self.status_text = f"已连接 {model or 'DJI 4G'}"
                    self.has_usb_audio = False
                    self.voice_audio_ready = False
                    self._on_log("INFO", f"已连接 DJI 4G: {p.device} ({self.vid_pid})")
                    return True
                except Exception:
                    self.close()

        # 2. Fallback to direct pyusb bulk AT (handles DJI usbnet=0 with no serial driver)
        if usb is not None:
            for vid, pid in ((core.DJI_VID, core.DJI_PID), (core.SWITCHED_VID, core.SWITCHED_PID)):
                dev = usb.core.find(idVendor=vid, idProduct=pid)
                if dev is None:
                    continue
                try:
                    cfg = dev.get_active_configuration()
                    has_uac = any(i.bInterfaceClass == 0x01 for i in cfg)
                    ifaces = sorted(
                        (i for i in cfg if i.bInterfaceClass in (0xFF, 0x0A)),
                        key=lambda x: (0 if x.bInterfaceNumber == 3 else 1 if x.bInterfaceNumber == 0 else 2, x.bInterfaceNumber),
                    )
                    for intf in ifaces:
                        ep_out = usb.util.find_descriptor(
                            intf,
                            custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT
                            and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK,
                        )
                        ep_in = usb.util.find_descriptor(
                            intf,
                            custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN
                            and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK,
                        )
                        if ep_out is None or ep_in is None:
                            continue
                        ifnum = intf.bInterfaceNumber
                        try:
                            if dev.is_kernel_driver_active(ifnum):
                                dev.detach_kernel_driver(ifnum)
                        except Exception:
                            pass
                        try:
                            usb.util.claim_interface(dev, ifnum)
                        except Exception:
                            continue
                        self._usb_dev = dev
                        self._usb_iface = ifnum
                        self._ep_out = ep_out.bEndpointAddress
                        self._ep_in = ep_in.bEndpointAddress
                        if core.has_ok(self.send_at("AT", 1.2)):
                            ati = self.send_at("ATI", 1.5)
                            model, fw = core.parse_model_firmware(ati)
                            if not core.is_allowed_dji_device(vid, pid, "", model, fw):
                                self.close()
                                self.state = "rejected_non_dji"
                                self.status_text = f"仅支持 DJI 4G（已拒绝 {model or 'EC20'}）"
                                return False
                            self.vid_pid = f"{vid:04x}:{pid:04x}"
                            self.port_info = f"usb:if{ifnum} OUT=0x{self._ep_out:02X} IN=0x{self._ep_in:02X}"
                            self.transport = "pyusb"
                            self.has_usb_audio = has_uac
                            self.voice_audio_ready = has_uac and core.has_ok(self.send_at("AT+QPCMV?", 1.2))
                            self.state = "connected"
                            self.status_text = f"已连接 {model or 'DJI 4G'}"
                            self._on_log("INFO", f"已连接 DJI 4G (pyusb): {self.port_info}")
                            return True
                        self.close()
                except Exception as exc:
                    self._on_log("WARN", f"pyusb 探测异常: {exc}")
                    self.close()

        if self.state != "rejected_non_dji":
            self.state = "disconnected"
            self.status_text = "未检测到 DJI 4G 模块 (2ca3:4006)"
        return False

    def send_at(self, cmd: str, timeout: float = 2.0) -> str:
        with self._lock:
            payload = cmd.encode("utf-8") if cmd.endswith(("\r\n", "\x1a")) else (cmd.strip() + "\r\n").encode("utf-8")
            shown = cmd.strip().replace("\x1a", "<CTRL+Z>")
            if self._serial is not None:
                try:
                    self._serial.reset_input_buffer()
                    self._serial.write(payload)
                    deadline = time.monotonic() + timeout
                    chunks: List[bytes] = []
                    while time.monotonic() < deadline:
                        n = self._serial.in_waiting
                        data = self._serial.read(n or 1)
                        if data:
                            chunks.append(data)
                            text = b"".join(chunks).decode("utf-8", "replace")
                            if core.has_ok(text) or core.has_error(text) or ">" in text:
                                self._on_log("TX", shown)
                                self._on_log("RX", text.strip().replace("\n", " | ")[:220])
                                return text.strip()
                        else:
                            time.sleep(0.03)
                    out = b"".join(chunks).decode("utf-8", "replace").strip()
                    return out or "ERROR: TIMEOUT"
                except Exception as exc:
                    return f"ERROR: {exc}"

            if self._usb_dev is not None and self._ep_out is not None and self._ep_in is not None:
                try:
                    self._usb_dev.write(self._ep_out, payload, timeout=int(timeout * 1000))
                    deadline = time.monotonic() + timeout
                    chunks = []
                    while time.monotonic() < deadline:
                        try:
                            data = self._usb_dev.read(self._ep_in, 1024, timeout=350)
                            if data:
                                chunks.append(bytes(data))
                                text = b"".join(chunks).decode("utf-8", "replace")
                                if core.has_ok(text) or core.has_error(text) or ">" in text:
                                    self._on_log("TX", shown)
                                    self._on_log("RX", text.strip().replace("\n", " | ")[:220])
                                    return text.strip()
                        except Exception:
                            if chunks:
                                break
                    out = b"".join(chunks).decode("utf-8", "replace").strip()
                    return out or "ERROR: TIMEOUT"
                except Exception as exc:
                    return f"ERROR: {exc}"

            return "ERROR: DISCONNECTED"

    def read_telemetry(self) -> Dict[str, Any]:
        if not self.is_open():
            return {
                "connected": False,
                "state": self.state,
                "status_text": self.status_text,
                "transport": "",
                "vid_pid": "",
                "port_info": "",
                "has_usb_audio": False,
                "voice_audio_ready": False,
                "usbnet_modes": core.USBNET_MODES,
            }
        ati = self.send_at("ATI", 1.5)
        model, fw = core.parse_model_firmware(ati, self.send_at("AT+CGMR", 1.5) if core.has_error(ati) else "")
        cpin = core.parse_cpin_ready(self.send_at("AT+CPIN?", 1.5))
        csq, rsrp_est, bars = core.parse_csq(self.send_at("AT+CSQ", 1.5))
        cell = core.parse_servingcell(self.send_at('AT+QENG="servingcell"', 1.8))
        band = cell.get("band") or core.parse_qnwinfo_band(self.send_at("AT+QNWINFO", 1.5))
        carrier = core.parse_carrier(self.send_at("AT+COPS?", 1.5))
        imei = core.parse_imei(self.send_at("AT+CGSN", 1.5))
        iccid = core.parse_iccid(self.send_at("AT+QCCID", 1.5)) if cpin else ""
        apn = core.parse_apn(self.send_at("AT+CGDCONT?", 1.5))
        usb_mode = core.parse_usbnet_mode(self.send_at('AT+QCFG="usbnet"', 1.5))
        cfun = self.send_at("AT+CFUN?", 1.2)
        radio_on = ("+CFUN: 4" not in cfun) and ("+CFUN: 0" not in cfun)
        return {
            "connected": True,
            "state": self.state,
            "status_text": self.status_text,
            "transport": self.transport,
            "vid_pid": self.vid_pid,
            "port_info": self.port_info,
            "model": model or "DJI 4G",
            "firmware": fw,
            "sim_inserted": cpin,
            "carrier": carrier or ("未插卡" if cpin is False else ""),
            "csq": csq,
            "bars": bars,
            "rsrp": cell.get("rsrp") if cell.get("rsrp") is not None else rsrp_est,
            "sinr": cell.get("sinr"),
            "band": band,
            "cell_id": cell.get("cell_id", ""),
            "imei": imei,
            "iccid": iccid,
            "apn": apn,
            "usbnet_mode": usb_mode,
            "usbnet_info": core.usbnet_mode_info(usb_mode),
            "usbnet_modes": core.USBNET_MODES,
            "radio_enabled": radio_on,
            "has_usb_audio": self.has_usb_audio,
            "voice_audio_ready": self.voice_audio_ready,
            "updated_at": int(time.time()),
        }
