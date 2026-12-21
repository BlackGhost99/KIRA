"""Reconnaissance de ton visage : locale, par empreintes (jamais de photo gardée), jamais une preuve d'identité."""
import base64
import os
import unittest
from unittest import mock

from app import agent, backup, face
from app.db import get_db
from tests.helpers import KiraTestCase, ScriptedProvider, call, use_router
from tests.test_api import ApiTestCase

JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"0" * 64
IMAGE = {"mime": "image/jpeg", "b64": base64.b64encode(JPEG_BYTES).decode()}


def vec(i: int, noise: float = 0.0) -> list[float]:
    """Empreinte de 128 nombres : un axe dominant par « personne »."""
    v = [noise] * 128
    v[i] = 1.0
    return v


def seen(vector, faces=1, quality=0.95):
    return mock.patch.object(face, "_embed", return_value=(vector, faces, quality))


class FaceStoreTests(KiraTestCase):
    def test_enroll_keeps_embeddings_not_photos_and_audits_without_content(self):
        with seen(vec(0)):
            self.assertEqual(face.enroll(JPEG_BYTES)["enrolled"], 1)
        stored = get_db().kv_get(face.TEMPLATES_KEY)
        self.assertNotIn(IMAGE["b64"], stored)
        self.assertEqual(len(face.templates()[0]["v"]), 128)
        rows = get_db().q("SELECT details FROM audit WHERE action = 'face_enroll'")
        self.assertEqual(len(rows), 1)
        self.assertNotIn("0.0", rows[0]["details"])          # ni l'empreinte ni l'image dans le journal

    def test_identify_matches_the_enrolled_face_and_rejects_another(self):
        with seen(vec(0)):
            face.enroll(JPEG_BYTES)
        with seen(vec(0, noise=0.01)):
            r = face.identify(JPEG_BYTES)
        self.assertTrue(r["match"])
        self.assertGreater(r["score"], face.MATCH_THRESHOLD)
        with seen(vec(1)):
            r = face.identify(JPEG_BYTES)
        self.assertFalse(r["match"])

    def test_identify_without_enrollment_says_nothing_about_identity(self):
        with seen(vec(0)):
            r = face.identify(JPEG_BYTES)
        self.assertEqual((r["faces"], r["enrolled"], r["match"], r["score"]), (1, 0, None, None))

    def test_no_face_gives_no_match(self):
        with seen(vec(0)):
            face.enroll(JPEG_BYTES)
        with seen(None, faces=0, quality=0.0):
            r = face.identify(JPEG_BYTES)
        self.assertEqual((r["faces"], r["match"]), (0, None))

    def test_enroll_refuses_no_face_several_faces_and_a_different_person(self):
        with seen(None, faces=0, quality=0.0), self.assertRaises(face.FaceError):
            face.enroll(JPEG_BYTES)
        with seen(vec(0), faces=2), self.assertRaises(face.FaceError):
            face.enroll(JPEG_BYTES)
        with seen(vec(0)):
            face.enroll(JPEG_BYTES)
        with seen(vec(1)), self.assertRaises(face.FaceError) as ctx:
            face.enroll(JPEG_BYTES)
        self.assertIn("oublie mon visage", str(ctx.exception))
        self.assertEqual(len(face.templates()), 1)

    def test_only_the_last_poses_are_kept(self):
        for _ in range(face.MAX_TEMPLATES + 3):
            with seen(vec(0, noise=0.02)):
                face.enroll(JPEG_BYTES)
        self.assertEqual(len(face.templates()), face.MAX_TEMPLATES)

    def test_forget_erases_everything_and_is_audited(self):
        with seen(vec(0)):
            face.enroll(JPEG_BYTES)
        self.assertEqual(face.forget(), 1)
        self.assertEqual(face.templates(), [])
        self.assertEqual(get_db().kv_get(face.TEMPLATES_KEY), "")
        self.assertEqual(len(get_db().q("SELECT 1 FROM audit WHERE action = 'face_forget'")), 1)

    def test_templates_never_leave_in_backups(self):
        self.assertNotIn(face.TEMPLATES_KEY, backup.KV_KEYS)

    def test_corrupted_template_data_is_ignored(self):
        get_db().kv_set(face.TEMPLATES_KEY, '[{"v": [1, 2]}, "x", {"v": "pas une liste"}]')
        self.assertEqual(face.templates(), [])


