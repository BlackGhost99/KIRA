"""« Kira, regarde-moi » : une photo de la caméra jointe à UN message, vérifiée, tracée sans son contenu, jamais gardée."""
import base64
import unittest

from app import agent
from app.db import get_db
from app.llm.anthropic_provider import convert_messages as anthropic_messages
from app.llm.openai_compat import convert_messages as openai_messages
from app.main import app
from tests.helpers import KiraTestCase, ScriptedProvider, call, use_router
from tests.test_api import ApiTestCase

JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 64).decode()
IMAGE = {"mime": "image/jpeg", "b64": JPEG}


class AgentImageTests(KiraTestCase):
    def test_image_reaches_the_model_on_the_last_user_message_only(self):
        provider = ScriptedProvider(["Tu as l'air détendu."])
        use_router(provider)
        events = list(agent.run_turn(None, "Kira, regarde-moi", image=IMAGE))
        self.assertEqual(events[-1]["type"], "message")
        sent = provider.calls[0]["messages"]
        self.assertEqual(sent[-1]["role"], "user")
        self.assertEqual(sent[-1]["images"], [IMAGE])
        self.assertTrue(any("caméra" in part for part in provider.calls[0]["system"]))

    def test_photo_is_not_stored_and_conversation_becomes_private(self):
        provider = ScriptedProvider(["Ok.", "Suite."])
        use_router(provider)
        first = list(agent.run_turn(None, "regarde-moi", image=IMAGE))
        conv = first[0]["id"]
        self.assertEqual(get_db().q1("SELECT private FROM conversations WHERE id = ?", [conv])["private"], 1)
        for row in get_db().q("SELECT content, meta FROM messages"):
            self.assertNotIn(JPEG, row["content"] + row["meta"])
        list(agent.run_turn(conv, "et maintenant ?"))
        self.assertTrue(all("images" not in m for m in provider.calls[1]["messages"]))
        self.assertFalse(any("caméra" in part for part in provider.calls[1]["system"]))

    def test_no_image_means_nothing_changes(self):
        provider = ScriptedProvider(["Salut."])
        use_router(provider)
        list(agent.run_turn(None, "salut"))
        self.assertNotIn("images", provider.calls[0]["messages"][-1])
        self.assertEqual(get_db().q1("SELECT private FROM conversations")["private"], 0)


class SelfKnowledgeTests(KiraTestCase):
    """KIRA ne doit pas inventer ce qu'elle voit : sa règle est dans son prompt fixe, sans le mot « caméra » (qui signale une photo)."""

    def test_prompt_says_she_sees_only_the_attached_image(self):
        prompt = agent.system_stable()
        self.assertIn("Sans image jointe, tu ne vois rien", prompt)
        self.assertIn("jamais de vidéo en continu", prompt)
        self.assertIn("preuve d'identité", prompt)
        self.assertNotIn("caméra", prompt)       # sinon le test « la photo n'est pas retenue » ne distinguerait plus rien

    def test_prompt_rule_does_not_leak_a_photo_note_into_plain_turns(self):
        provider = ScriptedProvider(["Salut."])
        use_router(provider)
        list(agent.run_turn(None, "salut"))
        self.assertNotIn("images", provider.calls[0]["messages"][-1])
        self.assertFalse(any("PHOTO" in part or "À L'INSTANT" in part for part in provider.calls[0]["system"]))


def jpeg_b64(tag: int, size: int = 64) -> str:
    return base64.b64encode(b"\xff\xd8\xff\xe0" + bytes([tag]) * size).decode()


SERIES = [{"mime": "image/jpeg", "b64": jpeg_b64(i)} for i in range(1, 5)]    # 4 images, la plus récente en dernier


