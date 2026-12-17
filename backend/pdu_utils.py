"""SMS OTP extraction, phone number masking, and helper utilities."""
from __future__ import annotations

import re
from typing import Optional

OTP_PATTERNS = [
    re.compile(r"(?:验证码|校验码|动态码|确认码|安全码|code|OTP)[^\dA-Za-z]{0,8}(\d{4,8})", re.IGNORECASE),
    re.compile(r"(\d{4,8})[^\d]{0,12}(?:为您的|是您的|验证码|校验码|动态码|有效)"),
]

SIGNATURE_PATTERN = re.compile(r"【([^】]{2,18})】|\[([^\]]{2,18})\]")


def extract_otp(text: str) -> tuple[Optional[str], Optional[str]]:
    """Return (code, source_name) if text looks like an OTP SMS."""
    if not text:
        return None, None
    code = None
    for pat in OTP_PATTERNS:
        m = pat.search(text)
        if m:
            code = m.group(1)
            break
    if not code:
        return None, None

    sig = None
    sm = SIGNATURE_PATTERN.search(text)
    if sm:
        sig = sm.group(1) or sm.group(2)
    return code, sig or "短信验证"


def mask_sensitive(text: str) -> str:
    """Mask phone numbers and IMEI for privacy screenshot mode."""
    if not text:
        return text
    # Mask 11-digit Chinese mobile numbers
    text = re.sub(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)", r"\1****\2", text)
    # Mask 15-digit IMEI
    text = re.sub(r"(?<!\d)(\d{4})\d{7}(\d{4})(?!\d)", r"\1*******\2", text)
    return text


def guess_location(number: str) -> str:
    """Lightweight prefix-based carrier/region hint."""
    clean = re.sub(r"^\+?86", "", number.strip())
    if clean in ("10086", "1008611"):
        return "中国移动客服"
    if clean in ("10010", "10011"):
        return "中国联通客服"
    if clean in ("10000", "10001"):
        return "中国电信客服"
    if clean.startswith("955"):
        return "银行 / 金融服务"
    if clean.startswith("106"):
        return "服务通知端口"
    if clean.startswith(("138", "139", "137", "158", "159", "188", "198")):
        return "中国移动 · 归属本地"
    if clean.startswith(("130", "131", "132", "155", "156", "186", "176")):
        return "中国联通 · 归属本地"
    if clean.startswith(("133", "153", "180", "181", "189", "199")):
        return "中国电信 · 归属本地"
    if clean.startswith("010"):
        return "北京固话"
    if clean.startswith("021"):
        return "上海固话"
    if clean.startswith("0755"):
        return "深圳固话"
    return "未知归属地"
