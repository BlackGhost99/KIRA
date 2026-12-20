"""Boîte d'envoi : niveaux, doublons, accès réservé au programme astral local."""
import unittest

from app import config, outbox
from tests.helpers import KiraTestCase, call
from tests.test_api import ApiTestCase
from app.main import app

LOCAL = ("127.0.0.1", 5000)


class OutboxTests(KiraTestCase):
    def test_add_and_claim_by_priority_once(self):
        outbox.add("Pour plus tard", level="later")
        outbox.add("Important", level="urgent")
        outbox.add("Utile", level="useful")
        first = outbox.claim()
        self.assertEqual([m["title"] for m in first], ["Important", "Utile", "Pour plus tard"])
        self.assertEqual(outbox.claim(), [])  # annoncés une seule fois

    def test_same_title_is_not_repeated_within_a_day(self):
        self.assertIsNotNone(outbox.add("Bonjour Brice"))
        self.assertIsNone(outbox.add("Bonjour   Brice"))
        self.assertEqual(outbox.count_new(), 1)

    def test_unknown_level_becomes_useful_and_empty_is_refused(self):
        outbox.add("x", level="bizarre")
        self.assertEqual(outbox.recent(1)[0]["level"], "useful")
        with self.assertRaises(ValueError):
            outbox.add("   ")

    def test_each_consumer_gets_each_message_once(self):
        outbox.add("Pour tous")
        self.assertEqual(len(outbox.claim("pc")), 1)
        self.assertEqual(len(outbox.claim("device:3")), 1)  # le téléphone reçoit aussi le message
        self.assertEqual(outbox.claim("pc"), [])
        self.assertEqual(outbox.claim("device:3"), [])
        self.assertEqual(outbox.count_new(), 0)

    def test_level_filter_and_age_limit(self):
        outbox.add("Silencieux", level="later")
        outbox.add("Parlant", level="useful")
        self.assertEqual([m["title"] for m in outbox.claim("device:1", levels=("urgent", "useful"))], ["Parlant"])
        self.assertEqual([m["title"] for m in outbox.claim("pc")], ["Parlant", "Silencieux"])  # le PC reçoit aussi les « later », après les autres
        old = outbox.add("Périmé")
        from app.db import get_db
        get_db().update("outbox", old, {"ts": "2020-01-01T00:00:00+00:00"})
        self.assertNotIn("Périmé", [m["title"] for m in outbox.claim("device:9")])  # trop ancien : plus annoncé

    def test_consumer_names_cannot_match_each_other(self):
        outbox.add("x")
        outbox.claim("device:1")
        self.assertEqual(len(outbox.claim("device:11")), 1)  # « device:1 » n'est pas un préfixe de « device:11 »

    def test_dismiss(self):
        mid = outbox.add("à écarter")
        self.assertTrue(outbox.dismiss(mid))
        self.assertFalse(outbox.dismiss(9999))
        self.assertEqual(outbox.claim(), [])


class AstralAccessTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        config.settings.astral_token = "jeton-astral-de-test"
        outbox.add("Salut", "corps")

    def astral(self, token="jeton-astral-de-test", client=LOCAL, headers=None):
        h = dict(headers or {})
        if token is not None:
            h["x-astral-token"] = token
        return call(app, "GET", "/api/astral/next", headers=h, client=client)

    def test_local_machine_with_token_gets_the_messages(self):
        r = self.astral()
        self.assertEqual(r.status, 200)
        self.assertEqual(r.json()["messages"][0]["title"], "Salut")
        self.assertEqual(self.astral().json()["messages"], [])

    def test_wrong_or_missing_token_is_refused(self):
        self.assertEqual(self.astral(token="faux").status, 401)
        self.assertEqual(self.astral(token=None).status, 401)

    def test_not_from_the_internet(self):
        self.assertEqual(self.astral(client=("203.0.113.9", 5000)).status, 403)
        self.assertEqual(self.astral(headers={"x-forwarded-for": "203.0.113.9"}).status, 403)

    def test_disabled_without_configured_token(self):
        config.settings.astral_token = ""
        self.assertEqual(self.astral(token="").status, 503)

    def test_owner_token_does_not_open_the_astral_route(self):
        r = call(app, "GET", "/api/astral/next", headers={"authorization": f"Bearer {self.token}"}, client=LOCAL)
        self.assertEqual(r.status, 401)

    def test_owner_can_list_say_and_dismiss(self):
        r = self.api("POST", "/api/outbox", {"title": "Rappel", "body": "boire de l'eau", "level": "urgent"})
        self.assertEqual(r.status, 200)
        listed = self.api("GET", "/api/outbox").json()
        self.assertEqual(listed["new"], 2)
        mid = r.json()["id"]
        self.assertEqual(self.api("POST", f"/api/outbox/{mid}/dismiss", {}).status, 200)
        self.assertEqual(self.api("POST", "/api/outbox/9999/dismiss", {}).status, 404)

    def test_paired_phone_receives_urgent_and_useful_only(self):
        from app import devices
        code = devices.create_pair_code()["code"]
        paired = devices.pair(code, "Mon téléphone", "android", {}, "0.1.0")
        outbox.add("Parle", level="urgent")
        outbox.add("Chut", level="later")
        auth = {"authorization": "Device " + paired["token"]}
        first = call(app, "GET", "/api/device/outbox", headers=auth).json()
        self.assertEqual([m["title"] for m in first["messages"]], ["Parle", "Salut"])  # « Chut » (later) ne va pas sur le téléphone
        self.assertEqual(call(app, "GET", "/api/device/outbox", headers=auth).json()["messages"], [])
        pc = call(app, "GET", "/api/astral/next", headers={"x-astral-token": "jeton-astral-de-test"}, client=LOCAL).json()
        self.assertEqual([m["title"] for m in pc["messages"]], ["Parle", "Salut", "Chut"])  # le PC reçoit tout, une fois, les plus urgents d'abord

    def test_phone_route_refuses_owner_and_strangers(self):
        self.assertEqual(call(app, "GET", "/api/device/outbox", headers={"authorization": f"Bearer {self.token}"}).status, 401)
        self.assertEqual(call(app, "GET", "/api/device/outbox").status, 401)
        self.assertEqual(call(app, "GET", "/api/device/outbox", headers={"authorization": "Device kdev_faux"}).status, 401)

    def test_outbox_requires_owner(self):
        self.assertEqual(self.api("GET", "/api/outbox", token=None).status, 401)


if __name__ == "__main__":
    unittest.main()