class FaceModelFilesTests(KiraTestCase):
    def test_a_tampered_model_is_refused(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"KIRA_HOME": home}):
            models = Path(home) / "models"
            models.mkdir()
            for spec in face.MODELS.values():
                (models / spec["file"]).write_bytes(b"pas le vrai modele")
            self.assertIsNone(face._model_path("detector"))
            self.assertIsNone(face._model_path("recognizer"))
            if face._cv2() is not None:
                self.assertFalse(face.status()["available"])
                with self.assertRaises(face.FaceError) as ctx:
                    face._load_engine()
                self.assertEqual(ctx.exception.status, 503)

    def test_pinned_hashes_look_like_sha256(self):
        for spec in face.MODELS.values():
            self.assertRegex(spec["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(spec["url"].startswith("https://"))


class FaceNoteTests(KiraTestCase):
    READY = {"available": True, "opencv": True, "models": True, "enrolled": 1}

    def test_note_is_empty_when_nothing_is_enrolled(self):
        with mock.patch.object(face, "status", return_value={**self.READY, "enrolled": 0}):
            self.assertEqual(face.note_for(JPEG_BYTES), "")

    def test_note_tells_match_and_warns_it_is_not_proof(self):
        with seen(vec(0)):
            face.enroll(JPEG_BYTES)
        with mock.patch.object(face, "status", return_value=self.READY), seen(vec(0)):
            note = face.note_for(JPEG_BYTES)
        self.assertIn("correspond au visage", note)
        self.assertIn("pas une preuve", note)

    def test_note_tells_no_match_without_accusing(self):
        with seen(vec(0)):
            face.enroll(JPEG_BYTES)
        with mock.patch.object(face, "status", return_value=self.READY), seen(vec(1)):
            note = face.note_for(JPEG_BYTES)
        self.assertIn("ne correspond PAS", note)
        self.assertIn("sans accuser", note)


class AgentFaceTests(KiraTestCase):
    def test_look_turn_gets_the_local_recognition_note(self):
        provider = ScriptedProvider(["Oui, c'est bien toi."])
        use_router(provider)
        with mock.patch.object(face, "note_for", return_value="Reconnaissance faciale LOCALE : test"):
            events = list(agent.run_turn(None, "Kira, regarde-moi", image=IMAGE))
        self.assertEqual(events[-1]["type"], "message")
        self.assertTrue(any("Reconnaissance faciale LOCALE" in part for part in provider.calls[0]["system"]))

    def test_recognition_failure_never_blocks_the_answer(self):
        provider = ScriptedProvider(["Je te vois."])
        use_router(provider)
        with mock.patch.object(face, "note_for", side_effect=RuntimeError("boum")):
            events = list(agent.run_turn(None, "regarde-moi", image=IMAGE))
        self.assertEqual(events[-1]["type"], "message")

    def test_plain_message_never_triggers_recognition(self):
        provider = ScriptedProvider(["Salut."])
        use_router(provider)
        with mock.patch.object(face, "note_for") as note:
            list(agent.run_turn(None, "salut"))
        note.assert_not_called()


class FaceRouteTests(ApiTestCase):
    def test_every_route_needs_the_owner(self):
        from app.main import app
        for method, path in (("GET", "/api/face"), ("DELETE", "/api/face"), ("POST", "/api/face/check"), ("POST", "/api/face/enroll")):
            self.assertEqual(call(app, method, path, {"image": IMAGE} if method == "POST" else None).status, 401, path)

    def test_status_route(self):
        r = self.api("GET", "/api/face")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.json()["enrolled"], 0)

    def test_check_and_enroll_round_trip_through_the_api(self):
        with seen(vec(0)):
            self.assertEqual(self.api("POST", "/api/face/enroll", {"image": IMAGE}).json()["enrolled"], 1)
            r = self.api("POST", "/api/face/check", {"image": IMAGE}).json()
        self.assertTrue(r["match"])
        self.assertEqual(self.api("DELETE", "/api/face").json(), {"forgotten": 1})

    def test_bad_image_is_refused_before_any_calculation(self):
        with mock.patch.object(face, "_embed") as embed:
            self.assertEqual(self.api("POST", "/api/face/check", {"image": {"mime": "image/gif", "b64": IMAGE["b64"]}}).status, 400)
            self.assertEqual(self.api("POST", "/api/face/check", {}).status, 400)
        embed.assert_not_called()

    def test_missing_models_answer_503_with_the_way_out(self):
        import tempfile
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"KIRA_HOME": home}):
            r = self.api("POST", "/api/face/check", {"image": IMAGE})
        self.assertEqual(r.status, 503)
        error = r.json()["error"]
        self.assertTrue("kira_face.py setup" in error or "requirements-face.txt" in error, error)


if __name__ == "__main__":
    unittest.main()
