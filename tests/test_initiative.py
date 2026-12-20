"""Initiative : rappels sans IA, un seul appel quand un problème se répète, proposition de code au plus une par période."""
import json
import unittest
from unittest import mock

from app import audit, budget, config, initiative, outbox
from app.db import get_db, now_iso
from app.llm import BudgetExceeded
from tests.helpers import KiraTestCase, ScriptedProvider, use_router

IDEAS = json.dumps([{"title": "Fiabiliser l'outil python", "why": "5 erreurs en 7 jours", "kind": "bug"},
                    {"title": "Deuxième idée", "why": "", "kind": "outil"}])


def fail_tool(name, times):
    for _ in range(times):
        audit.log("tool_error", {"tool": name, "error": "boum"})


class QuietDayTests(KiraTestCase):
    def test_nothing_notable_means_no_ai_call(self):
        provider = ScriptedProvider(["[]"], name="a")
        use_router(provider)
        out = initiative.run()
        self.assertEqual(provider.calls, [])
        self.assertIn("aucun appel", out["skipped"])

    def test_reminders_for_waiting_proposals_and_veille_without_ai(self):
        now = now_iso()
        get_db().insert("proposals", {"title": "Corriger les dates", "rationale": "", "trigger_kind": "manual", "changes": "[]", "diff": "",
                                      "tests_ok": 1, "status": "draft", "created_at": now, "updated_at": now})
        with mock.patch("app.veille.counts", return_value={"pending": 7}):
            provider = ScriptedProvider(["[]"], name="a")
            use_router(provider)
            out = initiative.run()
        titles = [m["title"] for m in outbox.recent()]
        self.assertTrue(any("Corriger les dates" in t for t in titles))
        self.assertTrue(any("7 articles de veille" in t for t in titles))
        self.assertEqual(out["reminders"], 2)
        self.assertEqual(provider.calls, [])

    def test_running_twice_does_not_repeat_messages(self):
        with mock.patch("app.veille.counts", return_value={"pending": 9}):
            use_router(ScriptedProvider([], name="a"))
            initiative.run()
            second = initiative.run()
        self.assertEqual(second["reminders"], 0)
        self.assertEqual(outbox.count_new(), 1)


class RecurringProblemTests(KiraTestCase):
    def setUp(self):
        super().setUp()
        config.settings.initiative_code_every_days = 7
        fail_tool("python", 4)

    def test_problem_triggers_one_small_call_with_counts_only(self):
        provider = ScriptedProvider([IDEAS], name="a")
        use_router(provider)
        with mock.patch("app.evolution.propose", return_value={"title": "Correctif python"}):
            out = initiative.run()
        self.assertEqual(len(provider.calls), 1)
        sent = provider.calls[0]["messages"][0]["content"]
        self.assertEqual(json.loads(sent)["tool_errors"], {"python": 4})
        self.assertNotIn("boum", sent)  # le texte des erreurs ne part pas
        self.assertEqual(provider.calls[0]["tier"], "fast")
        self.assertEqual(out["ideas"], 2)
        self.assertEqual(budget.summary()["by_purpose"], {"initiative": 15})
        self.assertEqual(initiative.ideas()[0]["title"], "Fiabiliser l'outil python")
        titles = [m["title"] for m in outbox.recent()]
        self.assertTrue(any(t.startswith("Idée d'amélioration") for t in titles))

    def test_code_proposal_is_prepared_once_per_period_and_never_applied(self):
        use_router(ScriptedProvider([IDEAS, IDEAS], name="a"))
        with mock.patch("app.evolution.propose", return_value={"title": "Correctif python"}) as propose:
            first = initiative.run()
            second = initiative.run()
        self.assertTrue(first["code_proposal"])
        self.assertFalse(second["code_proposal"])
        self.assertEqual(propose.call_count, 1)
        self.assertEqual(propose.call_args.kwargs["trigger"], "initiative")
        self.assertTrue(any("proposition de code" in m["title"] for m in outbox.recent()))

    def test_code_proposals_can_be_disabled(self):
        config.settings.initiative_code_every_days = 0
        use_router(ScriptedProvider([IDEAS], name="a"))
        with mock.patch("app.evolution.propose") as propose:
            out = initiative.run()
        propose.assert_not_called()
        self.assertFalse(out["code_proposal"])

    def test_autonomy_budget_pauses_initiative_without_crashing(self):
        config.settings.autonomy_token_budget = 5
        budget.record("a", "m", 10, 10, "veille")
        use_router(ScriptedProvider([IDEAS], name="a"))
        out = initiative.run()
        self.assertIn("pause", out["skipped"])

    def test_unreadable_model_answer_is_ignored(self):
        use_router(ScriptedProvider(["Je n'ai pas d'idée, désolée."], name="a"))
        with mock.patch("app.evolution.propose") as propose:
            out = initiative.run()
        self.assertEqual(out["ideas"], 0)
        propose.assert_not_called()


class ParsingTests(KiraTestCase):
    def test_parse_ideas_is_tolerant_and_bounded(self):
        text = "Voici :\n```json\n" + json.dumps([{"title": f"i{n}", "why": "w"} for n in range(6)]) + "\n```"
        self.assertEqual(len(initiative.parse_ideas(text)), 3)
        self.assertEqual(initiative.parse_ideas("pas de json"), [])
        self.assertEqual(initiative.parse_ideas('[{"why": "sans titre"}, 5, null]'), [])


if __name__ == "__main__":
    unittest.main()
