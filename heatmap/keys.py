"""Saving a Riot API key to a local .env file, for people running the app on their own computer."""

import os
import re
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values, set_key

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
KEY_PATTERN = re.compile(r"RGAPI-[0-9A-Za-z-]{20,80}")


def is_local(ip: str | None, headers: Mapping[str, str]) -> bool:
    """True only for a direct localhost visit.

    A hosted app must never let a visitor write the server's .env, so anything that looks
    proxied or remote is refused.
    """
    names = {name.lower(): value for name, value in headers.items()}
    if ip is not None or any(n in names for n in ("x-forwarded-for", "x-forwarded-host", "forwarded")):
        return False
    host = re.sub(r":\d+$", "", names.get("host", ""))
    return host in {"localhost", "127.0.0.1", "[::1]"}


def saved_key(path: Path | None = None) -> str:
    path = path or ENV_FILE
    return (dotenv_values(path).get("RIOT_API_KEY") or "") if path.exists() else ""


def save_key(key: str, path: Path | None = None) -> None:
    """Create or update .env, keeping its other settings, readable only by the owner."""
    path, key = path or ENV_FILE, key.strip()
    if not KEY_PATTERN.fullmatch(key):
        raise ValueError("That does not look like a Riot API key. Keys start with RGAPI-.")
    path.touch(mode=0o600)
    set_key(path, "RIOT_API_KEY", key, quote_mode="never")
    path.chmod(0o600)
    os.environ["RIOT_API_KEY"] = key
