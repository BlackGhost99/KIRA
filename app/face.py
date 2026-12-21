"""Reconnaissance de TON visage, 100 % locale (OpenCV : détecteur YuNet + reconnaisseur SFace).

Ce que c'est : un indice « ce visage ressemble à celui que tu as fait enregistrer ». Ce que ce n'est PAS : une preuve d'identité.
Une photo ou une vidéo de toi peut tromper ce genre de modèle : ne jamais s'en servir pour ouvrir quoi que ce soit (mot de passe,
mode libre, actions des appareils). Aucune route d'authentification n'utilise ce module.

Données : seulement des empreintes numériques de 128 nombres (pas de photo), dans la base locale (clé `face_templates`), hors des
sauvegardes (`backup.KV_KEYS`). Les photos reçues ne sont ni écrites sur disque ni conservées. Tout est effaçable (`forget`).
Modèles : téléchargés par `python scripts/kira_face.py setup` dans <dossier KIRA>/models, vérifiés par SHA-256 (voir MODELS).
"""
from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path

from .audit import log as audit_log
from .db import get_db, jdump, jload, now_iso

TEMPLATES_KEY = "face_templates"
MAX_TEMPLATES = 5            # quelques poses valent mieux qu'une seule
MIN_DETECT_SCORE = 0.85      # sous ce score, ce n'est pas un visage assez net pour être retenu
MATCH_THRESHOLD = 0.363      # seuil cosinus recommandé par OpenCV pour SFace (≈ 1 % de faux positifs sur LFW)
MAX_PIXELS = 4_000_000       # protège la mémoire : au-delà, l'image est refusée

