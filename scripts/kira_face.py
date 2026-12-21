"""Reconnaissance de ton visage : installation des modèles et gestion de tes données.

    python scripts/kira_face.py setup     télécharge les deux modèles dans <dossier KIRA>/models et vérifie leur SHA-256
    python scripts/kira_face.py status    dit ce qui est prêt et combien de poses sont enregistrées
    python scripts/kira_face.py forget    efface tes empreintes de visage (demande une confirmation)

L'enregistrement de ton visage se fait depuis le visage de KIRA (bouton « Retenir mon visage »), pas d'ici.
Les empreintes (128 nombres par pose, jamais de photo) vivent dans la base locale, hors des sauvegardes.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from app import face  # noqa: E402


def setup() -> int:
    target = face.models_dir()
    target.mkdir(parents=True, exist_ok=True)
    for spec in face.MODELS.values():
        dest = target / spec["file"]
        if dest.is_file() and face.sha256_of(dest) == spec["sha256"]:
            print(f"déjà là et conforme : {dest.name}")
            continue
        print(f"téléchargement : {spec['file']} …")
        with tempfile.NamedTemporaryFile(dir=target, delete=False, suffix=".part") as tmp:
            tmp_path = Path(tmp.name)
            with requests.get(spec["url"], stream=True, timeout=60) as resp:
                resp.raise_for_status()
                for block in resp.iter_content(1 << 20):
                    tmp.write(block)
        if face.sha256_of(tmp_path) != spec["sha256"]:
            tmp_path.unlink(missing_ok=True)
            print(f"REFUSÉ : l'empreinte de {spec['file']} ne correspond pas à celle attendue. Rien n'a été installé.")
            return 1
        tmp_path.replace(dest)
        print(f"installé et vérifié : {dest.name}")
    print("Modèles prêts dans", target)
    return 0


def use_real_database() -> None:
    """Même base que le serveur local : <dossier KIRA>/kira.db, telle que l'écrit le .env (comme scripts/kira_local.py)."""
    from app import config
    env = face.home() / ".env"
    if env.is_file():
        config.load_dotenv(env)
        config.reload_settings()


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "setup":
        return setup()
    if cmd == "status":
        use_real_database()
        print(face.status())
        return 0
    if cmd == "forget":
        use_real_database()
        if input("Effacer toutes tes empreintes de visage ? Écris « oui » : ").strip().lower() != "oui":
            print("Rien n'a été effacé.")
            return 1
        print("Empreintes effacées :", face.forget())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
