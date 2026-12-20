"""Conversation depuis le téléphone appairé : même agent, accès réservé à l'appareil, tracée au journal."""
import unittest
from unittest import mock

from app import devices
from app.db import get_db
from app.main import app
from tests.helpers import KiraTestCase, call


def fake_turn(conversation_id, text, tier, project_id, engine):
    yield {"type": "conversation", "id": conversation_id or "9d0c514461a046898c5baba9c7bf7933", "title": "t"}
    yield {"type": "status", "tool": "x", "text": "…"}
    yield {"type": "message", "id": 1, "content": "Bonjour Brice : " + text}


class DeviceChatTests(KiraTestCase):
    def setUp(self):
        super().setUp()
        code = devices.create_pair_code()["code"]
        self.auth = {"authorization": "Device " + devices.pair(code, "Mon téléphone", "android", {}, "0.1.0")["token"]}

    def chat(self, body, headers=None):
        return call(app, "POST", "/api/device/chat", body, headers=self.auth if headers is None else headers)

    def test_paired_phone_gets_the_reply_and_conversation_id(self):
        with mock.patch("app.agent.run_turn", fake_turn):
            r = self.chat({"message": "salut"})
        self.assertEqual(r.status, 200)
        self.assertEqual(r.json(), {"reply": "Bonjour Brice : salut", "conversation_id": "9d0c514461a046898c5baba9c7bf7933"})
        with mock.patch("app.agent.run_turn", fake_turn):  # le tour suivant renvoie l'identifiant texte reçu
            again = self.chat({"message": "et ensuite", "conversation_id": "9d0c514461a046898c5baba9c7bf7933"})
        self.assertEqual(again.json()["conversation_id"], "9d0c514461a046898c5baba9c7bf7933")

    def test_exchange_is_audited_without_the_content(self):
        with mock.patch("app.agent.run_turn", fake_turn):
            self.chat({"message": "un secret"})
        rows = get_db().q("SELECT details FROM audit WHERE action = 'device_chat'")
        self.assertEqual(len(rows), 1)
        self.assertNotIn("un secret", rows[0]["details"])

    def test_error_from_the_agent_is_reported(self):
        def failing(*a):
            yield {"type": "error", "message": "Aucun fournisseur disponible."}
        with mock.patch("app.agent.run_turn", failing):
            r = self.chat({"message": "salut"})
        self.assertEqual(r.status, 502)
        self.assertIn("Aucun fournisseur", r.json()["error"])

    def test_strangers_and_owner_token_are_refused(self):
        self.assertEqual(self.chat({"message": "x"}, headers={}).status, 401)
        self.assertEqual(self.chat({"message": "x"}, headers={"authorization": "Device kdev_faux"}).status, 401)
        self.assertEqual(self.chat({"message": "x"}, headers={"authorization": "Bearer jeton-du-proprietaire"}).status, 401)

    def test_revoked_phone_is_refused(self):
        dev = devices.list_devices()[0]
        devices.revoke(dev["id"])
        self.assertEqual(self.chat({"message": "x"}).status, 401)

    def test_message_must_be_text_and_not_huge(self):
        self.assertEqual(self.chat({"message": 5}).status, 400)
        self.assertEqual(self.chat({"message": "a" * 4001}).status, 400)


if __name__ == "__main__":
    unittest.main()
