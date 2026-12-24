"""Host observations only. Auto-detects Quectel EC20 and DJI 4G USB modems concurrently."""
from __future__ import annotations

from pathlib import Path
import time
from typing import Any, Dict, List, Optional

from . import modems as mm


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""


def _find_usb_device_dir(sys_path: Path) -> Optional[Path]:
    """Walk upward from a tty/net/sound sysfs path to locate the parent USB device node."""
    cur = sys_path.resolve()
    for p in (cur, *cur.parents):
        if (p / "idVendor").exists() and (p / "idProduct").exists():
            return p
    return None


def _find_iface_number(sys_path: Path) -> str:
    cur = sys_path.resolve()
    for p in (cur, *cur.parents):
        if (p / "bInterfaceNumber").exists():
            return _read_text(p / "bInterfaceNumber").lower()
    return ""


def _index_usb_net_ifaces() -> Dict[str, str]:
    result: Dict[str, str] = {}
    net_root = Path("/sys/class/net")
    if not net_root.exists():
        return result
    for entry in sorted(net_root.iterdir()):
        dev = entry / "device"
        if not dev.exists():
            continue
        usb_dir = _find_usb_device_dir(dev)
        if usb_dir is None:
            continue
        # Prefer first cellular/usb network interface for each USB device
        if entry.name.startswith(("wwan", "enx", "usb", "eth", "ppp")) or usb_dir.name not in result:
            result.setdefault(usb_dir.name, entry.name)
    return result


def _index_usb_audio_devs() -> Dict[str, str]:
    result: Dict[str, str] = {}
    snd_root = Path("/sys/class/sound")
    if not snd_root.exists():
        return result
    for entry in sorted(snd_root.glob("controlC*")):
        dev = entry / "device"
        if not dev.exists():
            continue
        usb_dir = _find_usb_device_dir(dev)
        if usb_dir is None:
            continue
        card_num = entry.name.removeprefix("controlC")
        result.setdefault(usb_dir.name, f"hw:{card_num},0")
    return result


