"""Keeps the tokens that organisations enter. They are encrypted in the database; the key is outside it.

The key is SECRETS_KEYS of the environment, or the file SECRETS_KEY_FILE, which is made when the first token is saved. Whoever has only
the database, or only the key, cannot read a token. A token is never sent back to a browser.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.config import Settings


class CannotRead(RuntimeError):
    """The key is missing, or it is another one than when the token was saved."""


def _keys(s: Settings, make: bool) -> list[bytes]:
    if given := [k.strip().encode() for k in s.secrets_keys.split(",") if k.strip()]:
        return given
    p = Path(s.secrets_key_file)
    if not p.exists() and make:
        try:
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:      # another request was faster
            pass
        else:
            with os.fdopen(fd, "wb") as f:
                f.write(Fernet.generate_key() + b"\n")
    return [k for k in p.read_bytes().split() if k] if p.exists() else []


def _box(s: Settings, make: bool) -> MultiFernet:
    keys = _keys(s, make)
    if not keys:
        raise CannotRead("there is no key")
    try:
        return MultiFernet([Fernet(k) for k in keys])
    except ValueError as e:
        raise CannotRead("SECRETS_KEYS is not a valid key") from e


def lock(s: Settings, owner: str, values: dict[str, str]) -> str | None:
    """`owner` is locked in as well, so a row copied to another organisation does not open there."""
    return _box(s, True).encrypt(json.dumps({"for": owner, "values": values}).encode()).decode() if values else None


def unlock(s: Settings, owner: str, text: str | None) -> dict[str, str]:
    if not text:
        return {}
    try:
        d = json.loads(_box(s, False).decrypt(text.encode()))
    except InvalidToken as e:
        raise CannotRead("the key is not the one the tokens were saved with") from e
    if d.get("for") != owner:
        raise CannotRead("these tokens belong to another organisation")
    return d["values"]
