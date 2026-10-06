"""Unified config: one flat `.env` file.

No JSON config file, no keyring. Everything is a flat string key read via
os.getenv.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv, set_key

APP_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = APP_DIR / ".env"

# Eski sürümlerin varsayılan olarak .env'e yazdığı, yalnızca 6 haneli kodu yakalayan
# regex; kullanıcı ayarı değil, "tanımsız" sayılır.
_LEGACY_CODE_REGEX = r"(?<!\d)(\d{6})(?!\d)"

# key -> default value (always strings; callers parse ints/bools/JSON as needed)
_DEFAULTS: dict[str, str] = {
    # -- VPN (shared) --
    "VPN_SERVER": "",
    "VPN_USER": "",
    "VPN_PASS": "",
    "MAC_SUDO_PASS": "",
    "TRUSTED_CERT": "",

    # -- VPN (openconnect backend - the only Windows VPN backend) --
    "VPN_SERVERCERT": "",
    "OPENCONNECT_EXE": "",
    "VPNC_SCRIPT": "",
    "OPENFORTIVPN_BIN": "",
    "VPN_EXTRA_ARGS": "",
    "VPN_CONNECT_TIMEOUT_SECONDS": "60",

    # -- Mail / OTP (shared) --
    "IMAP_SERVER": "",
    "IMAP_PORT": "993",
    "IMAP_USER": "",
    "IMAP_PASS": "",
    "MAIL_TIMEOUT": "60",
    "MAIL_FROM_CONTAINS": "",
    "MAIL_SUBJECT_CONTAINS": "",
    "MAIL_CODE_REGEX": "",  # boşsa anahtar kelime yakınındaki MIN..MAX haneli sayı alınır
    "MAIL_CODE_MIN_LEN": "4",
    "MAIL_CODE_MAX_LEN": "8",
    "MAIL_LOOKBACK_SECONDS": "90",
    "MAIL_USE_SSL": "true",
    "MAIL_MAILBOX": "INBOX",
    "MAIL_POLL_SECONDS": "5",
    "MAIL_POLL_TIMEOUT_SECONDS": "120",

    # -- Keep-alive --
    "PING_TARGET": "off",
    "PING_INTERVAL": "15",
    "MAX_PING_FAILS": "3",
    "RECONNECT_DELAY": "15",
}


def load() -> dict:
    """Load the flat config dict from `.env`."""
    load_dotenv(ENV_PATH, override=True)
    cfg = {key: os.getenv(key, default) for key, default in _DEFAULTS.items()}
    if cfg["MAIL_CODE_REGEX"] == _LEGACY_CODE_REGEX:
        cfg["MAIL_CODE_REGEX"] = ""
    return cfg


def save(cfg: dict) -> None:
    """Persist every known key present in `cfg` back to `.env`."""
    if not ENV_PATH.exists():
        ENV_PATH.touch()
    for key in _DEFAULTS:
        if key not in cfg:
            continue
        val = cfg[key]
        if isinstance(val, bool):
            val = "true" if val else "false"
        set_key(str(ENV_PATH), key, "" if val is None else str(val))


# ------------------------------------------------------------- helpers ------
def as_bool(cfg: dict, key: str, default: bool = False) -> bool:
    v = cfg.get(key)
    if v is None or v == "":
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def use_ssl(cfg: dict) -> bool:
    return as_bool(cfg, "MAIL_USE_SSL", True)


def extra_args(cfg: dict) -> list[str]:
    import shlex
    raw = (cfg.get("VPN_EXTRA_ARGS") or "").strip()
    return shlex.split(raw) if raw else []


def split_server(cfg: dict) -> tuple[str, int]:
    """VPN_SERVER is a single 'host:port' string; split it for backends/UI
    that need the parts separately."""
    raw = (cfg.get("VPN_SERVER") or "").strip()
    raw = raw.replace("https://", "").replace("http://", "")
    if ":" in raw:
        host, _, port = raw.partition(":")
        try:
            return host, int(port)
        except ValueError:
            return host, 443
    return raw, 443


def join_server(host: str, port: int) -> str:
    host = (host or "").strip()
    return f"{host}:{port}" if host else ""


def vpn_username(cfg: dict) -> str:
    """VPN username: falls back to the part before '@' in the mail address
    if VPN_USER is not set separately."""
    u = (cfg.get("VPN_USER") or "").strip()
    if u:
        return u
    email = cfg.get("IMAP_USER") or ""
    return email.split("@")[0] if "@" in email else email


def mail_ready(cfg: dict) -> bool:
    return bool(cfg.get("IMAP_SERVER")) and bool(cfg.get("IMAP_USER")) and bool(cfg.get("IMAP_PASS"))


def vpn_ready(cfg: dict) -> bool:
    """For the openconnect backend: gateway + VPN username/password + mail OTP ready?"""
    host, _ = split_server(cfg)
    if not host:
        return False
    if not (vpn_username(cfg) and cfg.get("VPN_PASS")):
        return False
    return mail_ready(cfg)

