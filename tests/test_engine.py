"""Choix du moteur par tâche et refus explicite d'un fournisseur."""
import unittest

from app import config
from app.llm.openai_compat import openai_provider
from tests.helpers import KiraTestCase, ScriptedProvider, use_router

MSG = [{"role": "user", "content": "x"}]


class EngineChoiceTests(KiraTestCase):
    def test_preferred_engine_goes_first(self):
        config.settings.llm_priority = "a,b"
        a, b = ScriptedProvider(["de a"], name="a"), ScriptedProvider(["de b"], name="b")
        router = use_router(a, b)
        self.assertEqual(router.complete([], MSG, prefer="b").provider, "b")
        self.assertEqual(len(a.calls), 0)

    def test_without_preference_priority_order_applies(self):
        config.settings.llm_priority = "a,b"
        router = use_router(ScriptedProvider(["de a"], name="a"), ScriptedProvider(["de b"], name="b"))
        self.assertEqual(router.complete([], MSG).provider, "a")

    def test_unknown_or_unconfigured_preference_falls_back_and_is_logged(self):
        config.settings.llm_priority = "a"
        router = use_router(ScriptedProvider(["de a"], name="a"))
        self.assertEqual(router.complete([], MSG, prefer="absent").provider, "a")

    def test_preferred_engine_cannot_bypass_private_mode(self):
        config.settings.llm_priority = "a,b"
        config.settings.llm_trusted_providers = "a"
        a, b = ScriptedProvider(["de a"], name="a"), ScriptedProvider(["de b"], name="b")
        router = use_router(a, b)
        self.assertEqual(router.complete([], MSG, prefer="b", private=True).provider, "a")


class RefusalTests(KiraTestCase):
    def test_provider_refusal_is_reported_not_rerouted(self):
        provider = openai_provider()
        data = {"choices": [{"message": {"content": None, "refusal": "Je ne peux pas aider avec cela."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3}}
        res = provider._parse_response(data, "gpt-test")
        self.assertEqual(res.stop_reason, "refusal")
        self.assertIn("a refusé cette demande", res.text)
        self.assertIn("Je ne peux pas aider avec cela.", res.text)
        self.assertEqual(res.input_tokens, 7)

    def test_normal_answer_is_untouched(self):
        provider = openai_provider()
        data = {"choices": [{"message": {"content": "Bonjour"}, "finish_reason": "stop"}], "usage": {}}
        self.assertEqual(provider._parse_response(data, "m").text, "Bonjour")


if __name__ == "__main__":
    unittest.main()
