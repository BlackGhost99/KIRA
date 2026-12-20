"""Lancement local : dossier de données hors du dépôt, secrets générés, démarrage automatique Windows."""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "kira_local.py"
if not SCRIPT.exists():  # la copie de travail des tests d'évolution ne contient pas scripts/
    raise unittest.SkipTest("scripts/kira_local.py absent de cette copie")
spec = importlib.util.spec_from_file_location("kira_local", SCRIPT)
kira_local = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kira_local)


class LocalLaunchTests(unittest.TestCase):
    def test_home_can_be_overridden(self):
        with mock.patch.dict(os.environ, {"KIRA_HOME": "/tmp/mon-kira"}):
            self.assertEqual(kira_local.home(), Path("/tmp/mon-kira"))

    def test_first_run_creates_env_with_private_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            env, created = kira_local.ensure_home(Path(d) / "KIRA")
            self.assertTrue(created)
            text = env.read_text(encoding="utf-8")
            self.assertIn("COOKIE_SECURE=false", text)
            self.assertIn("OPENAI_API_KEY=\n", text)  # la clé reste à saisir par le propriétaire
            self.assertNotIn("{", text)  # aucun champ du modèle oublié
            values = dict(l.split("=", 1) for l in text.splitlines() if "=" in l and not l.startswith("#"))
            self.assertGreaterEqual(len(values["SECRET_KEY"]), 40)
            self.assertNotEqual(values["SECRET_KEY"], values["CRON_TOKEN"])
            self.assertTrue(values["DATABASE_URL"].startswith("sqlite:///"))
            self.assertIn("KIRA", values["DATABASE_URL"])

    def test_second_run_never_overwrites_the_env(self):
        with tempfile.TemporaryDirectory() as d:
            env, _ = kira_local.ensure_home(Path(d))
            env.write_text("OPENAI_API_KEY=déjà-saisie\nASTRAL_TOKEN=garde-moi\n", encoding="utf-8")
            again, created = kira_local.ensure_home(Path(d))
            self.assertFalse(created)
            self.assertEqual(again.read_text(encoding="utf-8"), "OPENAI_API_KEY=déjà-saisie\nASTRAL_TOKEN=garde-moi\n")

    def test_old_env_without_astral_token_gets_one(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".env").write_text("OWNER_NAME=Brice\n", encoding="utf-8")
            kira_local.ensure_home(Path(d))
            self.assertIn("ASTRAL_TOKEN=", (Path(d) / ".env").read_text(encoding="utf-8"))

    def test_new_env_has_an_astral_token(self):
        with tempfile.TemporaryDirectory() as d:
            text = kira_local.ensure_home(Path(d))[0].read_text(encoding="utf-8")
            self.assertRegex(text, r"ASTRAL_TOKEN=\S{20,}")

    def test_two_installations_get_different_secrets(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            one = kira_local.ensure_home(Path(a))[0].read_text(encoding="utf-8")
            two = kira_local.ensure_home(Path(b))[0].read_text(encoding="utf-8")
            self.assertNotEqual(one, two)

    def test_launcher_runs_hidden_and_quotes_paths_with_spaces(self):
        text = kira_local.launcher_text(Path(r"C:\Mes Programmes\pythonw.exe"), Path(r"C:\One Drive\kira_local.py"))
        self.assertIn('shell.Run "', text)
        self.assertIn('""C:\\Mes Programmes\\pythonw.exe""', text)
        self.assertIn('""C:\\One Drive\\kira_local.py"" run"', text)
        self.assertTrue(text.rstrip().endswith(", 0, False"))  # fenêtre cachée, sans attendre

    def test_avatar_opens_in_its_own_app_window_with_a_dedicated_profile(self):
        with tempfile.TemporaryDirectory() as data, mock.patch.dict(os.environ, {"KIRA_HOME": data}):
            cmd = kira_local.avatar_command(Path(r"C:\Edge\msedge.exe"), "http://127.0.0.1:8765/avatar.html")
            self.assertIn("--app=http://127.0.0.1:8765/avatar.html", cmd)
            self.assertTrue(any(c.startswith("--user-data-dir=") and "avatar-profile" in c for c in cmd))

    def test_avatar_window_allows_the_mic_on_the_tailscale_address_only(self):
        with tempfile.TemporaryDirectory() as data, mock.patch.dict(os.environ, {"KIRA_HOME": data}):
            local = kira_local.avatar_command(Path("e.exe"), "http://127.0.0.1:8765/avatar.html")
            self.assertFalse(any("insecure-origin" in c for c in local))
            tail = kira_local.avatar_command(Path("e.exe"), "http://100.91.144.47:8765/avatar.html")
            self.assertIn("--unsafely-treat-insecure-origin-as-secure=http://100.91.144.47:8765", tail)

    def test_private_address_also_listens_on_this_pc(self):
        self.assertEqual(kira_local.listen_addresses("100.91.144.47"), ["100.91.144.47", "127.0.0.1"])
        self.assertEqual(kira_local.listen_addresses("127.0.0.1"), ["127.0.0.1"])
        self.assertEqual(kira_local.listen_addresses("0.0.0.0"), ["0.0.0.0"])

    def test_control_license_grants_everything_except_deletion(self):
        policy = kira_local.control_policy()
        self.assertEqual(set(policy.values()), {"auto"})
        self.assertNotIn("fs_delete", policy)               # la suppression garde la corbeille et ton accord
        from app import devices
        self.assertEqual(set(policy), set(devices.DEFAULT_POLICY) - devices.NEVER_AUTO)  # rien d'autre n'est oublié
        self.assertEqual(set(kira_local.control_policy("ask").values()), {"ask"})

    def test_control_command_never_runs_without_a_human_at_the_terminal(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=False):
            self.assertEqual(kira_local.set_control("auto"), 1)

    def test_free_mode_commands_never_run_without_a_human_at_the_terminal(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=False):
            for command in (kira_local.set_passphrase, kira_local.free_off, kira_local.resume):
                self.assertEqual(command(), 1)
            self.assertEqual(kira_local.free_on(24), 1)

    def test_kill_switch_reports_even_when_the_server_is_down(self):
        with tempfile.TemporaryDirectory() as data, mock.patch.dict(os.environ, {"KIRA_HOME": data, "KIRA_PORT": "1"}):
            with mock.patch.object(kira_local, "_core_script", return_value=Path(data, "absent.py")):
                self.assertEqual(kira_local.kill_switch(), 0)  # ne lève jamais : l'arrêt d'urgence doit toujours aboutir

    def test_avatar_refuses_politely_when_the_server_is_off(self):
        with mock.patch.object(kira_local, "status", return_value=1):
            self.assertEqual(kira_local.open_avatar(), 1)

    def test_autostart_install_and_remove(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as data:
            startup = Path(d)
            with mock.patch.object(kira_local, "startup_dir", return_value=startup), \
                    mock.patch.dict(os.environ, {"KIRA_HOME": data}):
                self.assertEqual(kira_local.install_autostart(), 0)
                names = (kira_local.STARTUP_NAME, kira_local.ASTRAL_STARTUP_NAME)
                for name in names:  # le serveur ET la voix démarrent avec la session
                    self.assertTrue((startup / name).exists(), name)
                self.assertIn("kira_astral.py", (startup / kira_local.ASTRAL_STARTUP_NAME).read_text(encoding="utf-8"))
                self.assertEqual(kira_local.remove_autostart(), 0)
                for name in names:
                    self.assertFalse((startup / name).exists(), name)
                self.assertEqual(kira_local.remove_autostart(), 0)  # rien à retirer : pas d'erreur


if __name__ == "__main__":
    unittest.main()
