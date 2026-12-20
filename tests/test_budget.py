"""Budgets séparés (conversation / activité autonome) et estimation de dépense en dollars."""
import unittest

from app import budget, config
from app.llm import BudgetExceeded
from app.llm.base import LLMResult
from tests.helpers import KiraTestCase, ScriptedProvider, use_router

MSG = [{"role": "user", "content": "x"}]


class AutonomyBudgetTests(KiraTestCase):
    def test_autonomy_stops_but_chat_continues(self):
        config.settings.daily_token_budget = 0
        config.settings.autonomy_token_budget = 20  # 15 jetons par appel : le 2e appel passe, le 3e est refusé
        router = use_router(ScriptedProvider(["a"] * 6, name="a"))
        router.complete([], MSG, purpose="veille")
        router.complete([], MSG, purpose="evolution")
        with self.assertRaises(BudgetExceeded) as ctx:
            router.complete([], MSG, purpose="veille")
        self.assertIn("autonome", str(ctx.exception))
        router.complete([], MSG, purpose="chat")  # la conversation reste possible
        self.assertEqual(budget.summary()["autonomy_used"], 30)

    def test_chat_does_not_use_the_autonomy_share(self):
        config.settings.daily_token_budget = 0
        config.settings.autonomy_token_budget = 20
        router = use_router(ScriptedProvider(["a"] * 5, name="a"))
        for _ in range(4):
            router.complete([], MSG, purpose="chat")
        router.complete([], MSG, purpose="veille")  # l'autonomie n'a encore rien consommé

    def test_total_cap_still_applies_to_autonomy(self):
        config.settings.daily_token_budget = 20
        config.settings.autonomy_token_budget = 0
        router = use_router(ScriptedProvider(["a"] * 4, name="a"))
        router.complete([], MSG, purpose="veille")
        router.complete([], MSG, purpose="veille")
        with self.assertRaises(BudgetExceeded):
            router.complete([], MSG, purpose="veille")

    def test_zero_disables_the_autonomy_cap(self):
        config.settings.daily_token_budget = 0
        config.settings.autonomy_token_budget = 0
        router = use_router(ScriptedProvider(["a"] * 5, name="a"))
        for _ in range(5):
            router.complete([], MSG, purpose="evolution")


class CostEstimateTests(KiraTestCase):
    def test_longest_prefix_wins(self):
        mini = budget.price_for("gpt-4o-mini-2024-07-18")
        full = budget.price_for("gpt-4o-2024-08-06")
        self.assertEqual(mini, budget.DEFAULT_PRICES["gpt-4o-mini"])
        self.assertEqual(full, budget.DEFAULT_PRICES["gpt-4o"])

    def test_official_gpt6_prices(self):
        self.assertEqual(budget.price_for("gpt-6-luna"), (0.10, 0.50))
        self.assertEqual(budget.price_for("gpt-6.2-sol-2026-11-01"), (2.00, 10.00))
        self.assertEqual(budget.price_for("gpt-6.3-astra"), (8.00, 40.00))
        self.assertEqual(budget.price_for("gpt-image-2"), (5.00, 30.00))

    def test_unknown_model_is_not_priced(self):
        self.assertIsNone(budget.estimate_cost("modele-inconnu", 1000, 1000))

    def test_cost_is_estimated_and_unpriced_tokens_counted_apart(self):
        budget.record("openai", "gpt-4o-mini", 1_000_000, 1_000_000)  # 0,15 + 0,60
        budget.record("autre", "modele-inconnu", 10, 5)
        s = budget.summary()
        self.assertAlmostEqual(s["estimated_cost_usd"], 0.75, places=4)
        self.assertEqual(s["unpriced_tokens"], 15)

    def test_free_provider_is_not_counted_as_spending(self):
        budget.record("groq", "gpt-4o", 1_000_000, 0, cost_class="free")
        self.assertEqual(budget.summary()["estimated_cost_usd"], 0)

    def test_prices_can_be_set_by_the_owner(self):
        config.settings.llm_prices = '{"mon-modele": [1, 2]}'
        self.assertAlmostEqual(budget.estimate_cost("mon-modele-v2", 1_000_000, 500_000), 2.0)

    def test_unreadable_prices_setting_keeps_defaults(self):
        config.settings.llm_prices = "pas du json"
        self.assertEqual(budget.price_for("gpt-4o"), budget.DEFAULT_PRICES["gpt-4o"])

    def test_dollar_cap_blocks_paid_calls(self):
        config.settings.daily_token_budget = 0
        config.settings.autonomy_token_budget = 0
        config.settings.daily_budget_usd = 1.0
        budget.record("openai", "gpt-4o-mini", 0, 2_000_000)  # 1,20 $ estimés
        router = use_router(ScriptedProvider(["a"], name="a"))
        with self.assertRaises(BudgetExceeded) as ctx:
            router.complete([], MSG)
        self.assertIn("DAILY_BUDGET_USD", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
