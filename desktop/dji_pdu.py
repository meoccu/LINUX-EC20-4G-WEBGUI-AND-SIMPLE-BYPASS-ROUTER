"""GSM 03.40 SMS PDU encoder/decoder (GSM 7-bit, UCS-2 Chinese, and UDH concat)."""
from __future__ import annotations

import time
from typing import Any, Dict, Optional, Tuple

GSM7_DEFAULT = (
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\x1bÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)


def _encode_semi_octets(digits: str) -> str:
    padded = digits + "F" if len(digits) % 2 else digits
    return "".join(padded[i + 1] + padded[i] for i in range(0, len(padded), 2))


def _decode_semi_octets(data: bytes, offset: int, count: int) -> str:
    out = []
    i = offset
    while i < len(data) and len(out) < count:
        b = data[i]
        lo, hi = b & 0x0F, (b >> 4) & 0x0F
        if lo <= 9 and len(out) < count:
            out.append(str(lo))
        if hi <= 9 and len(out) < count:
            out.append(str(hi))
        i += 1
    return "".join(out)


def _pack_gsm7(text: str) -> bytes:
    septets = [GSM7_DEFAULT.index(c) if c in GSM7_DEFAULT else ord("?") for c in text]
    out = bytearray((len(septets) * 7 + 7) // 8)
    bit_pos = 0
    for s in septets:
        bi, bo = bit_pos // 8, bit_pos % 8
        out[bi] |= (s << bo) & 0xFF
        if bo > 1 and bi + 1 < len(out):
            out[bi + 1] |= s >> (8 - bo)
        bit_pos += 7
    return bytes(out)


def _unpack_gsm7(data: bytes, count: int, start_bit: int = 0) -> str:
    chars = []
    bit_pos = start_bit
    for _ in range(count):
        bi, bo = bit_pos // 8, bit_pos % 8
        if bi >= len(data):
            break
        val = data[bi] >> bo
        if bo > 1 and bi + 1 < len(data):
            val |= data[bi + 1] << (8 - bo)
        code = val & 0x7F
        chars.append(GSM7_DEFAULT[code] if code < len(GSM7_DEFAULT) else "?")
        bit_pos += 7
    return "".join(chars)


def encode_submit_pdu(destination: str, message: str) -> Tuple[str, int]:
    clean = destination.strip()
    intl = clean.startswith("+")
    digits = "".join(ch for ch in clean.lstrip("+") if ch.isdigit())
    toa = 0x91 if intl else 0x81
    need_ucs2 = any(ord(ch) > 0x7F for ch in message)
    if need_ucs2:
        dcs = 0x08
        ud = message.encode("utf-16-be")
        udl = len(ud)
    else:
        dcs = 0x00
        ud = _pack_gsm7(message)
        udl = len(message)
    pdu = f"001100{len(digits):02X}{toa:02X}{_encode_semi_octets(digits)}00{dcs:02X}A7{udl:02X}{ud.hex().upper()}"
    return pdu, (len(pdu) // 2) - 1


def decode_deliver_pdu(hex_pdu: str) -> Optional[Dict[str, Any]]:
    try:
        data = bytes.fromhex(hex_pdu.strip())
    except ValueError:
        return None
    if len(data) < 10:
        return None
    idx = 0
    smsc_len = data[idx]
    idx += 1 + smsc_len
    if idx >= len(data):
        return None
    first = data[idx]
    idx += 1
    has_udh = bool(first & 0x40)
    oa_len = data[idx]
    oa_type = data[idx + 1]
    idx += 2
    oa_bytes = (oa_len + 1) // 2
    if idx + oa_bytes + 9 > len(data):
        return None
    if (oa_type & 0x70) == 0x50:
        sender = _unpack_gsm7(data[idx : idx + oa_bytes], (oa_bytes * 8) // 7)
    else:
        digits = _decode_semi_octets(data, idx, oa_len)
        sender = f"+{digits}" if (oa_type & 0x70) == 0x10 else digits
    idx += oa_bytes
    idx += 1  # TP-PID
    dcs = data[idx]
    idx += 8  # DCS + 7-byte SCTS
    udl = data[idx]
    idx += 1
    ud = data[idx:]
    udh_len = 0
    if has_udh and ud:
        udh_len = 1 + ud[0]
    alphabet = (dcs >> 2) & 0x03
    if alphabet == 2:
        body = ud[udh_len:].decode("utf-16-be", errors="replace")
    elif alphabet == 1:
        body = ud[udh_len:].decode("latin1", errors="replace")
    else:
        fill = (7 - ((udh_len * 8) % 7)) % 7 if udh_len else 0
        skip = (udh_len * 8 + fill) // 7 if udh_len else 0
        body = _unpack_gsm7(ud[udh_len:], max(0, udl - skip), fill)
    return {"sender": sender, "body": body, "timestamp": int(time.time())}
