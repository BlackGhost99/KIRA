"""Lancement LOCAL de KIRA sur ton PC : le serveur tourne chez toi et appelle les API par Internet.

    python scripts/kira_local.py                       démarre le serveur (http://127.0.0.1:8765)
    python scripts/kira_local.py init                  crée le dossier de données et le fichier .env, sans démarrer
    python scripts/kira_local.py status                dit si le serveur répond
    python scripts/kira_local.py avatar                ouvre le visage de KIRA dans sa propre fenêtre (Edge ou Chrome)
    python scripts/kira_local.py pair-code             donne le code d'appairage de l'application Android
    python scripts/kira_local.py accept-control        accepte la licence : KIRA a le contrôle total de tes appareils appairés
    python scripts/kira_local.py set-passphrase        choisis ton passe de sécurité (haché, jamais en clair)
    python scripts/kira_local.py free-on [--hours 24]  MODE LIBRE : suppression libre aussi, pour une durée limitée (passe demandé)
    python scripts/kira_local.py free-off              ferme le mode libre
    python scripts/kira_local.py kill                  INTERRUPTEUR D'ARRÊT (sans mot de passe) : tout se coupe
    python scripts/kira_local.py resume                reprend après l'interrupteur
    python scripts/kira_local.py install-killswitch    raccourci bureau « KIRA - ARRET » (Ctrl+Alt+K)
    python scripts/kira_local.py revoke-control        reprend la main : KIRA te redemande l'accord pour agir
    python scripts/kira_local.py install-autostart     le serveur démarre à l'ouverture de la session Windows
    python scripts/kira_local.py remove-autostart      retire ce démarrage automatique

Tes données (base, journal, secrets) vivent dans un dossier HORS du dépôt et hors de OneDrive :
    Windows : %LOCALAPPDATA%\\KIRA      autres : ~/.kira      (changeable avec KIRA_HOME)
Ainsi ta mémoire privée ne part ni sur GitHub ni dans le cloud de OneDrive, et une base SQLite n'est pas
écrasée par la synchronisation. Les secrets se saisissent dans <dossier>/.env, jamais dans le code.
"""
from __future__ import annotations

import json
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


CONTROL_CATEGORIES = ("monitor", "fs_read", "fs_write", "exec", "screen", "input")  # tout, sauf la suppression (voir ci-dessous)

LICENSE = """
LICENCE DE CONTRÔLE : KIRA SUR TES APPAREILS

En acceptant, tu confies à KIRA le contrôle de tes appareils appairés, sans qu'elle te demande ton accord
à chaque action : surveiller la machine, lire et écrire des fichiers, lancer des commandes, voir l'écran,
piloter la souris et le clavier. C'est une de ses forces principales, et c'est ton choix.

Ce qui reste, parce que c'est ta protection et pas une limite pour elle :
  - la suppression de fichiers passe toujours par la corbeille de KIRA, restaurable, et garde ta confirmation ;
  - ce que KIRA lit sur le web ne peut pas, à lui seul, déclencher une action : elle te redemande dans ce cas ;
  - chaque action est écrite dans le journal, et tu peux tout couper : « Pause » dans le panneau des appareils,
    ou « python core/kira_core.py pause » sur le PC ;
  - ton accord se retire quand tu veux (« python scripts/kira_local.py revoke-control »).
"""


def control_policy(mode: str = "auto") -> dict:
    """Règle envoyée au serveur pour chaque appareil : tous les pouvoirs sur « auto » (ou « ask » pour reprendre la main)."""
    return {category: mode for category in CONTROL_CATEGORIES}


def set_control(mode: str) -> int:
    """Applique la règle à tous les appareils. Demande le mot de passe à toi, dans le terminal : je ne le fais jamais à ta place."""
    import getpass  # noqa: PLC0415
    import http.cookiejar  # noqa: PLC0415
    if not sys.stdin or not sys.stdin.isatty():
        print("Cette commande se lance à la main, dans un terminal : elle te demande ton mot de passe.")
        return 1
    if mode == "auto":
        print(LICENSE)
        if input("Pour accepter, tape J'ACCEPTE : ").strip().upper() != "J'ACCEPTE":
            print("Rien n'a changé.")
            return 1
    password = getpass.getpass("Ton mot de passe KIRA (OWNER_PASSWORD) : ")
    base = f"http://127.0.0.1:{port()}"
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None,
                                         {"Content-Type": "application/json", "X-KIRA-CSRF": "1"}, method=method)
        with opener.open(request, timeout=30) as resp:  # noqa: S310 (adresse locale)
            return json.load(resp)

    try:
        call("POST", "/api/auth/login", {"password": password})
        call("POST", "/api/auth/reauth", {"password": password})
        listed = call("GET", "/api/devices")
        for device in listed.get("devices", listed):
            call("PATCH", f"/api/devices/{device['id']}", {"policy": control_policy(mode)})
            print(f"  {device['name']} : {'contrôle total accordé' if mode == 'auto' else 'tes accords sont de retour'}")
    except urllib.error.HTTPError as exc:
        print("Refusé par le serveur (mot de passe incorrect ?) :", exc.code)
        return 1
    except (urllib.error.URLError, OSError) as exc:
        print("KIRA ne répond pas :", exc)
        return 1
    print("Fait." if mode == "auto" else "Fait : KIRA te redemande l'accord pour écrire, lancer, voir l'écran et piloter.")
    return 0


