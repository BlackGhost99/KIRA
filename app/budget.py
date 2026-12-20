"""Plafonds de dépense de KIRA : jetons par jour, part réservée à l'activité autonome, estimation en dollars.

FICHIER PROTÉGÉ : l'évolution ne peut pas le modifier.

Trois protections indépendantes (0 = désactivée) :
- ``DAILY_TOKEN_BUDGET`` : jetons payants par jour, toutes activités confondues ;
- ``AUTONOMY_TOKEN_BUDGET`` : part de ce total que l'activité autonome (veille, mémoire nocturne,
  propositions de code, évaluations) peut consommer. Quand elle est atteinte, l'autonomie s'arrête
  mais la conversation reste disponible ;
- ``DAILY_BUDGET_USD`` : plafond de dépense estimée en dollars.

Les prix sont des ESTIMATIONS par million de jetons (entrée, sortie), modifiables avec ``LLM_PRICES``.
Un modèle sans prix connu n'est pas chiffré : ses jetons sont comptés à part, jamais inventés.
"""
from __future__ import annotations

import json

from . import config
from .db import get_db, now_iso, today

# Activités lancées par KIRA elle-même, par opposition à la conversation avec Brice.
AUTONOMOUS_PURPOSES = ("veille", "consolidation", "evolution", "evaluation", "initiative")

# Prix en dollars par million de jetons : (entrée, sortie), relevés le 18/12/2026 sur la page officielle des prix OpenAI
# (tarif Standard, contexte court). Ils changent : vérifier chez le fournisseur ou les redéfinir avec LLM_PRICES.
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "gpt-6.3-astra": (8.00, 40.00),
    "gpt-6.2-astra": (8.00, 40.00),
    "gpt-6-astra": (10.00, 50.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.1-sol": (2.00, 10.00),
    "gpt-6-sol": (2.00, 10.00),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-5.6-sol": (5.00, 30.00),
    "gpt-5.6-terra": (2.00, 12.00),
    "gpt-5.6-luna": (0.20, 1.20),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    # Images : jetons de texte en entrée 5 $, jetons d'image en sortie 30 $ (les jetons d'image en entrée, 8 $, sont comptés à 5 $ : estimation).
    "gpt-image-2": (5.00, 30.00),
}


def prices() -> dict[str, tuple[float, float]]:
    table = dict(DEFAULT_PRICES)
    raw = config.settings.llm_prices
    if raw:
        try:
            for model, pair in json.loads(raw).items():
                table[str(model)] = (float(pair[0]), float(pair[1]))
        except (ValueError, TypeError, IndexError, AttributeError):
            pass  # réglage illisible : on garde les prix par défaut
    return table


def price_for(model: str) -> tuple[float, float] | None:
    """Prix du modèle : le préfixe connu le plus long gagne (``gpt-4o-mini-2024…`` ne prend pas le prix de ``gpt-4o``)."""
    table = prices()
    best = max((k for k in table if model.startswith(k)), key=len, default=None)
    return table[best] if best else None


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    price = price_for(model)
    if price is None:
        return None
    return (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000


def _marks(purposes) -> str:
    return ",".join("?" for _ in purposes)


def used_today(paid_only: bool = False, purposes=None) -> int:
    sql = "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) AS n FROM llm_usage WHERE day = ?"
    args: list = [today()]
    if paid_only:
        sql += " AND cost_class = 'paid'"
    if purposes:
        sql += f" AND purpose IN ({_marks(purposes)})"
        args += list(purposes)
    row = get_db().q1(sql, args)
    return int(row["n"]) if row else 0


def cost_today() -> tuple[float, int]:
    """(dollars estimés, jetons payants sans prix connu) pour aujourd'hui."""
    rows = get_db().q(
        "SELECT model, SUM(input_tokens) AS i, SUM(output_tokens) AS o FROM llm_usage "
        "WHERE day = ? AND cost_class = 'paid' GROUP BY model", [today()])
    total, unpriced = 0.0, 0
    for r in rows:
        i, o = int(r["i"] or 0), int(r["o"] or 0)
        cost = estimate_cost(r["model"], i, o)
        if cost is None:
            unpriced += i + o
        else:
            total += cost
    return total, unpriced


def check(purpose: str = "chat") -> None:
    from .llm.base import BudgetExceeded  # import tardif : évite un import circulaire

    s = config.settings
    if s.daily_token_budget > 0 and used_today(paid_only=True) >= s.daily_token_budget:
        raise BudgetExceeded(
            f"Plafond quotidien atteint ({s.daily_token_budget} jetons). Il se réinitialise à minuit UTC ; "
            "vous pouvez le relever avec DAILY_TOKEN_BUDGET."
        )
    if purpose in AUTONOMOUS_PURPOSES and s.autonomy_token_budget > 0 \
            and used_today(paid_only=True, purposes=AUTONOMOUS_PURPOSES) >= s.autonomy_token_budget:
        raise BudgetExceeded(
            f"Plafond de l'activité autonome atteint ({s.autonomy_token_budget} jetons aujourd'hui) : "
            "KIRA se met en pause jusqu'à demain, la conversation reste possible (AUTONOMY_TOKEN_BUDGET)."
        )
    if s.daily_budget_usd > 0 and cost_today()[0] >= s.daily_budget_usd:
        raise BudgetExceeded(
            f"Plafond de dépense estimée atteint ({s.daily_budget_usd:.2f} $ aujourd'hui) (DAILY_BUDGET_USD)."
        )


def record(provider: str, model: str, input_tokens: int, output_tokens: int, purpose: str = "chat", cost_class: str = "paid") -> None:
    get_db().insert(
        "llm_usage",
        {
            "ts": now_iso(),
            "day": today(),
            "provider": provider,
            "model": model,
            "input_tokens": max(0, int(input_tokens or 0)),
            "output_tokens": max(0, int(output_tokens or 0)),
            "purpose": purpose,
            "cost_class": cost_class,
        },
    )


def summary() -> dict:
    rows = get_db().q(
        "SELECT provider, SUM(input_tokens) AS i, SUM(output_tokens) AS o FROM llm_usage "
        "WHERE day = ? GROUP BY provider",
        [today()],
    )
    by_purpose = get_db().q(
        "SELECT purpose, SUM(input_tokens) AS i, SUM(output_tokens) AS o FROM llm_usage "
        "WHERE day = ? GROUP BY purpose", [today()])
    cost, unpriced = cost_today()
    return {
        "used": used_today(),
        "paid_used": used_today(paid_only=True),
        "limit": config.settings.daily_token_budget,
        "autonomy_used": used_today(paid_only=True, purposes=AUTONOMOUS_PURPOSES),
        "autonomy_limit": config.settings.autonomy_token_budget,
        "estimated_cost_usd": round(cost, 4),
        "cost_limit_usd": config.settings.daily_budget_usd,
        "unpriced_tokens": unpriced,
        "by_provider": {r["provider"]: int(r["i"] or 0) + int(r["o"] or 0) for r in rows},
        "by_purpose": {r["purpose"]: int(r["i"] or 0) + int(r["o"] or 0) for r in by_purpose},
    }
