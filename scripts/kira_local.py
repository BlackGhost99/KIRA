"""Lancement LOCAL de KIRA sur ton PC : le serveur tourne chez toi et appelle les API par Internet.

    python scripts/kira_local.py                       démarre le serveur (http://127.0.0.1:8765)
    python scripts/kira_local.py init                  crée le dossier de données et le fichier .env, sans démarrer
    python scripts/kira_local.py status                dit si le serveur répond
    python scripts/kira_local.py avatar                ouvre le visage de KIRA dans sa propre fenêtre (Edge ou Chrome)
    python scripts/kira_local.py pair-code             donne le code d'appairage de l'application Android
    python scripts/kira_local.py install-autostart     le serveur démarre à l'ouverture de la session Windows
    python scripts/kira_local.py remove-autostart      retire ce démarrage automatique

Tes données (base, journal, secrets) vivent dans un dossier HORS du dépôt et hors de OneDrive :
    Windows : %LOCALAPPDATA%\\KIRA      autres : ~/.kira      (changeable avec KIRA_HOME)
Ainsi ta mémoire privée ne part ni sur GitHub ni dans le cloud de OneDrive, et une base SQLite n'est pas
écrasée par la synchronisation. Les secrets se saisissent dans <dossier>/.env, jamais dans le code.
"""
from __future__ import annotations

import logging
import os
import secrets
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PORT = 8765
STARTUP_NAME = "KIRA.vbs"
ASTRAL_STARTUP_NAME = "KIRA-astral.vbs"

ENV_TEMPLATE = """# Réglages locaux de KIRA. Ce fichier reste sur ton PC : ne le partage pas et ne le mets pas sur GitHub.
OWNER_NAME=Brice
TIMEZONE=Africa/Libreville
OWNER_PASSWORD={password}
SECRET_KEY={secret}
CRON_TOKEN={cron}
ASTRAL_TOKEN={astral}
COOKIE_SECURE=false
DATABASE_URL=sqlite:///{db}

# Colle ta clé OpenAI ici (obtenue sur ton compte OpenAI), puis relance KIRA :
OPENAI_API_KEY=
LLM_PRIORITY=openai,anthropic,deepseek,gemini,groq,openrouter,ollama

# Plafonds de dépense (0 = désactivé). Voir .env.example pour le détail.
DAILY_TOKEN_BUDGET=1500000
AUTONOMY_TOKEN_BUDGET=400000
DAILY_BUDGET_USD=0
"""


def home() -> Path:
    explicit = os.environ.get("KIRA_HOME", "").strip()
    if explicit:
        return Path(explicit)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "KIRA"
    return Path.home() / ".kira"


def port() -> int:
    try:
        return int(os.environ.get("KIRA_PORT", DEFAULT_PORT))
    except ValueError:
        return DEFAULT_PORT


def ensure_home(base: Path) -> tuple[Path, bool]:
    """Crée le dossier et le .env au premier lancement ; renvoie (chemin du .env, vient d'être créé)."""
    base.mkdir(parents=True, exist_ok=True)
    env = base / ".env"
    if env.exists():
        if "ASTRAL_TOKEN=" not in env.read_text(encoding="utf-8"):  # installation créée avant l'ajout de la présence astrale
            with env.open("a", encoding="utf-8") as fh:
                fh.write(f"\nASTRAL_TOKEN={secrets.token_urlsafe(24)}\n")
        return env, False
    env.write_text(ENV_TEMPLATE.format(
        password=secrets.token_urlsafe(12), secret=secrets.token_urlsafe(48), cron=secrets.token_urlsafe(24),
        astral=secrets.token_urlsafe(24),
        db=(base / "kira.db").as_posix()), encoding="utf-8")
    try:
        os.chmod(env, 0o600)
    except OSError:
        pass
    return env, True


def configure(base: Path) -> Path:
    env, created = ensure_home(base)
    os.environ.setdefault("KIRA_NO_DOTENV", "1")  # seul le .env du dossier de données compte
    sys.path.insert(0, str(ROOT))
    from app import config  # noqa: PLC0415 (import tardif voulu : il lit l'environnement)
    config.load_dotenv(env)
    config.reload_settings()
    if created:
        print(f"Premier lancement : fichier de réglages créé -> {env}")
        print("Ouvre-le, lis ton mot de passe (OWNER_PASSWORD) et colle ta clé dans OPENAI_API_KEY.")
    return env


def server_host() -> str:
    """Adresse sur laquelle le serveur écoute : KIRA_HOST (environnement ou .env), sinon ce PC seulement."""
    value = os.environ.get("KIRA_HOST", "").strip()
    env = home() / ".env"
    if not value and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("KIRA_HOST="):
                value = line.split("=", 1)[1].strip().strip("\"'")
    return value or "127.0.0.1"


