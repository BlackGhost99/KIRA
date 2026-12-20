"""Mode libre : passe haché, durée limitée, suppression libre seulement pendant, interrupteur d'arrêt."""
import unittest
from datetime import datetime, timedelta, timezone

from app import config, devices, freemode
from app.db import get_db
from app.main import app
from tests.helpers import KiraTestCase, call
from tests.test_api import ApiTestCase

LOCAL = ("127.0.0.1", 5000)
PASS = "un passe solide 2026"


class FreeModeTests(KiraTestCase):
    def setUp(self):
        super().setUp()
        freemode._FAILS.clear()

    def test_off_by_default_and_passphrase_is_stored_hashed(self):
        self.assertFalse(freemode.active())
        freemode.set_passphrase(PASS)
        stored = get_db().kv_get("freemode_hash")
        self.assertNotIn(PASS, stored)
        self.assertTrue(freemode.configured())
        self.assertFalse(freemode.active())  # choisir un passe n'ouvre rien

    def test_passphrase_must_be_long_enough_and_changing_needs_the_old_one(self):
        with self.assertRaises(freemode.FreeModeError):
            freemode.set_passphrase("court")
        freemode.set_passphrase(PASS)
        with self.assertRaises(freemode.FreeModeError):
            freemode.set_passphrase("un autre passe solide", "mauvais")
        freemode.set_passphrase("un autre passe solide", PASS)
        with self.assertRaises(freemode.FreeModeError):
            freemode.activate(PASS)  # l'ancien ne marche plus

    def test_activation_needs_the_right_passphrase_and_a_sane_duration(self):
        with self.assertRaises(freemode.FreeModeError):
            freemode.activate(PASS)  # pas encore de passe
        freemode.set_passphrase(PASS)
        with self.assertRaises(freemode.FreeModeError):
            freemode.activate("faux")
        for hours in (0, -1, freemode.MAX_HOURS + 1):
            with self.assertRaises(freemode.FreeModeError):
                freemode.activate(PASS, hours)
        freemode.activate(PASS, 2)
        self.assertTrue(freemode.active())

    def test_it_closes_by_itself(self):
        freemode.set_passphrase(PASS)
        freemode.activate(PASS, 1)
        get_db().kv_set("freemode_until", (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat())
        self.assertFalse(freemode.active())

    def test_too_many_wrong_passphrases_lock_it(self):
        freemode.set_passphrase(PASS)
        for _ in range(freemode.MAX_FAILS):
            with self.assertRaises(freemode.FreeModeError):
                freemode.activate("faux")
        with self.assertRaises(freemode.FreeModeError) as cm:
            freemode.activate(PASS)  # même le bon passe est refusé pendant le blocage
        self.assertIn("Trop d'essais", str(cm.exception))

    def test_deletion_is_free_only_while_the_mode_is_open(self):
        code = devices.create_pair_code()["code"]
        dev = devices.pair(code, "PC", "windows", {}, "1")
        row = devices.get_device(dev["device_id"])
        self.assertEqual(devices._policy(row)["fs_delete"], "ask")
        freemode.set_passphrase(PASS)
        freemode.activate(PASS, 1)
        self.assertEqual(devices._policy(row)["fs_delete"], "auto")
        freemode.deactivate()
        self.assertEqual(devices._policy(row)["fs_delete"], "ask")
        with self.assertRaises(devices.DeviceError):  # on ne peut toujours pas le fixer à « libre » à demeure
            devices.set_policy(row["id"], {"fs_delete": "auto"})

    def test_kill_closes_the_mode_and_pauses_every_device(self):
        freemode.set_passphrase(PASS)
        freemode.activate(PASS, 5)
        freemode.kill()
        self.assertFalse(freemode.active())
        self.assertTrue(devices.global_paused())


class FreeModeApiTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        config.settings.astral_token = "jeton-astral-de-test"

    def tearDown(self):
        config.settings.astral_token = ""
        super().tearDown()

    def test_kill_needs_the_local_astral_token(self):
        self.assertEqual(call(app, "POST", "/api/freemode/kill", {}, client=LOCAL).status, 401)
        self.assertEqual(call(app, "POST", "/api/freemode/kill", {}, headers={"x-astral-token": "jeton-astral-de-test"}).status, 403)  # pas depuis le réseau
        ok = call(app, "POST", "/api/freemode/kill", {}, headers={"x-astral-token": "jeton-astral-de-test"}, client=LOCAL)
        self.assertEqual(ok.status, 200)
        self.assertTrue(devices.global_paused())

    def test_status_and_routes_need_the_owner(self):
        self.assertEqual(self.api("GET", "/api/freemode", token=None).status, 401)
        self.assertEqual(self.api("POST", "/api/freemode/activate", {"passphrase": "x"}, token=None).status, 401)
        self.assertEqual(self.api("GET", "/api/freemode").json()["active"], False)


if __name__ == "__main__":
    unittest.main()
