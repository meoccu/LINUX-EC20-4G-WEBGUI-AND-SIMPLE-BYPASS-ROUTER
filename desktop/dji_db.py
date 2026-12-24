"""Local SQLite database for DJI 4G Desktop App (Windows & Linux)."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List

from . import dji_core as core


def default_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.getenv("APPDATA", str(Path.home())))
        return base / "DjiCellularDesktop"
    return Path(os.getenv("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "dji-cellular-desktop"


DATA_DIR = Path(os.getenv("DJI_DATA_DIR", str(default_data_dir())))
DB_PATH = DATA_DIR / "dji_desktop.db"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "auto_apn": True,
    "manual_apn": "",
    "theme_mode": "system",  # system | light | dark
    "privacy_mask": False,
    "otp_radar_enabled": True,
    "block_unknown_calls": False,
    "block_overseas_calls": False,
    "auto_clear_modem_sms": False,
}


@contextmanager
def get_conn():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL,
                body TEXT NOT NULL,
                incoming INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                otp_code TEXT,
                otp_source TEXT,
                radar_dismissed INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'submitted'
            );
            CREATE TABLE IF NOT EXISTS calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL,
                direction TEXT NOT NULL,
                duration_sec INTEGER NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS blacklist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pattern TEXT NOT NULL UNIQUE,
                label TEXT NOT NULL DEFAULT '',
                block_calls INTEGER NOT NULL DEFAULT 1,
                block_sms INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, json.dumps(v)))


def get_settings() -> Dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        out = dict(DEFAULT_SETTINGS)
        for r in rows:
            try:
                out[r["key"]] = json.loads(r["value"])
            except Exception:
                out[r["key"]] = r["value"]
        return out


def set_setting(key: str, value: Any) -> Dict[str, Any]:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )
    return get_settings()


def add_sms(phone: str, body: str, incoming: bool, status: str = "submitted") -> Dict[str, Any]:
    ts = int(time.time())
    otp, src = core.extract_otp(body) if incoming else (None, None)
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO sms (phone, body, incoming, created_at, is_read, otp_code, otp_source, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (phone, body, 1 if incoming else 0, ts, 0 if incoming else 1, otp, src, status),
        )
        return {"id": cur.lastrowid, "phone": phone, "body": body, "incoming": incoming, "created_at": ts, "otp_code": otp, "otp_source": src, "status": status}


def list_sms() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM sms ORDER BY created_at DESC LIMIT 500").fetchall()]


def mark_thread_read(phone: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE sms SET is_read = 1 WHERE phone = ?", (phone,))


def dismiss_otp(sms_id: int) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE sms SET radar_dismissed = 1 WHERE id = ?", (sms_id,))


def delete_threads(phones: List[str]) -> None:
    if not phones:
        return
    with get_conn() as conn:
        conn.executemany("DELETE FROM sms WHERE phone = ?", [(p,) for p in phones])


def add_call(phone: str, direction: str, duration_sec: int = 0, note: str = "") -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO calls (phone, direction, duration_sec, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (phone, direction, duration_sec, note, int(time.time())),
        )


def list_calls() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM calls ORDER BY created_at DESC LIMIT 200").fetchall()]


def delete_calls(ids: List[int]) -> None:
    if not ids:
        return
    with get_conn() as conn:
        conn.executemany("DELETE FROM calls WHERE id = ?", [(i,) for i in ids])


def add_blacklist(pattern: str, label: str, block_calls: bool = True, block_sms: bool = True) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO blacklist (pattern, label, block_calls, block_sms) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(pattern) DO UPDATE SET label=excluded.label, block_calls=excluded.block_calls, block_sms=excluded.block_sms",
            (pattern.strip(), label.strip(), 1 if block_calls else 0, 1 if block_sms else 0),
        )


def list_blacklist() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM blacklist ORDER BY id DESC").fetchall()]


def delete_blacklist(bid: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM blacklist WHERE id = ?", (bid,))


def matches_blacklist(phone: str, is_call: bool) -> bool:
    clean = phone.strip()
    for r in list_blacklist():
        if is_call and not r["block_calls"]:
            continue
        if not is_call and not r["block_sms"]:
            continue
        pat = r["pattern"].strip()
        if (pat.endswith("*") and clean.startswith(pat[:-1])) or clean == pat:
            return True
    return False


def export_backup() -> Dict[str, Any]:
    return {
        "exported_at": int(time.time()),
        "settings": get_settings(),
        "blacklist": list_blacklist(),
        "sms": list_sms(),
        "calls": list_calls(),
    }