class HostTelemetry:
    def __init__(self) -> None:
        self.started = time.monotonic()

    def scan_usb_modems(self, slots: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        """Discover all physical EC20 (2c7c:*) and DJI 4G (2ca3:4006 / QDC507) modems on Linux."""
        net_by_usb = _index_usb_net_ifaces()
        audio_by_usb = _index_usb_audio_devs()
        found: Dict[str, Dict[str, Any]] = {}

        # 1. Scan ttyUSB* and ttyACM* interfaces
        tty_root = Path("/sys/class/tty")
        if tty_root.exists():
            for pattern in ("ttyUSB*", "ttyACM*"):
                for port in sorted(Path("/dev").glob(pattern)):
                    sys_dev = tty_root / port.name / "device"
                    if not sys_dev.exists():
                        continue
                    usb_dir = _find_usb_device_dir(sys_dev)
                    if usb_dir is None:
                        continue
                    vid = _read_text(usb_dir / "idVendor").lower()
                    pid = _read_text(usb_dir / "idProduct").lower()
                    if vid not in (mm.QUECTEL_VID, mm.DJI_VID):
                        continue
                    ifnum = _find_iface_number(sys_dev)
                    # Standard Quectel EC20 exposes AT on interface 02; DJI ACM/vendor may vary
                    if vid == mm.QUECTEL_VID and pattern == "ttyUSB*" and ifnum and ifnum != "02":
                        continue
                    product = _read_text(usb_dir / "product")
                    manufacturer = _read_text(usb_dir / "manufacturer")
                    vtype = mm.classify_modem(vid, pid, product=product, manufacturer=manufacturer)
                    bus_key = usb_dir.name
                    if bus_key in found:
                        # Prefer ttyUSB if already recorded as raw USB
                        if not found[bus_key].get("port"):
                            found[bus_key]["port"] = str(port)
                            found[bus_key]["transport"] = "tty"
                        continue
                    caps = mm.build_capabilities(vtype)
                    found[bus_key] = {
                        "id": len(found) + 1,
                        "modem_id": f"usb:{bus_key}",
                        "bus_path": bus_key,
                        "vendor_type": vtype,
                        "vid_pid": mm.normalize_vid_pid(vid, pid),
                        "model": product or ("DJI Cellular" if vtype == "dji" else "Quectel EC20"),
                        "firmware": "",
                        "port": str(port),
                        "net_iface": net_by_usb.get(bus_key, "—"),
                        "audio_dev": audio_by_usb.get(bus_key, "—") if caps["audio_uac"] else "—",
                        "transport": "tty",
                        "status": "standby",
                        "usbnet_mode": None,
                        "capabilities": caps,
                        "usbnet_modes": mm.usbnet_modes_for(vtype),
                        "is_real": True,
                    }

        # 2. Scan raw USB devices so DJI modules in proprietary usbnet=0 mode (without tty) are still detected
        usb_root = Path("/sys/bus/usb/devices")
        if usb_root.exists():
            for usb_dir in sorted(usb_root.iterdir()):
                if ":" in usb_dir.name:
                    continue
                if not (usb_dir / "idVendor").exists():
                    continue
                vid = _read_text(usb_dir / "idVendor").lower()
                pid = _read_text(usb_dir / "idProduct").lower()
                if vid not in (mm.QUECTEL_VID, mm.DJI_VID):
                    continue
                bus_key = usb_dir.name
                if bus_key in found:
                    continue
                product = _read_text(usb_dir / "product")
                manufacturer = _read_text(usb_dir / "manufacturer")
                vtype = mm.classify_modem(vid, pid, product=product, manufacturer=manufacturer)
                caps = mm.build_capabilities(vtype)
                found[bus_key] = {
                    "id": len(found) + 1,
                    "modem_id": f"usb:{bus_key}",
                    "bus_path": bus_key,
                    "vendor_type": vtype,
                    "vid_pid": mm.normalize_vid_pid(vid, pid),
                    "model": product or ("DJI Cellular" if vtype == "dji" else "Quectel EC20"),
                    "firmware": "",
                    "port": f"usb://{bus_key}" if vtype == "dji" else "—",
                    "net_iface": net_by_usb.get(bus_key, "—"),
                    "audio_dev": audio_by_usb.get(bus_key, "—") if caps["audio_uac"] else "—",
                    "transport": "pyusb" if vtype == "dji" else "usb",
                    "status": "standby",
                    "usbnet_mode": 0 if (vtype == "dji" and net_by_usb.get(bus_key) is None) else None,
                    "capabilities": caps,
                    "usbnet_modes": mm.usbnet_modes_for(vtype),
                    "is_real": True,
                }

        modems = list(found.values())
        for idx, item in enumerate(modems, start=1):
            item["id"] = idx
        return modems

    def sample_telemetry(
        self,
        settings: Dict[str, Any],
        hardware_connected: bool,
        slots: Optional[List[Dict[str, Any]]] = None,
        modems_override: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        active = int(settings.get("active_sim_slot", 1) or 1)
        carrier = next((s.get("carrier") for s in slots or [] if s["slot_id"] == active), None)
        modems = modems_override if modems_override is not None else self.scan_usb_modems(slots)
        info: Dict[str, Any] = {
            "source": "host",
            "mode": "hardware" if hardware_connected else "standby",
            "online": hardware_connected,
            "active_sim_slot": active,
            "active_modem_id": settings.get("active_modem_id", ""),
            "carrier": (carrier or "—") if hardware_connected else "等待接入模组",
            "radio_enabled": settings.get("radio_enabled", True),
            "data_enabled": settings.get("data_enabled", True),
            "modems": modems,
            "online_modems": sum(1 for m in modems if m.get("status") == "online") if hardware_connected else 0,
            "uptime_sec": int(time.monotonic() - self.started),
            "rsrp_history": [],
            "csq": None,
            "rsrp": None,
            "sinr": None,
            "band": None,
            "volte": None,
            "bars": None,
        }
        try:
            for p in sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp")):
                info["host_temp_c"] = round(int(p.read_text()) / 1000, 1)
                break
            mem = {x.split(":")[0]: int(x.split()[1]) for x in Path("/proc/meminfo").read_text().splitlines()}
            info["mem_total_gb"] = round(mem["MemTotal"] / 1048576, 2)
            info["mem_used_gb"] = round((mem["MemTotal"] - mem["MemAvailable"]) / 1048576, 2)
        except (OSError, KeyError, ValueError, IndexError):
            pass
        return info
