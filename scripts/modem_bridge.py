"""Linux multi-modem hardware bridge daemon for simultaneous Quectel EC20 and DJI 4G USB modules.

Supports:
  - Multiple Quectel EC20 modems (2c7c:0125) over /dev/ttyUSB* (AT interface 02)
  - DJI 4G modules (2ca3:4006, or switched 2c7c:0125 running QDC507/EG25-G firmware)
    over /dev/ttyACM*, /dev/ttyUSB*, or raw pyusb bulk AT endpoint (when locked in usbnet=0)
  - Per-modem telemetry reporting, AT routing with request_id, SMS send/receive,
    and voice call control strictly restricted to voice-capable modems (EC20)
  - Honest esim_result replies (never fabricates ICCIDs)

Usage:
  GATEWAY_URL=ws://127.0.0.1:8000 DEVICE_TOKEN=... python3 scripts/modem_bridge.py
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend import modems as mm  # noqa: E402
from backend.telemetry import HostTelemetry  # noqa: E402

try:
    import serial  # type: ignore
except ImportError:
    serial = None

try:
    import usb.core  # type: ignore
    import usb.util  # type: ignore
except ImportError:
    usb = None

try:
    import websockets  # type: ignore
except ImportError:
    websockets = None


class ModemTransport:
    """Thread-safe AT transport over either serial tty or direct pyusb vendor bulk interface."""

    def __init__(self, info: Dict[str, Any]) -> None:
        self.info = dict(info)
        self.modem_id: str = info["modem_id"]
        self.lock = threading.Lock()
        self._serial = None
        self._usb_dev = None
        self._usb_iface: Optional[int] = None
        self._ep_out: Optional[int] = None
        self._ep_in: Optional[int] = None

    def open(self) -> bool:
        port = str(self.info.get("port") or "")
        if port.startswith("/dev/") and serial is not None:
            try:
                self._serial = serial.Serial(port, 115200, timeout=1.0, write_timeout=1.5)
                try:
                    self._serial.dtr = True
                    self._serial.rts = True
                except Exception:
                    pass
                self.info["transport"] = "tty"
                return True
            except Exception:
                self._serial = None

        if usb is not None and self.info.get("vid_pid"):
            return self._open_pyusb()
        return False

    def _open_pyusb(self) -> bool:
        try:
            vid_s, pid_s = self.info["vid_pid"].split(":", 1)
            vid, pid = int(vid_s, 16), int(pid_s, 16)
            target_bus_path = str(self.info.get("bus_path") or "")

            def _match_device(d) -> bool:
                if d.idVendor != vid or d.idProduct != pid:
                    return False
                if not target_bus_path or "-" not in target_bus_path:
                    return True
                try:
                    ports = getattr(d, "port_numbers", None)
                    if ports:
                        candidate = f"{d.bus}-" + ".".join(str(p) for p in ports)
                        return candidate == target_bus_path
                except Exception:
                    pass
                return True

            dev = usb.core.find(custom_match=_match_device)
            if dev is None:
                dev = usb.core.find(idVendor=vid, idProduct=pid)
            if dev is None:
                return False
            cfg = dev.get_active_configuration()
            # Prefer interface 3 first, then interface 0, then remaining vendor-specific bulk interfaces
            ifaces = sorted(
                (intf for intf in cfg if intf.bInterfaceClass in (0xFF, 0x0A)),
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
                try:
                    dev.write(ep_out.bEndpointAddress, b"AT\r\n", timeout=1000)
                    time.sleep(0.2)
                    resp = bytes(dev.read(ep_in.bEndpointAddress, 256, timeout=1000)).decode("utf-8", "replace")
                    if "OK" in resp.upper():
                        self._usb_dev = dev
                        self._usb_iface = ifnum
                        self._ep_out = ep_out.bEndpointAddress
                        self._ep_in = ep_in.bEndpointAddress
                        self.info["transport"] = "pyusb"
                        self.info["port"] = f"usb://{self.info.get('bus_path') or ifnum}:if{ifnum}"
                        return True
                except Exception:
                    pass
                try:
                    usb.util.release_interface(dev, ifnum)
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def close(self) -> None:
        with self.lock:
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

    def send_at(self, cmd: str, timeout: float = 2.0) -> str:
        with self.lock:
            payload = (cmd.strip() + "\r\n").encode("utf-8")
            if self._serial is not None:
                try:
                    self._serial.reset_input_buffer()
                    self._serial.write(payload)
                    deadline = time.monotonic() + timeout
                    chunks: List[bytes] = []
                    while time.monotonic() < deadline:
                        waiting = self._serial.in_waiting
                        data = self._serial.read(waiting or 1)
                        if data:
                            chunks.append(data)
                            text = b"".join(chunks).decode("utf-8", "replace")
                            if re.search(r"(^|\r|\n)(OK|ERROR|\+CME ERROR:|\+CMS ERROR:)", text, re.IGNORECASE):
                                return text.strip()
                        else:
                            time.sleep(0.03)
                    return b"".join(chunks).decode("utf-8", "replace").strip() or "TIMEOUT"
                except Exception as exc:
                    return f"ERROR: {exc}"

            if self._usb_dev is not None and self._ep_out is not None and self._ep_in is not None:
                try:
                    self._usb_dev.write(self._ep_out, payload, timeout=int(timeout * 1000))
                    deadline = time.monotonic() + timeout
                    chunks = []
                    while time.monotonic() < deadline:
                        try:
                            data = self._usb_dev.read(self._ep_in, 1024, timeout=400)
                            if data:
                                chunks.append(bytes(data))
                                text = b"".join(chunks).decode("utf-8", "replace")
                                if re.search(r"(^|\r|\n)(OK|ERROR|\+CME ERROR:|\+CMS ERROR:)", text, re.IGNORECASE):
                                    return text.strip()
                        except Exception:
                            if chunks:
                                break
                    return b"".join(chunks).decode("utf-8", "replace").strip() or "TIMEOUT"
                except Exception as exc:
                    return f"ERROR: {exc}"

            return "ERROR: TRANSPORT_CLOSED"

    def probe_identity_and_signal(self) -> Dict[str, Any]:
        ati = self.send_at("ATI", 1.5)
        cgmr = self.send_at("AT+CGMR", 1.5) if "ERROR" in ati.upper() else ""
        mf = mm.parse_model_firmware(ati, cgmr)
        if mf["model"]:
            self.info["model"] = mf["model"]
        if mf["firmware"]:
            self.info["firmware"] = mf["firmware"]
        vid, pid = (self.info.get("vid_pid", "").split(":", 1) + [""])[:2]
        vtype = mm.classify_modem(vid=vid, pid=pid, model=self.info.get("model", ""), firmware=self.info.get("firmware", ""))
        self.info["vendor_type"] = vtype
        self.info["vendor_name"] = mm.vendor_display_name(vtype)

        un = mm.parse_usbnet_mode(self.send_at('AT+QCFG="usbnet"', 1.5))
        if un is not None:
            self.info["usbnet_mode"] = un
            self.info["usbnet_label"] = mm.usbnet_label(vtype, un)

        probed: Dict[str, bool] = {"usbnet_switch": un is not None}
        if vtype == "ec20":
            probed["audio_uac"] = mm.has_at_ok(self.send_at("AT+QPCMV?", 1.2))
            probed["voice"] = True
            probed["qdsim"] = mm.has_at_ok(self.send_at("AT+QDSIM?", 1.2))
        else:
            probed["voice"] = False
            probed["audio_uac"] = False
            probed["qdsim"] = False
        self.info["capabilities"] = mm.build_capabilities(vtype, probed)
        self.info["usbnet_modes"] = mm.usbnet_modes_for(vtype)

        cpin = mm.parse_cpin_ready(self.send_at("AT+CPIN?", 1.5))
        csq_info = mm.parse_csq(self.send_at("AT+CSQ", 1.5))
        qnw = mm.parse_qnwinfo(self.send_at("AT+QNWINFO", 1.5))
        eng = mm.parse_servingcell(self.send_at('AT+QENG="servingcell"', 1.8))
        carrier = mm.parse_cops_operator(self.send_at("AT+COPS?", 1.5))
        imei = mm.parse_imei(self.send_at("AT+CGSN", 1.5))
        iccid = mm.parse_iccid(self.send_at("AT+QCCID", 1.5)) if cpin else None
        self.info["status"] = "online"
        return {
            "modem_id": self.modem_id,
            "vendor_type": vtype,
            "vid_pid": self.info.get("vid_pid", ""),
            "model": self.info.get("model", ""),
            "firmware": self.info.get("firmware", ""),
            "port": self.info.get("port", "—"),
            "net_iface": self.info.get("net_iface", "—"),
            "audio_dev": self.info.get("audio_dev", "—"),
            "transport": self.info.get("transport", "tty"),
            "status": "online",
            "usbnet_mode": self.info.get("usbnet_mode"),
            "capabilities": self.info["capabilities"],
            "sim_inserted": cpin,
            "carrier": carrier or ("未插卡" if cpin is False else None),
            "csq": csq_info.get("csq"),
            "bars": csq_info.get("bars"),
            "rsrp": eng.get("rsrp") if eng.get("rsrp") is not None else csq_info.get("rsrp_est"),
            "sinr": eng.get("sinr"),
            "band": eng.get("band") or qnw.get("band"),
            "cell_id": eng.get("cell_id"),
            "imei": imei,
            "iccid": iccid,
        }


class BridgeDaemon:
    def __init__(self, gateway_url: str, token: str) -> None:
        self.gateway_url = gateway_url.rstrip("/")
        self.token = token
        self.host = HostTelemetry()
        self.modems: Dict[str, ModemTransport] = {}
        self.active_modem_id: str = ""

    def scan_and_open(self) -> List[Dict[str, Any]]:
        discovered = self.host.scan_usb_modems()
        seen = set()
        for info in discovered:
            mid = info["modem_id"]
            seen.add(mid)
            if mid not in self.modems:
                tr = ModemTransport(info)
                if tr.open():
                    self.modems[mid] = tr
        for dead_id in [k for k in self.modems if k not in seen]:
            self.modems.pop(dead_id).close()

        inventory: List[Dict[str, Any]] = []
        for mid, tr in self.modems.items():
            sig = tr.probe_identity_and_signal()
            inventory.append({**tr.info, "signal": sig})
        if not self.active_modem_id and inventory:
            pref = next((m for m in inventory if m["vendor_type"] == "ec20"), inventory[0])
            self.active_modem_id = pref["modem_id"]
        return inventory

    def _pick(self, modem_id: Optional[str] = None) -> Optional[ModemTransport]:
        if modem_id and modem_id in self.modems:
            return self.modems[modem_id]
        if self.active_modem_id in self.modems:
            return self.modems[self.active_modem_id]
        return next(iter(self.modems.values()), None)

    async def handle_message(self, ws, raw_msg: str) -> None:
        data = json.loads(raw_msg)
        mtype = data.get("type")
        req_id = data.get("request_id")
        target_mid = data.get("modem_id")

        if mtype == "modem_rescan":
            inv = await asyncio.to_thread(self.scan_and_open)
            await ws.send(json.dumps({"type": "modem_inventory", "modems": inv}, ensure_ascii=False))
            return

        if mtype == "sim_slot_switch":
            if target_mid and target_mid in self.modems:
                self.active_modem_id = target_mid
            return

        if mtype == "at":
            tr = self._pick(target_mid)
            if tr is None:
                resp = "ERROR: NO_MODEM"
            else:
                resp = await asyncio.to_thread(tr.send_at, str(data.get("cmd", "")), 2.5)
            await ws.send(json.dumps({"type": "at_rx", "line": resp, "request_id": req_id, "modem_id": tr.modem_id if tr else target_mid}, ensure_ascii=False))
            return

        if mtype == "sms_send":
            tr = self._pick(target_mid)
            if tr is None:
                return
            phone = str(data.get("phone", "")).strip()
            content = str(data.get("content", ""))
            def _send_text_sms() -> str:
                tr.send_at("AT+CMGF=1", 1.5)
                tr.send_at('AT+CSCS="GSM"', 1.5)
                with tr.lock:
                    if tr._serial is not None:
                        tr._serial.write(f'AT+CMGS="{phone}"\r'.encode("utf-8"))
                        time.sleep(0.35)
                        tr._serial.write(content.encode("utf-8", errors="ignore") + b"\x1a")
                        time.sleep(1.5)
                        return tr._serial.read(512).decode("utf-8", "replace")
                return "ERROR: SMS_TRANSPORT_UNAVAILABLE"
            await asyncio.to_thread(_send_text_sms)
            return

        if mtype in ("call_dial", "call_answer", "call_hangup"):
            tr = self._pick(target_mid)
            if tr is None:
                return
            if not tr.info.get("capabilities", {}).get("voice", False):
                await ws.send(json.dumps({"type": "call_ended", "phone": data.get("phone", ""), "reason": "voice_unsupported"}, ensure_ascii=False))
                return
            if mtype == "call_dial":
                phone = re.sub(r"[^0-9+*#]", "", str(data.get("phone", "")))
                res = await asyncio.to_thread(tr.send_at, f"ATD{phone};", 3.0)
                if "ERROR" in res.upper():
                    await ws.send(json.dumps({"type": "call_ended", "phone": phone}, ensure_ascii=False))
            elif mtype == "call_answer":
                await asyncio.to_thread(tr.send_at, "ATA", 2.0)
            elif mtype == "call_hangup":
                await asyncio.to_thread(tr.send_at, "ATH", 2.0)
            return

        if mtype in ("esim_lpa_download", "esim_profile_toggle"):
            await ws.send(json.dumps({
                "type": "esim_result",
                "request_id": req_id,
                "ok": False,
                "error": "桥接端尚未配置 lpac eUICC 后端工具",
            }, ensure_ascii=False))
            return

    async def run(self) -> None:
        if websockets is None:
            raise RuntimeError("请先安装依赖: pip install websockets pyserial (可选 pyusb)")
        ws_url = f"{self.gateway_url}/ws/device?token={self.token}"
        while True:
            try:
                async with websockets.connect(ws_url, ping_interval=20, ping_timeout=20) as ws:
                    inv = await asyncio.to_thread(self.scan_and_open)
                    await ws.send(json.dumps({"type": "modem_inventory", "modems": inv}, ensure_ascii=False))

                    async def _poll_loop():
                        while True:
                            for tr in list(self.modems.values()):
                                tele = await asyncio.to_thread(tr.probe_identity_and_signal)
                                await ws.send(json.dumps({"type": "telemetry", **tele}, ensure_ascii=False))
                            await asyncio.sleep(5.0)

                    poll_task = asyncio.create_task(_poll_loop())
                    try:
                        async for message in ws:
                            if isinstance(message, str):
                                await self.handle_message(ws, message)
                    finally:
                        poll_task.cancel()
            except Exception as exc:
                print(f"[bridge] disconnected: {exc}; retrying in 5s", flush=True)
                await asyncio.sleep(5.0)


def main() -> None:
    gateway_url = os.getenv("GATEWAY_URL", "ws://127.0.0.1:8000")
    token = os.getenv("DEVICE_TOKEN", "").strip()
    if not token:
        print("请设置环境变量 DEVICE_TOKEN", file=sys.stderr)
        sys.exit(2)
    daemon = BridgeDaemon(gateway_url, token)
    try:
        asyncio.run(daemon.run())
    except KeyboardInterrupt:
        for tr in daemon.modems.values():
            tr.close()


if __name__ == "__main__":
    main()
