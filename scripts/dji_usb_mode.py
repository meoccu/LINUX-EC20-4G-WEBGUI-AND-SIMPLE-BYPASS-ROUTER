#!/usr/bin/env python3
"""Inspect or switch USB networking mode for DJI 4G modules (2ca3:4006 / QDC507).

Usage:
  python3 scripts/dji_usb_mode.py status
  python3 scripts/dji_usb_mode.py rndis   # mode 1 (USB network)
  python3 scripts/dji_usb_mode.py ecm     # mode 2 (CDC-ECM)
  python3 scripts/dji_usb_mode.py ncm     # mode 3 (CDC-NCM)
  python3 scripts/dji_usb_mode.py mbim    # mode 4 (MBIM)
  python3 scripts/dji_usb_mode.py dji     # mode 0 (SMS / AT private mode)
  python3 scripts/dji_usb_mode.py at "ATI"
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend import modems as mm  # noqa: E402
from backend.telemetry import HostTelemetry  # noqa: E402


def _open_dji():
    from scripts.modem_bridge import ModemTransport

    scan = HostTelemetry().scan_usb_modems()
    dji_list = [m for m in scan if m["vendor_type"] == "dji"]
    if not dji_list:
        print("未检测到 DJI 4G 模块 (2ca3:4006 / QDC507)", file=sys.stderr)
        sys.exit(1)
    tr = ModemTransport(dji_list[0])
    if not tr.open():
        print("找到 DJI 4G 模块，但无法打开串口或 pyusb 接口（检查 udev 权限/依赖）", file=sys.stderr)
        sys.exit(1)
    return tr


def main() -> None:
    ap = argparse.ArgumentParser(description="DJI 4G 模块 USB 模式与 AT 工具")
    ap.add_argument("action", choices=["status", "dji", "rndis", "ecm", "ncm", "mbim", "at"])
    ap.add_argument("cmd", nargs="*", help="AT command when action=at")
    args = ap.parse_args()

    tr = _open_dji()
    try:
        if args.action == "status":
            resp = tr.send_at('AT+QCFG="usbnet"', 2.0)
            code = mm.parse_usbnet_mode(resp)
            print(f"设备: {tr.info.get('vid_pid')} ({tr.info.get('transport')})")
            print(f"当前模式: {mm.usbnet_label('dji', code)} [raw: {resp.replace(chr(10), ' ')}]")
        elif args.action == "at":
            if not args.cmd:
                print("请提供 AT 指令", file=sys.stderr)
                sys.exit(1)
            print(tr.send_at(" ".join(args.cmd), 2.5))
        else:
            code = mm.usbnet_code("dji", args.action)
            resp = tr.send_at(f'AT+QCFG="usbnet",{code}', 3.0)
            print(resp)
            if mm.has_at_ok(resp):
                print(f"已切换为 {mm.usbnet_label('dji', code)}，模块将在数秒内重启 USB 枚举。")
                time.sleep(0.2)
            else:
                sys.exit(1)
    finally:
        tr.close()


if __name__ == "__main__":
    main()
