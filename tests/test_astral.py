"""Présence astrale : heures calmes, niveaux, pause, relève de la boîte d'envoi."""
import importlib.util
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "astral" / "kira_astral.py"
if not SCRIPT.exists():  # la copie de travail des tests d'évolution ne contient pas astral/
    raise unittest.SkipTest("astral/kira_astral.py absent de cette copie")
spec = importlib.util.spec_from_file_location("kira_astral", SCRIPT)
astral = importlib.util.module_from_spec(spec)
spec.loader.exec_module(astral)

CFG = {"token": "t", "port": 8765, "quiet": "22-7", "voice": True}


class QuietHoursTests(unittest.TestCase):
    def test_overnight_window(self):
        q = astral.parse_quiet("22-7")
        for hour in (22, 23, 0, 3, 6):
            self.assertTrue(astral.is_quiet(hour, q), hour)
        for hour in (7, 12, 21):
            self.assertFalse(astral.is_quiet(hour, q), hour)

    def test_same_day_window_and_disabled(self):
        self.assertTrue(astral.is_quiet(13, astral.parse_quiet("12-14")))
        self.assertFalse(astral.is_quiet(14, astral.parse_quiet("12-14")))
        self.assertIsNone(astral.parse_quiet("8-8"))
        self.assertIsNone(astral.parse_quiet("n'importe quoi"))
        self.assertFalse(astral.is_quiet(3, None))

    def test_levels_decide_voice(self):
        self.assertTrue(astral.should_speak("urgent", 12, "22-7", True))
        self.assertTrue(astral.should_speak("useful", 12, "22-7", True))
        self.assertFalse(astral.should_speak("later", 12, "22-7", True))
        self.assertFalse(astral.should_speak("urgent", 23, "22-7", True))  # heures calmes : jamais de voix
        self.assertFalse(astral.should_speak("urgent", 12, "22-7", False))  # voix coupée par le propriétaire


class PollTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"KIRA_HOME": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_announces_each_message_with_the_right_voice_flag(self):
        messages = [{"level": "urgent", "title": "A"}, {"level": "later", "title": "B"}]
        with mock.patch.object(astral, "fetch", return_value=messages), mock.patch.object(astral, "announce") as announce:
            n = astral.run_once(CFG, now=datetime(2026, 12, 18, 10, 0))
        self.assertEqual(n, 2)
        self.assertEqual([c.args[1] for c in announce.call_args_list], [True, False])

    def test_night_messages_are_silent(self):
        with mock.patch.object(astral, "fetch", return_value=[{"level": "urgent", "title": "A"}]), \
                mock.patch.object(astral, "announce") as announce:
            astral.run_once(CFG, now=datetime(2026, 12, 18, 2, 0))
        self.assertFalse(announce.call_args.args[1])

    def test_pause_keeps_messages_on_the_server(self):
        astral.main(["x", "pause"])
        with mock.patch.object(astral, "fetch") as fetch:
            self.assertEqual(astral.run_once(CFG), 0)
        fetch.assert_not_called()  # le serveur ne les marque donc pas comme annoncés
        astral.main(["x", "resume"])
        with mock.patch.object(astral, "fetch", return_value=[{"title": "A"}]), mock.patch.object(astral, "announce"):
            self.assertEqual(astral.run_once(CFG), 1)

    def test_server_down_is_not_fatal(self):
        import urllib.error
        with mock.patch.object(astral, "fetch", side_effect=urllib.error.URLError("refusé")):
            self.assertEqual(astral.run_once(CFG), 0)

    def test_token_and_port_come_from_the_kira_env_file(self):
        Path(self.tmp.name, ".env").write_text("ASTRAL_TOKEN=abc\nKIRA_PORT=9000\n", encoding="utf-8")
        cfg = astral.settings()
        self.assertEqual((cfg["token"], cfg["port"]), ("abc", 9000))

    def test_spoken_text_is_bounded(self):
        text = astral.spoken_text({"title": "Titre", "body": "x" * 1000})
        self.assertTrue(text.startswith("Titre. "))
        self.assertEqual(len(text), astral.MAX_SPOKEN_CHARS)


if __name__ == "__main__":
    unittest.main()
