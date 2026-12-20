"""Boîte d'envoi de KIRA : ce qu'elle a à te dire, lu à voix haute ou en notification par le programme « astral » du PC.

Trois niveaux : ``urgent`` (tout de suite), ``useful`` (quand tu es disponible), ``later`` (à garder pour plus tard,
jamais dit à voix haute). Un même titre n'est pas répété dans les 24 h.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .db import get_db, now_iso

LEVELS = ("urgent", "useful", "later")
MAX_TITLE, MAX_BODY = 160, 1500


def add(title: str, body: str = "", level: str = "useful", source: str = "") -> int | None:
    """Ajoute un message ; renvoie son numéro, ou None si le même titre existe déjà depuis moins de 24 h."""
    title = " ".join((title or "").split())[:MAX_TITLE]
    if not title:
        raise ValueError("Le message est vide.")
    if level not in LEVELS:
        level = "useful"
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    if get_db().q1("SELECT id FROM outbox WHERE title = ? AND ts > ?", [title, since]):
        return None
    return get_db().insert("outbox", {"ts": now_iso(), "level": level, "title": title, "body": (body or "")[:MAX_BODY],
                                      "source": source[:40], "status": "new"})


def claim(consumer: str = "pc", limit: int = 5, levels: tuple[str, ...] | None = None, max_age_hours: int = 48) -> list[dict]:
    """Messages que ce destinataire (« pc », « device:3 »...) n'a pas encore reçus : les plus urgents d'abord.

    Chaque destinataire reçoit chaque message une seule fois ; plusieurs appareils peuvent donc recevoir le même message.
    Un message de plus de ``max_age_hours`` n'est plus annoncé (il serait périmé).
    """
    since = (datetime.now(timezone.utc) - timedelta(hours=max_age_hours)).isoformat(timespec="seconds")
    marker = f"|{consumer}|"
    sql = "SELECT * FROM outbox WHERE status != 'dismissed' AND ts > ? AND seen_by NOT LIKE ?"
    args: list = [since, f"%{marker}%"]
    if levels:
        sql += f" AND level IN ({','.join('?' for _ in levels)})"
        args += list(levels)
    sql += " ORDER BY CASE level WHEN 'urgent' THEN 0 WHEN 'useful' THEN 1 ELSE 2 END, id LIMIT ?"
    rows = get_db().q(sql, args + [max(1, min(20, limit))])
    for r in rows:
        get_db().update("outbox", r["id"], {"status": "delivered", "seen_by": (r["seen_by"] or "") + marker})
    return rows


def recent(limit: int = 30) -> list[dict]:
    return get_db().q("SELECT * FROM outbox ORDER BY id DESC LIMIT ?", [max(1, min(200, limit))])


def dismiss(message_id: int) -> bool:
    row = get_db().q1("SELECT id FROM outbox WHERE id = ?", [message_id])
    if row:
        get_db().update("outbox", message_id, {"status": "dismissed"})
    return bool(row)


def count_new() -> int:
    row = get_db().q1("SELECT COUNT(*) AS n FROM outbox WHERE status = 'new'")
    return int(row["n"]) if row else 0
