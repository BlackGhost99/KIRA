"""Script de comparaison de modèles : contrôles objectifs, plafond de dépense, rapport, erreurs isolées."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from app.llm.base import LLMResult
from tests.helpers import KiraTestCase, ScriptedProvider

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compare_models.py"
if not SCRIPT.exists():  # la copie de travail des tests d'évolution ne contient pas scripts/
    raise unittest.SkipTest("scripts/compare_models.py absent de cette copie")
spec = importlib.util.spec_from_file_location("compare_models", SCRIPT)
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)

QUESTIONS = [{"id": "calcul", "q": "17 × 23 ?", "expect": r"\b391\b"}, {"id": "libre", "q": "Parle-moi du ciel.", "expect": None}]


def factory(answers: dict):
    """answers : modèle -> liste de réponses (texte, résultat ou exception)."""
    providers = {}

    def make(model):  # le vrai script crée un client par appel ; ici on garde l'état du script de réponses
        if model not in providers:
            providers[model] = ScriptedProvider(answers[model], name=model)
            providers[model].model_for = lambda tier, m=model: m
        return providers[model]
    return make


class ChecksTests(unittest.TestCase):
    def test_check(self):
        self.assertTrue(cm.check(r"\b391\b", "C'est 391."))
        self.assertFalse(cm.check(r"\b391\b", "C'est 400."))
        self.assertIsNone(cm.check(None, "n'importe"))

    def test_default_questions_are_well_formed(self):
        ids = [q["id"] for q in cm.DEFAULT_QUESTIONS]
        self.assertEqual(len(ids), len(set(ids)))
        for q in cm.DEFAULT_QUESTIONS:
            self.assertTrue(q["q"].strip())
            if q["expect"]:
                import re
                re.compile(q["expect"])  # le motif doit être valide

    def test_questions_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "q.json"
            path.write_text(json.dumps(["Une question ?", {"id": "b", "q": "Autre", "expect": "x"}, {"q": ""}, 5]), encoding="utf-8")
            loaded = cm.load_questions(str(path))
        self.assertEqual([q["id"] for q in loaded], ["q1", "b"])
        self.assertEqual(loaded[1]["expect"], "x")


class ComparisonTests(KiraTestCase):
    def test_runs_every_model_on_every_question_and_scores_objective_checks(self):
        models = ["gpt-6-luna", "gpt-6.2-sol"]
        report = cm.run_comparison(models, QUESTIONS, 5.0, ["système"],
                                   factory({"gpt-6-luna": ["400", "ciel bleu"], "gpt-6.2-sol": ["391", "ciel clair"]}))
        luna, sol = report["results"]["gpt-6-luna"], report["results"]["gpt-6.2-sol"]
        self.assertEqual([r["passed"] for r in luna], [False, None])
        self.assertEqual([r["passed"] for r in sol], [True, None])
        self.assertTrue(all(r["cost_usd"] is not None for r in luna + sol))  # prix connus : coût estimé
        text = cm.render(report)
        self.assertIn("| gpt-6.2-sol | 1/1 |", text)
        self.assertIn("| gpt-6-luna | 0/1 |", text)
        self.assertIn("ciel clair", text)

    def test_spending_cap_stops_the_run(self):
        expensive = LLMResult(text="x", input_tokens=1_000_000, output_tokens=1_000_000)  # 48 $ avec Astra
        report = cm.run_comparison(["gpt-6.3-astra"], QUESTIONS, 1.0, [], factory({"gpt-6.3-astra": [expensive, "jamais lu"]}))
        self.assertEqual(len(report["results"]["gpt-6.3-astra"]), 1)
        self.assertIn("plafond", report["stopped"])
        self.assertIn("Arrêt", cm.render(report))

    def test_one_failing_model_does_not_hide_the_others(self):
        report = cm.run_comparison(["a", "gpt-6-luna"], QUESTIONS[:1], 5.0, [],
                                   factory({"a": [RuntimeError("clé refusée")], "gpt-6-luna": ["391"]}))
        self.assertIn("error", report["results"]["a"][0])
        self.assertTrue(report["results"]["gpt-6-luna"][0]["passed"])
        self.assertIn("erreur", cm.render(report))

    def test_unknown_model_price_is_reported_not_invented(self):
        report = cm.run_comparison(["modele-inconnu"], QUESTIONS[:1], 5.0, [], factory({"modele-inconnu": ["391"]}))
        self.assertIsNone(report["results"]["modele-inconnu"][0]["cost_usd"])
        self.assertIn("sans prix", cm.render(report))
        self.assertIsNone(cm.worst_case_usd(["modele-inconnu"], QUESTIONS))

    def test_worst_case_cost_is_computed_for_known_models(self):
        self.assertGreater(cm.worst_case_usd(["gpt-6.3-astra"], QUESTIONS), cm.worst_case_usd(["gpt-6-luna"], QUESTIONS))


if __name__ == "__main__":
    unittest.main()
