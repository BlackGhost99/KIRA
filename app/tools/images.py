"""Outil d'illustration : KIRA crée une image avec l'API d'images d'OpenAI et la garde dans ses fichiers."""
from __future__ import annotations

import base64
import binascii

from .. import budget, config, files, net
from ..db import get_db, today
from ..llm.errors import http_error
from .registry import ToolContext, register

SIZES = ("1024x1024", "1024x1536", "1536x1024", "auto")
MAX_PROMPT = 4000
MAX_IMAGE_BYTES = 12_000_000


def images_today() -> int:
    row = get_db().q1("SELECT COUNT(*) AS n FROM llm_usage WHERE day = ? AND purpose = 'image'", [today()])
    return int(row["n"]) if row else 0


@register(
    "generate_image",
    "Crée une image (illustration, schéma artistique, affiche, portrait, scène) à partir d'une description. "
    "À utiliser quand Brice demande une image ou qu'une illustration aide vraiment à comprendre ; pour un graphique de "
    "données ou une courbe, utilise plutôt `python`. Décris précisément le sujet, le style, la lumière et la composition. "
    "L'outil renvoie la ligne Markdown à copier dans ta réponse pour montrer l'image.",
    {
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "Description détaillée de l'image à créer."},
            "size": {"type": "string", "enum": list(SIZES), "description": "Format : carré, portrait, paysage ou auto."},
        },
        "required": ["prompt"],
    },
    "Création d'une image",
    audit_args=lambda a: {"prompt": str(a.get("prompt", ""))[:200], "size": a.get("size", "")},
)
def generate_image(args: dict, ctx: ToolContext) -> str:
    s = config.settings
    prompt = args.get("prompt", "")
    if not isinstance(prompt, str) or not prompt.strip():
        return "Erreur : la description de l'image est vide."
    if len(prompt) > MAX_PROMPT:
        return f"Erreur : description trop longue ({MAX_PROMPT} caractères maximum)."
    size = args.get("size") or "1024x1024"
    if size not in SIZES:
        return "Erreur : format inconnu. Choisis parmi : " + ", ".join(SIZES) + "."
    if ctx.private_data:
        return ("Refusé : des données privées de ta machine ont été lues pendant ce tour ; "
                "la description d'une image partirait chez le fournisseur. Redemande l'image dans une nouvelle conversation.")
    if not s.openai_api_key:
        return "La création d'images n'est pas disponible : la clé OPENAI_API_KEY n'est pas configurée."
    if s.image_daily_limit > 0 and images_today() >= s.image_daily_limit:
        return (f"Limite du jour atteinte ({s.image_daily_limit} images). Elle se règle avec IMAGE_DAILY_LIMIT "
                "(0 = sans limite) ; chaque image coûte de l'argent.")
    try:
        budget.check("image")
    except Exception as exc:  # noqa: BLE001 — plafond de dépense : on le dit tel quel
        return str(exc)
    body = {"model": s.openai_image_model, "prompt": prompt.strip(), "size": size, "n": 1}
    resp = net.session().post(
        s.openai_base_url.rstrip("/") + "/images/generations",
        headers={"authorization": f"Bearer {s.openai_api_key}", "content-type": "application/json"},
        json=body, allow_redirects=False, timeout=(10, 120))
    if resp.status_code != 200:
        err = http_error(resp, "openai")
        return f"OpenAI n'a pas créé l'image : {err}"
    try:
        data = resp.json()
        item = data["data"][0]
        b64 = item.get("b64_json")
        usage = data.get("usage") or {}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return "Erreur : réponse inattendue du service d'images."
    if not b64:
        return "Erreur : le service d'images n'a renvoyé aucune image exploitable."
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        return "Erreur : image illisible reçue du service."
    if not raw.startswith(b"\x89PNG") or len(raw) > MAX_IMAGE_BYTES:
        return "Erreur : le fichier reçu n'est pas une image PNG de taille acceptable."
    budget.record("openai", s.openai_image_model, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)), "image")
    name = f"image-{images_today()}.png"
    fid = files.save(name, "image/png", raw)
    ctx.files.append({"id": fid, "name": name, "url": files.url(fid)})
    return f"Image créée. Pour l'afficher, écris : ![{prompt.strip()[:60]}]({files.url(fid)})"
