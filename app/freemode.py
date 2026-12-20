"""Mode libre : KIRA agit sans te redemander, même pour supprimer (la corbeille restaure toujours).

Coupé par défaut. Il s'ouvre avec un passe de sécurité que Brice a choisi (stocké haché, jamais en clair), pour une durée
limitée, puis il se referme tout seul. Un interrupteur d'arrêt (``kill``) le coupe et met tous les appareils en pause d'un
geste, sans mot de passe, depuis la machine elle-même. Ce qui reste en mode libre : le contenu lu sur le web ne déclenche
pas à lui seul une action (``devices.decide``), le journal, et la corbeille.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from datetime import datetime, timedelta, timezone

from . import audit
from .db import get_db, now_iso

MIN_PASSPHRASE = 10
MAX_HOURS = 72
_FAILS: list[float] = []  # échecs récents de passe (mémoire du processus)
MAX_FAILS, WINDOW_S = 5, 300


class FreeModeError(ValueError):
    pass


def _hash(passphrase: str, salt: bytes) -> str:
    return hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32).hex()


def configured() -> bool:
    return bool(get_db().kv_get("freemode_hash"))


def set_passphrase(new: str, current: str = "") -> None:
    """Choisit (ou change) le passe. Changer un passe existant demande l'ancien."""
    if len(new or "") < MIN_PASSPHRASE:
        raise FreeModeError(f"Le passe doit faire au moins {MIN_PASSPHRASE} caractères.")
    if configured() and not _check(current):
        raise FreeModeError("Passe actuel incorrect.")
    salt = os.urandom(16)
    get_db().kv_set("freemode_hash", salt.hex() + "$" + _hash(new, salt))
    audit.log("freemode_passphrase_set", {}, actor="owner")


def _check(passphrase: str) -> bool:
    stored = get_db().kv_get("freemode_hash")
    if not stored or "$" not in stored:
        return False
    salt_hex, expected = stored.split("$", 1)
    return hmac.compare_digest(_hash(passphrase or "", bytes.fromhex(salt_hex)), expected)


def _locked() -> bool:
    cutoff = time.time() - WINDOW_S
    _FAILS[:] = [t for t in _FAILS if t > cutoff]
    return len(_FAILS) >= MAX_FAILS


def activate(passphrase: str, hours: float = 24) -> str:
    """Ouvre le mode libre pour ``hours`` heures ; renvoie l'heure de fin (ISO, UTC)."""
    if not configured():
        raise FreeModeError("Choisis d'abord ton passe de sécurité (set-passphrase).")
    if _locked():
        raise FreeModeError("Trop d'essais. Réessaie dans quelques minutes.")
    if not 0 < float(hours) <= MAX_HOURS:
        raise FreeModeError(f"La durée doit être comprise entre 0 et {MAX_HOURS} heures.")
    if not _check(passphrase):
        _FAILS.append(time.time())
        audit.log("freemode_denied", {}, actor="owner")
        raise FreeModeError("Passe incorrect.")
    until = (datetime.now(timezone.utc) + timedelta(hours=float(hours))).isoformat(timespec="seconds")
    get_db().kv_set("freemode_until", until)
    audit.log("freemode_on", {"until": until}, actor="owner")
    return until


def until() -> str:
    return get_db().kv_get("freemode_until")


def active() -> bool:
    value = until()
    if not value:
        return False
    try:
        return datetime.fromisoformat(value) > datetime.now(timezone.utc)
    except ValueError:
        return False


def deactivate(reason: str = "owner") -> None:
    get_db().kv_set("freemode_until", "")
    audit.log("freemode_off", {"reason": reason}, actor="owner")


def kill() -> dict:
    """Interrupteur d'arrêt : ferme le mode libre et met tous les appareils en pause (annule ce qui attendait)."""
    from . import devices
    deactivate("kill")
    devices.set_global_pause(True)
    audit.log("kill_switch", {}, actor="owner")
    return {"free_mode": False, "paused": True}


def status() -> dict:
    return {"configured": configured(), "active": active(), "until": until() if active() else "", "max_hours": MAX_HOURS}