def _env_value(name: str) -> str:
    env = home() / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def _core_script() -> Path:
    return Path.home() / ".kira-core" / "kira_core.py"


def kill_switch() -> int:
    """INTERRUPTEUR D'ARRÊT. Sans mot de passe, depuis ce PC : ferme le mode libre, met tous les appareils en pause et met le
    cœur de ce PC en pause locale (même si le serveur ne répond plus). Lancé aussi par le raccourci Ctrl+Alt+K."""
    import subprocess  # noqa: PLC0415
    notes = []
    try:
        request = urllib.request.Request(f"http://127.0.0.1:{port()}/api/freemode/kill", b"{}",
                                         {"X-Astral-Token": _env_value("ASTRAL_TOKEN"), "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=8) as resp:  # noqa: S310 (adresse locale)
            notes.append("mode libre fermé, tous les appareils en pause" if resp.status == 200 else f"serveur : {resp.status}")
    except (urllib.error.URLError, OSError) as exc:
        notes.append(f"serveur injoignable ({exc})")
    core = _core_script()
    if core.exists():
        try:
            subprocess.run([sys.executable, str(core), "pause"], capture_output=True, timeout=20, check=False)
            notes.append("cœur du PC en pause")
        except (OSError, subprocess.SubprocessError) as exc:
            notes.append(f"cœur : {exc}")
    text = "KIRA est arrêtée : " + " ; ".join(notes) + ".\nPour la reprendre : kira_local.py resume"
    print(text)
    if os.name == "nt" and sys.stdout is None:  # lancé par le raccourci (pythonw, sans console) : une fenêtre confirme l'arrêt
        try:
            import ctypes  # noqa: PLC0415
            ctypes.windll.user32.MessageBoxW(0, text, "KIRA : arrêt d'urgence", 0x40)
        except Exception:  # noqa: BLE001
            pass
    return 0


def _owner_session(password: str):
    import http.cookiejar  # noqa: PLC0415
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(f"http://127.0.0.1:{port()}" + path, json.dumps(body).encode() if body is not None else None,
                                         {"Content-Type": "application/json", "X-KIRA-CSRF": "1"}, method=method)
        with opener.open(request, timeout=30) as resp:  # noqa: S310 (adresse locale)
            return json.load(resp)

    call("POST", "/api/auth/login", {"password": password})
    call("POST", "/api/auth/reauth", {"password": password})
    return call


def _interactive(action) -> int:
    import getpass  # noqa: PLC0415
    if not sys.stdin or not sys.stdin.isatty():
        print("Cette commande se lance à la main, dans un terminal : elle te demande tes mots de passe.")
        return 1
    try:
        return action(getpass.getpass)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc).get("error", "")
        except (ValueError, OSError):
            detail = ""
        print("Refusé :", detail or f"code {exc.code} (mot de passe incorrect ?)")
        return 1
    except (urllib.error.URLError, OSError) as exc:
        print("KIRA ne répond pas :", exc)
        return 1


def set_passphrase() -> int:
    def action(ask) -> int:
        call = _owner_session(ask("Ton mot de passe KIRA (OWNER_PASSWORD) : "))
        status = call("GET", "/api/freemode")
        current = ask("Passe de sécurité actuel : ") if status.get("configured") else ""
        new = ask("Nouveau passe de sécurité (10 caractères minimum, que toi tu connais) : ")
        if new != ask("Retape-le : "):
            print("Les deux saisies diffèrent. Rien n'a changé.")
            return 1
        call("POST", "/api/freemode/passphrase", {"passphrase": new, "current": current})
        print("Passe enregistré (haché : personne ne peut le relire, pas même moi). Mode libre : python scripts/kira_local.py free-on")
        return 0
    return _interactive(action)


def free_on(hours: float) -> int:
    def action(ask) -> int:
        call = _owner_session(ask("Ton mot de passe KIRA (OWNER_PASSWORD) : "))
        out = call("POST", "/api/freemode/activate", {"passphrase": ask("Passe de sécurité : "), "hours": hours})
        print(f"MODE LIBRE OUVERT jusqu'à {out.get('until')} (UTC). Il se referme tout seul. Interrupteur : Ctrl+Alt+K ou kira_local.py kill")
        return 0
    return _interactive(action)


def free_off() -> int:
    def action(ask) -> int:
        _owner_session(ask("Ton mot de passe KIRA (OWNER_PASSWORD) : "))("POST", "/api/freemode/deactivate", {})
        print("Mode libre fermé.")
        return 0
    return _interactive(action)


def resume() -> int:
    """Reprend après l'interrupteur : lève la pause générale (ton mot de passe est demandé) et la pause du cœur de ce PC."""
    import subprocess  # noqa: PLC0415

    def action(ask) -> int:
        _owner_session(ask("Ton mot de passe KIRA (OWNER_PASSWORD) : "))("POST", "/api/devices/pause-all", {"paused": False})
        core = _core_script()
        if core.exists():
            subprocess.run([sys.executable, str(core), "resume"], capture_output=True, timeout=20, check=False)
        print("KIRA a repris. (Le mode libre reste fermé : free-on pour le rouvrir.)")
        return 0
    return _interactive(action)


def install_killswitch() -> int:
    """Raccourci sur le bureau « KIRA : ARRÊT » avec la touche Ctrl+Alt+K (fonctionne sans ouvrir de fenêtre)."""
    import subprocess  # noqa: PLC0415
    if os.name != "nt":
        print("Raccourci disponible sur Windows seulement : lance « kira_local.py kill » depuis un raccourci de ton système.")
        return 1
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    # Le bureau change de nom et d'endroit selon la langue et OneDrive (ex. « OneDrive\\Bureau ») : on le demande à Windows.
    script = ('$d=[Environment]::GetFolderPath("Desktop");$f=Join-Path $d "KIRA - ARRET.lnk";'
              '$s=(New-Object -ComObject WScript.Shell).CreateShortcut($f);'
              f'$s.TargetPath="{pythonw if pythonw.exists() else sys.executable}";'
              f"$s.Arguments='\"{Path(__file__).resolve()}\" kill';$s.Hotkey=\"CTRL+ALT+K\";"
              '$s.Description="Interrupteur d arret de KIRA";$s.Save();Write-Output $f')
    result = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print("Raccourci non créé :", result.stderr.strip()[:300])
        return 1
    print(f"Raccourci créé : {result.stdout.strip()}  (touche Ctrl+Alt+K, ou double-clic)")
    return 0


def listen_addresses(host: str) -> list[str]:
    """Adresses où le serveur écoute. Sur une adresse privée (Tailscale), il écoute aussi sur ce PC lui-même (127.0.0.1) :
    le cœur de KIRA et la voix du PC s'y connectent sans réseau, et le cœur n'accepte le HTTP simple que sur cette adresse."""
    if host in ("127.0.0.1", "localhost", "::1", "0.0.0.0", ""):
        return [host or "127.0.0.1"]
    return [host, "127.0.0.1"]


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
    addresses = listen_addresses(host)
    if len(addresses) == 1:
        uvicorn.run("app.main:app", host=host, port=port(), log_level="info", log_config=None)
        return 0
    import socket  # noqa: PLC0415
    sockets = []
    for address in addresses:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind((address, port()))
        sockets.append(sock)
    config = uvicorn.Config("app.main:app", host=host, port=port(), log_level="info", log_config=None)
    uvicorn.Server(config).run(sockets=sockets)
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
    cmd = [str(browser), f"--app={url}", f"--user-data-dir={profile}", "--window-size=520,720", "--no-first-run",
           "--use-fake-ui-for-media-stream" if os.environ.get("KIRA_AUTO_MIC") == "1" else "--disable-features=Translate"]
    origin = url.rsplit("/", 1)[0]
    if "127.0.0.1" not in origin and "localhost" not in origin:
        # Le micro n'est permis que sur une adresse « sûre » : http://localhost l'est, pas http://100.x.y.z (Tailscale).
        # Cette fenêtre dédiée (profil à part) traite l'adresse de KIRA comme sûre.
        cmd.append(f"--unsafely-treat-insecure-origin-as-secure={origin}")
    return cmd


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
    if command == "kill":
        return kill_switch()
    if command == "set-passphrase":
        return set_passphrase()
    if command == "free-on":
        hours = 24.0
        if len(argv) > 3 and argv[2] == "--hours":
            try:
                hours = float(argv[3])
            except ValueError:
                print("Durée illisible : free-on --hours 24")
                return 1
        return free_on(hours)
    if command == "free-off":
        return free_off()
    if command == "resume":
        return resume()
    if command == "install-killswitch":
        return install_killswitch()
    if command == "accept-control":
        return set_control("auto")
    if command == "revoke-control":
        return set_control("ask")
    if command == "install-autostart":
        return install_autostart()
    if command == "remove-autostart":
        return remove_autostart()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
