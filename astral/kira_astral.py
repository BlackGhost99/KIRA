"""KIRA astral : la présence de KIRA sur ton PC. Elle t'annonce ce qu'elle a à dire, sans fenêtre de discussion.

    python astral/kira_astral.py run        écoute la boîte d'envoi du serveur local et annonce les messages
    python astral/kira_astral.py test       fait une annonce d'essai (notification + voix) sans le serveur
    python astral/kira_astral.py pause      se tait jusqu'à « resume » (les messages restent en attente chez KIRA)
    python astral/kira_astral.py resume     reprend les annonces

Stdlib seule. Sortant uniquement : ce programme interroge le serveur de KIRA SUR CETTE MACHINE (127.0.0.1) avec
un jeton dédié, et n'ouvre aucun port. La voix et la notification sont celles de Windows (aucune donnée ne part
sur Internet pour parler). Niveaux : « urgent » et « useful » sont dits à voix haute, « later » seulement affiché.
Heures calmes (par défaut 22 h - 7 h, réglable avec ASTRAL_QUIET="22-7") : notification sans voix.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

POLL_SECONDS = 15
MAX_SPOKEN_CHARS = 400
PS_SCRIPT = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Speech
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.Visible = $true
$n.ShowBalloonTip(10000, $env:KIRA_TITLE, $env:KIRA_BODY, [System.Windows.Forms.ToolTipIcon]::Info)
if ($env:KIRA_SPEAK -eq '1') {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  try { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::NotSet, [System.Speech.Synthesis.VoiceAge]::NotSet, 0, [System.Globalization.CultureInfo]::GetCultureInfo('fr-FR')) } catch {}
  $s.Speak($env:KIRA_SPOKEN)
} else { Start-Sleep -Seconds 8 }
$n.Dispose()
"""


def home() -> Path:
    explicit = os.environ.get("KIRA_HOME", "").strip()
    if explicit:
        return Path(explicit)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "KIRA"
    return Path.home() / ".kira"


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip("\"'")
    return values


def settings() -> dict:
    env = {**read_env(home() / ".env"), **{k: v for k, v in os.environ.items() if k.startswith(("ASTRAL_", "KIRA_"))}}
    return {"token": env.get("ASTRAL_TOKEN", ""), "port": int(env.get("KIRA_PORT", "8765") or 8765),
            "host": ("127.0.0.1" if env.get("KIRA_HOST", "") in ("", "0.0.0.0") else env["KIRA_HOST"]),
            "quiet": env.get("ASTRAL_QUIET", "22-7"), "voice": env.get("ASTRAL_VOICE", "1") not in ("0", "false", "non")}


def parse_quiet(text: str) -> tuple[int, int] | None:
    """« 22-7 » -> (22, 7). Renvoie None si désactivé ou illisible."""
    try:
        start, end = (int(x) % 24 for x in text.split("-", 1))
    except (ValueError, AttributeError):
        return None
    return None if start == end else (start, end)


def is_quiet(hour: int, quiet: tuple[int, int] | None) -> bool:
    if quiet is None:
        return False
    start, end = quiet
    return (start <= hour < end) if start < end else (hour >= start or hour < end)


def should_speak(level: str, hour: int, quiet_text: str, voice_on: bool) -> bool:
    return voice_on and level in ("urgent", "useful") and not is_quiet(hour, parse_quiet(quiet_text))


def paused() -> bool:
    return (home() / "astral.pause").exists()


def spoken_text(message: dict) -> str:
    text = message.get("title", "")
    if message.get("body"):
        text += ". " + message["body"]
    return text[:MAX_SPOKEN_CHARS]


def announce(message: dict, speak: bool) -> None:
    title, body = message.get("title", "KIRA"), message.get("body", "")
    if os.name != "nt":
        print(f"[{message.get('level', 'useful')}] {title} {body}".strip(), flush=True)
        return
    env = {**os.environ, "KIRA_TITLE": title[:60], "KIRA_BODY": (body or title)[:250],
           "KIRA_SPOKEN": spoken_text(message), "KIRA_SPEAK": "1" if speak else "0"}
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", PS_SCRIPT],
                   env=env, timeout=90, capture_output=True, check=False)


def fetch(port: int, token: str, host: str = "127.0.0.1") -> list[dict]:
    req = urllib.request.Request(f"http://{host}:{port}/api/astral/next", headers={"X-Astral-Token": token})
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 (adresse locale fixe)
        return json.loads(resp.read().decode("utf-8")).get("messages", [])


def run_once(cfg: dict, now: datetime | None = None) -> int:
    """Une relève : renvoie le nombre de messages annoncés. Les erreurs réseau ne sont pas fatales."""
    if paused():
        return 0
    try:
        messages = fetch(cfg["port"], cfg["token"], cfg.get("host", "127.0.0.1"))
    except (urllib.error.URLError, OSError, ValueError):
        return 0
    hour = (now or datetime.now()).hour
    for m in messages:
        announce(m, should_speak(m.get("level", "useful"), hour, cfg["quiet"], cfg["voice"]))
    return len(messages)


def loop() -> int:
    cfg = settings()
    if not cfg["token"]:
        print("ASTRAL_TOKEN introuvable : lance d'abord « python scripts/kira_local.py init ».", file=sys.stderr)
        return 1
    while True:
        run_once(cfg)
        time.sleep(POLL_SECONDS)


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "run"
    if command == "run":
        return loop()
    if command == "test":
        cfg = settings()
        announce({"level": "useful", "title": "Bonjour Brice", "body": "C'est KIRA. Si tu m'entends, la voix fonctionne."},
                 should_speak("useful", datetime.now().hour, cfg["quiet"], cfg["voice"]))
        return 0
    if command == "pause":
        home().mkdir(parents=True, exist_ok=True)
        (home() / "astral.pause").write_text("pause", encoding="utf-8")
        print("KIRA astral se tait. « resume » pour reprendre.")
        return 0
    if command == "resume":
        try:
            (home() / "astral.pause").unlink()
        except FileNotFoundError:
            pass
        print("KIRA astral reprend les annonces.")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
