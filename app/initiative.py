"""Initiative de KIRA : elle regarde ce qui s'est passé et te propose des choses, sans attendre que tu demandes.

Coût maîtrisé : tout ce qui peut se faire sans IA se fait sans IA (rappels, comptages). Un seul petit appel au modèle
n'a lieu que si des problèmes se répètent, et il est compté dans le budget « autonomie ». Seuls des comptages sont
envoyés au fournisseur, jamais le contenu de tes conversations. Rien n'est appliqué : KIRA ajoute des messages à sa
boîte d'envoi et, au plus une fois par semaine, prépare une proposition de code que tu relis et approuves toi-même.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import audit, config, outbox, veille
from .db import get_db, jload
from .llm import BudgetExceeded, LLMUnavailable, get_router

log = logging.getLogger("kira.initiative")

TOOL_ERRORS_THRESHOLD = 3
LLM_ERRORS_THRESHOLD = 5
NEGATIVE_FEEDBACK_THRESHOLD = 3
VEILLE_BACKLOG = 5
MAX_IDEAS = 3

SYSTEM = (
    "Tu es KIRA, l'assistante personnelle de {owner}. Tu analyses des COMPTAGES sur ton propre fonctionnement des "
    "derniers jours (jamais le contenu de ses conversations). Propose au plus {n} améliorations concrètes et utiles de "
    "toi-même. Réponds uniquement par un tableau JSON : "
    '[{{"title": "phrase courte", "why": "ce qui le justifie dans les chiffres", "kind": "bug|outil|memoire|autre"}}]. '
    "Si rien ne justifie une amélioration, réponds []. N'invente aucun chiffre qui n'est pas dans les données."
)


def _since(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def gather_signals() -> dict:
    """Comptages sur le fonctionnement de KIRA, sans aucun appel à une IA et sans contenu privé."""
    db = get_db()
    tool_errors, llm_errors = Counter(), Counter()
    for row in db.q("SELECT action, details FROM audit WHERE action IN ('tool_error', 'llm_error') AND ts > ?", [_since(7)]):
        details = jload(row["details"], {})
        if row["action"] == "tool_error":
            tool_errors[str(details.get("tool", "?"))] += 1
        else:
            llm_errors[str(details.get("provider", "?"))] += 1
    negative = db.q1("SELECT COUNT(*) AS n FROM messages WHERE feedback = -1 AND created_at > ?", [_since(7)])
    drafts = db.q("SELECT id, title FROM proposals WHERE status = 'draft' AND tests_ok = 1 ORDER BY id DESC LIMIT 3")
    return {
        "tool_errors": dict(tool_errors),
        "llm_errors": dict(llm_errors),
        "negative_feedback": int(negative["n"]) if negative else 0,
        "veille_pending": veille.counts().get("pending", 0),
        "proposals_waiting": [{"id": d["id"], "title": d["title"]} for d in drafts],
    }


def has_problem(signals: dict) -> bool:
    return (any(n >= TOOL_ERRORS_THRESHOLD for n in signals["tool_errors"].values())
            or sum(signals["llm_errors"].values()) >= LLM_ERRORS_THRESHOLD
            or signals["negative_feedback"] >= NEGATIVE_FEEDBACK_THRESHOLD)


def reminders(signals: dict) -> int:
    """Rappels sans IA : ce qui attend une décision de Brice."""
    added = 0
    for p in signals["proposals_waiting"]:
        if outbox.add(f"Une proposition de code attend ton avis : {p['title']}", "Elle a passé les tests. Ouvre Évolution pour la relire.",
                      "useful", "initiative"):
            added += 1
    if signals["veille_pending"] >= VEILLE_BACKLOG:
        if outbox.add(f"{signals['veille_pending']} articles de veille attendent ta validation", "", "later", "initiative"):
            added += 1
    return added


def parse_ideas(text: str) -> list[dict]:
    match = re.search(r"\[.*\]", text or "", re.S)
    if not match:
        return []
    try:
        raw = json.loads(match.group(0))
    except ValueError:
        return []
    ideas = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and isinstance(item.get("title"), str) and item["title"].strip():
            ideas.append({"title": item["title"].strip()[:140], "why": str(item.get("why", ""))[:400],
                          "kind": str(item.get("kind", "autre"))[:20]})
    return ideas[:MAX_IDEAS]


def think(signals: dict) -> list[dict]:
    """Un seul petit appel au modèle, uniquement quand un problème se répète."""
    system = SYSTEM.format(owner=config.settings.owner_name, n=MAX_IDEAS)
    res = get_router().complete([system], [{"role": "user", "content": json.dumps(signals, ensure_ascii=False)}],
                                None, tier="fast", max_tokens=700, purpose="initiative")
    return parse_ideas(res.text)


def _code_proposal_due() -> bool:
    days = config.settings.initiative_code_every_days
    if days <= 0:
        return False
    last = get_db().kv_get("initiative_last_code")
    return not last or last < _since(days)


def prepare_code_proposal(ideas: list[dict], signals: dict) -> dict | None:
    """Au plus une proposition de code par période, jamais appliquée : Brice la relit et l'approuve."""
    if not ideas or not _code_proposal_due():
        return None
    from . import evolution
    goal = "Corriger ou améliorer : " + ideas[0]["title"] + (f" (raison : {ideas[0]['why']})" if ideas[0]["why"] else "")
    get_db().kv_set("initiative_last_code", datetime.now(timezone.utc).isoformat())  # même en cas d'échec : pas de boucle de dépense
    try:
        result = evolution.propose(goal, trigger="initiative")
    except (evolution.EvolutionError, BudgetExceeded, LLMUnavailable) as exc:
        audit.log("initiative_code_skipped", {"reason": str(exc)[:200]})
        return None
    title = result.get("title") or ideas[0]["title"]
    outbox.add(f"J'ai préparé une proposition de code : {title}", "Relis-la dans Évolution avant de l'approuver.", "useful", "initiative")
    return result


def run() -> dict:
    """Tâche nocturne. Ne lève jamais : l'initiative ne doit pas faire échouer la veille du jour."""
    summary: dict = {"reminders": 0, "ideas": 0, "code_proposal": False}
    try:
        signals = gather_signals()
        summary["reminders"] = reminders(signals)
        if not has_problem(signals):
            summary["skipped"] = "rien de notable : aucun appel à l'IA"
            return summary
        ideas = think(signals)
        summary["ideas"] = len(ideas)
        get_db().kv_set("initiative_ideas", json.dumps(ideas, ensure_ascii=False))
        for idea in ideas:
            outbox.add(f"Idée d'amélioration : {idea['title']}", idea["why"], "later", "initiative")
        summary["code_proposal"] = prepare_code_proposal(ideas, signals) is not None
    except (BudgetExceeded, LLMUnavailable) as exc:
        summary["skipped"] = "pause : " + str(exc)[:160]
    except Exception as exc:  # noqa: BLE001
        log.exception("initiative")
        audit.log("initiative_error", {"error": f"{type(exc).__name__}: {exc}"[:300]})
        summary["error"] = type(exc).__name__
    audit.log("initiative", summary)
    return summary


def ideas() -> list[dict]:
    return jload(get_db().kv_get("initiative_ideas", "[]"), [])
