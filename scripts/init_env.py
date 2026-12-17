"""Create private deployment settings once."""
import os
from pathlib import Path
import secrets

path = Path(__file__).resolve().parents[1] / ".env"
try:
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
except FileExistsError:
    raise SystemExit(".env exists, unchanged")
with os.fdopen(fd, "w", encoding="ascii") as file:
    file.write(f"ADMIN_PASSWORD={secrets.token_hex(16)}\nDEVICE_TOKEN={secrets.token_hex(32)}\n")
