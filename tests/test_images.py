"""Outil de création d'images : clé requise, limite du jour, validation du fichier reçu, données privées."""
import base64
import unittest

from app import budget, config, files, net, tools
from tests.helpers import FakeResponse, FakeSession, KiraTestCase

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def ok_response(data: bytes = PNG, usage=None):
    return FakeResponse(200, {"data": [{"b64_json": base64.b64encode(data).decode()}], "usage": usage or {"input_tokens": 50, "output_tokens": 1000}})


class ImageToolTests(KiraTestCase):
    def setUp(self):
        super().setUp()
        config.settings.openai_api_key = "cle-de-test"
        config.settings.image_daily_limit = 10
        self.session = FakeSession()
        net.set_session(self.session)
        self.addCleanup(net.set_session, None)
        self.ctx = tools.ToolContext()

    def call(self, **args):
        return tools.run("generate_image", args, self.ctx)

    def test_creates_saves_and_links_the_image(self):
        self.session.route("POST", "/images/generations", ok_response())
        out = self.call(prompt="Un astronaute sur une dune, style aquarelle")
        self.assertIn("![Un astronaute", out)
        self.assertEqual(len(self.ctx.files), 1)
        stored = files.get(self.ctx.files[0]["id"])
        self.assertEqual(bytes(stored["data"]), PNG)
        sent = self.session.calls[0]
        self.assertEqual(sent["json"]["model"], "gpt-image-2")
        self.assertIn("Bearer cle-de-test", sent["headers"]["authorization"])

    def test_usage_is_recorded_as_image_purpose(self):
        self.session.route("POST", "/images/generations", ok_response())
        self.call(prompt="un chat")
        self.assertEqual(budget.summary()["by_purpose"], {"image": 1050})

    def test_no_key_means_clear_message_and_no_network(self):
        config.settings.openai_api_key = ""
        self.assertIn("OPENAI_API_KEY", self.call(prompt="un chat"))
        self.assertEqual(self.session.calls, [])

    def test_daily_limit(self):
        config.settings.image_daily_limit = 2
        self.session.route("POST", "/images/generations", ok_response())
        self.call(prompt="a")
        self.call(prompt="b")
        self.assertIn("Limite du jour", self.call(prompt="c"))
        self.assertEqual(len(self.session.calls), 2)

    def test_limit_zero_means_unlimited(self):
        config.settings.image_daily_limit = 0
        self.session.route("POST", "/images/generations", ok_response())
        for _ in range(3):
            self.assertIn("Image créée", self.call(prompt="a"))

    def test_private_machine_data_never_leaves(self):
        self.ctx.private_data = True
        self.assertIn("Refusé", self.call(prompt="une image"))
        self.assertEqual(self.session.calls, [])

    def test_rejects_non_png_and_bad_inputs(self):
        self.session.route("POST", "/images/generations", ok_response(data=b"<html>pas une image</html>"))
        self.assertIn("pas une image PNG", self.call(prompt="x"))
        self.assertIn("vide", self.call(prompt="  "))
        self.assertIn("format inconnu", self.call(prompt="x", size="9999x1"))
        self.assertEqual(self.ctx.files, [])

    def test_provider_error_is_reported(self):
        self.session.route("POST", "/images/generations", FakeResponse(401, {"error": {"message": "clé invalide"}}))
        self.assertIn("n'a pas créé l'image", self.call(prompt="x"))

    def test_dollar_cap_blocks_images(self):
        config.settings.daily_token_budget = 0
        config.settings.daily_budget_usd = 0.5
        budget.record("openai", "gpt-4o-mini", 0, 2_000_000)  # 1,20 $ estimés
        self.assertIn("DAILY_BUDGET_USD", self.call(prompt="x"))
        self.assertEqual(self.session.calls, [])


if __name__ == "__main__":
    unittest.main()