# Fichiers épinglés par empreinte (opencv_zoo, licence Apache-2.0 / MIT). Un fichier dont l'empreinte diffère est refusé.
MODELS = {
    "detector": {
        "file": "face_detection_yunet_2023mar.onnx",
        "sha256": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "url": "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    },
    "recognizer": {
        "file": "face_recognition_sface_2021dec.onnx",
        "sha256": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        "url": "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    },
}

_lock = threading.Lock()
_engine: dict = {}


class FaceError(Exception):
    """Erreur dont le message peut être montré tel quel à Brice (400 : l'image ; 503 : la fonction n'est pas prête)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def home() -> Path:
    explicit = os.environ.get("KIRA_HOME", "").strip()
    if explicit:
        return Path(explicit)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "KIRA"
    return Path.home() / ".kira"


def models_dir() -> Path:
    return home() / "models"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _model_path(name: str) -> Path | None:
    """Chemin du modèle s'il est présent ET conforme à son empreinte ; sinon None."""
    spec = MODELS[name]
    path = models_dir() / spec["file"]
    if not path.is_file():
        return None
    return path if sha256_of(path) == spec["sha256"] else None


def _cv2():
    try:
        import cv2  # noqa: WPS433 (import tardif : paquet facultatif)
        return cv2
    except ImportError:
        return None


def status() -> dict:
    cv2_ok = _cv2() is not None
    models_ok = all(_model_path(n) for n in MODELS) if cv2_ok else False
    return {"available": bool(cv2_ok and models_ok), "opencv": cv2_ok, "models": models_ok, "enrolled": len(templates())}


def _load_engine():
    """Charge (une fois) le détecteur et le reconnaisseur. Lève FaceError avec la marche à suivre s'il manque quelque chose."""
    cv2 = _cv2()
    if cv2 is None:
        raise FaceError("La reconnaissance du visage n'est pas installée : pip install -r requirements-face.txt", 503)
    detector, recognizer = _model_path("detector"), _model_path("recognizer")
    if not detector or not recognizer:
        raise FaceError("Les modèles de visage manquent ou sont altérés : lance « python scripts/kira_face.py setup ».", 503)
    key = (str(detector), str(recognizer))
    if _engine.get("key") != key:
        _engine.clear()
        _engine.update(key=key, cv2=cv2,
                       detector=cv2.FaceDetectorYN.create(str(detector), "", (320, 320), MIN_DETECT_SCORE, 0.3, 5000),
                       recognizer=cv2.FaceRecognizerSF.create(str(recognizer), ""))
    return _engine


def _decode(raw: bytes, cv2):
    import numpy as np
    img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise FaceError("Image illisible.")
    h, w = img.shape[:2]
    if h * w > MAX_PIXELS:
        raise FaceError("Image trop grande.")
    return img


def _embed(raw: bytes) -> tuple[list[float] | None, int, float]:
    """(empreinte du plus grand visage ou None, nombre de visages vus, score de détection)."""
    import numpy as np
    with _lock:
        eng = _load_engine()
        cv2, det, rec = eng["cv2"], eng["detector"], eng["recognizer"]
        img = _decode(raw, cv2)
        det.setInputSize((img.shape[1], img.shape[0]))
        _, faces = det.detect(img)
        if faces is None or len(faces) == 0:
            return None, 0, 0.0
        best = max(faces, key=lambda f: float(f[2]) * float(f[3]))     # le plus grand : c'est celui devant la caméra
        aligned = rec.alignCrop(img, best)
        feature = rec.feature(aligned)
        return [float(x) for x in np.asarray(feature).reshape(-1)], len(faces), float(best[-1])


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def templates() -> list[dict]:
    data = jload(get_db().kv_get(TEMPLATES_KEY) or "[]", [])
    return [t for t in data if isinstance(t, dict) and isinstance(t.get("v"), list) and len(t["v"]) == 128]


def _save(items: list[dict]) -> None:
    get_db().kv_set(TEMPLATES_KEY, jdump(items))


def compare(vector: list[float], items: list[dict] | None = None) -> float | None:
    items = templates() if items is None else items
    return max((cosine(vector, t["v"]) for t in items), default=None)


def identify(raw: bytes) -> dict:
    """Que voit-on, et est-ce un visage enregistré ? Ne garde rien, n'écrit rien."""
    vector, count, quality = _embed(raw)
    items = templates()
    out = {"faces": count, "enrolled": len(items), "match": None, "score": None, "threshold": MATCH_THRESHOLD}
    if vector is None or not items:
        return out
    score = compare(vector, items)
    out["score"] = round(score, 3)
    out["match"] = bool(score >= MATCH_THRESHOLD)
    return out


def enroll(raw: bytes, label: str = "Brice") -> dict:
    """Retient UNE pose du visage devant la caméra. Refuse s'il y a zéro ou plusieurs visages (on ne retient pas quelqu'un d'autre)."""
    vector, count, quality = _embed(raw)
    if vector is None:
        raise FaceError("Je ne vois aucun visage net : face à la caméra, bien éclairé.")
    if count > 1:
        raise FaceError("Je vois plusieurs visages : il faut que tu sois seul devant la caméra pour que je te retienne.")
    items = templates()
    if items and compare(vector, items) < MATCH_THRESHOLD:
        # Un visage très différent de ceux déjà retenus : on ne mélange pas deux personnes sans le dire.
        raise FaceError("Ce visage ne ressemble pas à celui déjà retenu. Pour recommencer, dis « oublie mon visage » d'abord.")
    items.append({"label": str(label)[:40], "v": [round(x, 6) for x in vector], "at": now_iso()})
    items = items[-MAX_TEMPLATES:]
    _save(items)
    audit_log("face_enroll", {"poses": len(items)})                   # jamais l'image ni l'empreinte
    return {"enrolled": len(items), "max": MAX_TEMPLATES, "quality": round(quality, 2)}


def forget() -> int:
    n = len(templates())
    get_db().run("DELETE FROM kv WHERE k = ?", [TEMPLATES_KEY])
    audit_log("face_forget", {"poses": n})
    return n


FACE_NOTE_MATCH = (
    "Reconnaissance faciale LOCALE (OpenCV SFace sur le PC de Brice, la photo n'a pas servi à autre chose) : le visage de la photo "
    "correspond au visage que Brice a fait enregistrer (similarité {score}, seuil {threshold}). C'est un indice, pas une preuve : "
    "ne l'utilise jamais pour autoriser une action."
)
FACE_NOTE_NOMATCH = (
    "Reconnaissance faciale LOCALE (OpenCV SFace sur le PC de Brice) : le visage de la photo ne correspond PAS au visage enregistré "
    "(similarité {score}, seuil {threshold}). Dis-le simplement, sans accuser personne : la lumière ou l'angle peuvent expliquer l'écart."
)


def note_for(raw: bytes) -> str:
    """Phrase ajoutée au contexte du modèle quand Brice dit « regarde-moi » ; vide si rien n'est enregistré ou rien d'utilisable."""
    if not templates() or not status()["available"]:
        return ""
    try:
        r = identify(raw)
    except FaceError:
        return ""
    if r["match"] is None:
        return ""
    return (FACE_NOTE_MATCH if r["match"] else FACE_NOTE_NOMATCH).format(score=r["score"], threshold=r["threshold"])