class SeriesTests(ApiTestCase):
    """Quelques images récentes (≈ 2 s) pour voir un geste : jamais plus de 4, jamais gardées, la plus récente fait foi."""

    def post(self, body):
        return self.api("POST", "/api/chat", body)

    def test_series_reaches_the_model_in_order_with_the_series_note(self):
        provider = ScriptedProvider(["Tu lèves la main."])
        use_router(provider)
        r = self.post({"message": "je fais quel signe ?", "images": SERIES})
        self.assertEqual(r.status, 200)
        sent = provider.calls[0]
        self.assertEqual(sent["messages"][-1]["images"], SERIES)
        self.assertTrue(any("MOUVEMENT" in part for part in sent["system"]))
        self.assertTrue(any("caméra" in part for part in sent["system"]))      # la note de photo reste là
        row = get_db().q("SELECT details FROM audit WHERE action = 'chat_image'")[0]["details"]
        self.assertIn('"count": 4', row)
        for img in SERIES:
            self.assertNotIn(img["b64"], row)

    def test_series_is_not_stored_and_conversation_is_private(self):
        provider = ScriptedProvider(["Ok."])
        use_router(provider)
        self.post({"message": "regarde", "images": SERIES})
        self.assertEqual(get_db().q1("SELECT private FROM conversations")["private"], 1)
        for row in get_db().q("SELECT content, meta FROM messages"):
            for img in SERIES:
                self.assertNotIn(img["b64"], row["content"] + row["meta"])

    def test_a_single_image_still_works_the_old_way(self):
        provider = ScriptedProvider(["Je te vois."])
        use_router(provider)
        self.assertEqual(self.post({"message": "regarde-moi", "image": IMAGE}).status, 200)
        self.assertEqual(provider.calls[0]["messages"][-1]["images"], [IMAGE])
        self.assertFalse(any("MOUVEMENT" in part for part in provider.calls[0]["system"]))

    def test_a_series_of_one_is_not_announced_as_a_movement(self):
        provider = ScriptedProvider(["Ok."])
        use_router(provider)
        self.post({"message": "regarde-moi", "images": [IMAGE]})
        self.assertFalse(any("MOUVEMENT" in part for part in provider.calls[0]["system"]))

    def test_bad_series_are_refused_before_any_model_call(self):
        provider = ScriptedProvider(["ne devrait pas servir"])
        use_router(provider)
        # 2 × ~450 Ko en base64 : chacune sous le plafond d'une image (600 Ko), ensemble au-dessus du plafond total (800 Ko),
        # mais sous la limite de la requête (1 Mo) : c'est bien notre contrôle qui refuse (400), pas la limite de taille (413).
        heavy = [{"mime": "image/jpeg", "b64": base64.b64encode(b"\xff\xd8\xff" + b"0" * 337_000).decode()}] * 2
        bad = {
            "cinq images": SERIES + [{"mime": "image/jpeg", "b64": jpeg_b64(9)}],
            "pas une liste": "texte",
            "un élément gif": SERIES[:2] + [{"mime": "image/gif", "b64": jpeg_b64(5)}],
            "un élément truqué": SERIES[:2] + [{"mime": "image/jpeg", "b64": base64.b64encode(b"MZ\x90 programme").decode()}],
            "trop lourd au total": heavy,
        }
        for label, images in bad.items():
            self.assertEqual(self.post({"message": "regarde", "images": images}).status, 400, label)
        self.assertEqual(provider.calls, [])

    def test_recognition_note_uses_the_most_recent_image(self):
        provider = ScriptedProvider(["Ok."])
        use_router(provider)
        from unittest import mock
        from app import face
        with mock.patch.object(face, "note_for", return_value="") as note:
            self.post({"message": "regarde", "images": SERIES})
        note.assert_called_once()
        self.assertEqual(note.call_args.args[0], base64.b64decode(SERIES[-1]["b64"]))


class ProviderFormatTests(unittest.TestCase):
    messages = [{"role": "user", "content": "regarde-moi", "images": [IMAGE]}]

    def test_openai_style_gets_text_and_image_in_one_message(self):
        out = openai_messages(["sys"], self.messages, vision=True)
        content = out[-1]["content"]
        self.assertEqual(content[0], {"type": "text", "text": "regarde-moi"})
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    def test_openai_style_without_vision_sends_text_only(self):
        self.assertEqual(openai_messages([], self.messages, vision=False)[-1]["content"], "regarde-moi")

    def test_anthropic_gets_an_image_block(self):
        out = anthropic_messages(self.messages)
        blocks = out[-1]["content"]
        self.assertEqual(blocks[0]["type"], "text")
        self.assertEqual(blocks[1]["source"], {"type": "base64", "media_type": "image/jpeg", "data": JPEG})


class ChatRouteImageTests(ApiTestCase):
    def post(self, body):
        return self.api("POST", "/api/chat", body)

    def test_valid_image_is_passed_and_audited_without_content(self):
        provider = ScriptedProvider(["Je te vois."])
        use_router(provider)
        r = self.post({"message": "regarde-moi", "image": IMAGE})
        self.assertEqual(r.status, 200)
        self.assertEqual(provider.calls[0]["messages"][-1]["images"], [IMAGE])
        rows = get_db().q("SELECT details FROM audit WHERE action = 'chat_image'")
        self.assertEqual(len(rows), 1)
        self.assertNotIn(JPEG, rows[0]["details"])

    def test_bad_images_are_refused_before_any_model_call(self):
        provider = ScriptedProvider(["ne devrait pas servir"])
        use_router(provider)
        bad = [
            {"mime": "image/gif", "b64": JPEG},
            {"mime": "image/jpeg", "b64": "pas du base64 !!"},
            {"mime": "image/jpeg", "b64": base64.b64encode(b"MZ\x90 programme").decode()},   # annoncé JPEG, c'est autre chose
            {"mime": "image/jpeg", "b64": base64.b64encode(b"\xff\xd8\xff" + b"0" * 500_000).decode()},  # trop lourde
            {"mime": "image/jpeg"},
            "texte",
        ]
        for image in bad:
            r = self.post({"message": "regarde-moi", "image": image})
            self.assertEqual(r.status, 400, image if isinstance(image, str) else image.get("mime"))
        self.assertEqual(provider.calls, [])

    def test_stranger_cannot_send_images(self):
        self.assertEqual(call(app, "POST", "/api/chat", {"message": "x", "image": IMAGE}).status, 401)


if __name__ == "__main__":
    unittest.main()