def local_url() -> str:
    """Adresse pour joindre le serveur depuis ce PC (0.0.0.0 se joint par 127.0.0.1)."""
    host = server_host()
    return f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port()}"


def run() -> int:
    base = home()
    configure(base)
    log = base / "kira.log"
    handlers: list[logging.Handler] = [logging.FileHandler(log, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    import uvicorn  # noqa: PLC0415
    host = server_host()
    logging.getLogger("kira").info("KIRA démarre sur http://%s:%d (données : %s)", host, port(), base)
    uvicorn.run("app.main:app", host=host, port=port(), log_level="info", log_config=None)
    return 0


def status() -> int:
    url = f"{local_url()}/healthz"
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:  # noqa: S310 (adresse locale fixe)
            print(f"KIRA répond ({resp.status}) sur {url}")
            return 0
    except (urllib.error.URLError, OSError) as exc:
        print(f"KIRA ne répond pas sur {url} : {exc}")
        return 1


def browser_path() -> Path | None:
    """Edge (présent sur Windows 11) ou Chrome : ils savent ouvrir une page en fenêtre d'application, sans barre d'adresse."""
    roots = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    suffixes = [Path("Microsoft/Edge/Application/msedge.exe"), Path("Google/Chrome/Application/chrome.exe")]
    for suffix in suffixes:
        for root in filter(None, roots):
            candidate = Path(root) / suffix
            if candidate.exists():
                return candidate
    return None


def avatar_command(browser: Path, url: str) -> list[str]:
    # Profil dédié : la fenêtre de KIRA garde sa propre session et ses autorisations micro.
    profile = home() / "avatar-profile"
    return [str(browser), f"--app={url}", f"--user-data-dir={profile}", "--window-size=520,720", "--no-first-run",
            "--use-fake-ui-for-media-stream" if os.environ.get("KIRA_AUTO_MIC") == "1" else "--disable-features=Translate"]


def open_avatar() -> int:
    import subprocess  # noqa: PLC0415
    if status() != 0:
        print("Démarre d'abord KIRA : python scripts/kira_local.py")
        return 1
    browser = browser_path()
    if browser is None:
        print(f"Ni Edge ni Chrome trouvés. Ouvre {local_url()}/avatar.html dans ton navigateur.")
        return 1
    subprocess.Popen(avatar_command(browser, f"{local_url()}/avatar.html"))
    return 0


def pair_code() -> int:
    """Code à saisir dans l'application Android pour l'appairer à CE serveur (valable quelques minutes, une seule fois)."""
    configure(home())
    from app import db, devices  # noqa: PLC0415
    db.init_db()
    info = devices.create_pair_code()
    print(f"Code d'appairage : {info['code']}   (valable {info['expires_in'] // 60} minutes, une seule utilisation)")
    host = server_host()
    if host in ("127.0.0.1", "localhost"):
        print("Le serveur n'écoute que sur ce PC : pour que le téléphone l'atteigne, relance-le avec KIRA_HOST=<adresse du PC sur ton réseau Wi-Fi ou Tailscale>.")
    return 0


def startup_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if os.name != "nt" or not appdata:
        raise SystemExit("Le démarrage automatique est géré seulement sous Windows (dossier Démarrage).")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def launcher_text(python: Path, script: Path, args: str = "run") -> str:
    """Petit script Windows qui lance un programme sans fenêtre (le journal du serveur est dans kira.log)."""
    command = f'""{python}"" ""{script}"" {args}'  # guillemets doublés : syntaxe d'une chaîne VBScript
    return f'Set shell = CreateObject("WScript.Shell")\r\nshell.Run "{command}", 0, False\r\n'


def install_autostart() -> int:
    folder = startup_dir()
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    python = pythonw if pythonw.exists() else Path(sys.executable)
    ensure_home(home())
    launchers = {STARTUP_NAME: Path(__file__).resolve(), ASTRAL_STARTUP_NAME: ROOT / "astral" / "kira_astral.py"}
    for name, script in launchers.items():
        (folder / name).write_text(launcher_text(python, script), encoding="utf-8")
        print(f"Démarrage automatique installé : {folder / name}")
    print("Le serveur et la voix de KIRA se lanceront à la prochaine ouverture de session.")
    return 0


def remove_autostart() -> int:
    removed = False
    for name in (STARTUP_NAME, ASTRAL_STARTUP_NAME):
        target = startup_dir() / name
        if target.exists():
            target.unlink()
            print(f"Démarrage automatique retiré : {target}")
            removed = True
    if not removed:
        print("Aucun démarrage automatique à retirer.")
    return 0


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "run"
    if command == "run":
        return run()
    if command == "init":
        configure(home())
        print(f"Dossier de données : {home()}")
        return 0
    if command == "status":
        return status()
    if command == "pair-code":
        return pair_code()
    if command == "avatar":
        return open_avatar()
    if command == "install-autostart":
        return install_autostart()
    if command == "remove-autostart":
        return remove_autostart()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
