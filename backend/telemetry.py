"""Host observations only. Radio measurements come from the device bridge."""
from pathlib import Path
import time

class HostTelemetry:
    def __init__(self):
        self.started = time.monotonic()

    def scan_usb_modems(self, slots=None):
        ports = []
        for port in sorted(Path("/dev").glob("ttyUSB*")):
            usb = Path("/sys/class/tty", port.name, "device").resolve()
            try:
                interface = next(p for p in usb.parents if (p/"bInterfaceNumber").exists())
                if (interface/"bInterfaceNumber").read_text().strip() != "02":
                    continue
                if (interface.parent/"idVendor").read_text().strip().lower() != "2c7c":
                    continue
            except (OSError, StopIteration):
                continue
            ports.append(dict(id=len(ports)+1, port=str(port), status="standby",
                              net_iface="—", audio_dev="—", is_real=True))
        return ports

    def sample_telemetry(self, settings, hardware_connected, slots=None):
        active = settings.get("active_sim_slot", 1)
        carrier = next((s.get("carrier") for s in slots or [] if s["slot_id"] == active), None)
        info = dict(source="host", mode="hardware" if hardware_connected else "standby",
                    online=hardware_connected, active_sim_slot=active,
                    carrier=(carrier or "—") if hardware_connected else "等待接入 EC20",
                    radio_enabled=settings.get("radio_enabled", True),
                    data_enabled=settings.get("data_enabled", True),
                    modems=self.scan_usb_modems(slots), online_modems=None if hardware_connected else 0,
                    uptime_sec=int(time.monotonic()-self.started), rsrp_history=[],
                    csq=None, rsrp=None, sinr=None, band=None, volte=None, bars=None)
        try:
            for p in sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp")):
                info["host_temp_c"] = round(int(p.read_text())/1000, 1)
                break
            mem = {x.split(":")[0]:int(x.split()[1]) for x in Path("/proc/meminfo").read_text().splitlines()}
            info["mem_total_gb"] = round(mem["MemTotal"]/1048576, 2)
            info["mem_used_gb"] = round((mem["MemTotal"]-mem["MemAvailable"])/1048576, 2)
        except (OSError, KeyError, ValueError, IndexError):
            pass
        return info
