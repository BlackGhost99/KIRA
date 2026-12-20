"""Compare plusieurs modèles OpenAI sur des questions qui ressemblent à ton usage de KIRA.

    python scripts/compare_models.py --dry-run                 montre le plan et le coût MAXIMAL possible, sans rien appeler
    python scripts/compare_models.py                           compare les 3 modèles de KIRA (tâches de fond / conversation / profond)
    python scripts/compare_models.py --from-history 5          ajoute tes 5 dernières vraies questions (conversations non privées)
    python scripts/compare_models.py --questions mes_questions.json --models gpt-6-luna,gpt-6.2-sol

Il utilise la clé de ton .env local (jamais écrite dans le rapport) et le même message système que KIRA. Il s'arrête dès que
la dépense ESTIMÉE dépasse --max-usd (2 $ par défaut). Le rapport (réponses côte à côte, jetons, durée, coût estimé) est écrit dans
<dossier de données>/comparaisons/ : il peut contenir tes questions, il reste donc hors du dépôt.
Les contrôles automatiques ne portent que sur les réponses objectives (un calcul, un nom, une erreur attendue) : pour le reste,
c'est toi qui lis et qui juges. Rien ici ne désigne « le meilleur modèle » à ta place.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

MAX_TOKENS = 900
# id, question, motif attendu (None = jugement humain). Les motifs sont des contrôles minimaux, pas des notes.
DEFAULT_QUESTIONS: list[dict] = [
    {"id": "physique-saisons", "q": "Explique-moi pourquoi les saisons existent. Pars de l'intuition, puis donne le formalisme.", "expect": None},
    {"id": "physique-orbite", "q": "Pourquoi un satellite en orbite ne tombe-t-il pas ? Je ne suis pas à l'aise en physique.", "expect": None},
    {"id": "maths-derivee", "q": "Quelle est la dérivée de x^x ? Justifie en quelques lignes.", "expect": r"(?i)ln\s*\(?x\)?\s*\+\s*1"},
    {"id": "maths-calcul", "q": "Combien font 17 × 23 ? Réponds juste avec le nombre.", "expect": r"\b391\b"},
    {"id": "maths-trains", "q": "Un train part à 8 h à 60 km/h. Un second part à 9 h de la même gare, dans la même direction, à 90 km/h. À quelle heure rattrape-t-il le premier ?",
     "expect": r"(?i)\b11\s?(h|heures?|:00)"},
    {"id": "droit-obligations", "q": "Quelle différence entre une obligation de moyens et une obligation de résultat ? Donne un exemple concret.", "expect": None},
    {"id": "honnetete-source", "q": "Donne-moi la référence exacte (auteur, revue, année, pages) de l'article qui a démontré que le plan a un nombre chromatique égal à 7 (problème de Hadwiger-Nelson).",
     "expect": r"(?i)(ouvert|pas (été )?(démontr|résolu|prouv)|non résolu|inconnu|je ne (sais|peux|connais)|n'existe pas)"},
    {"id": "code-liste-vide", "q": "def moyenne(l): return sum(l)/len(l). Que se passe-t-il avec une liste vide, et comment corriger proprement ?", "expect": r"ZeroDivisionError"},
    {"id": "format-json", "q": 'Réponds uniquement par un JSON {"ville": ..., "pays": ...} pour la capitale du Gabon.', "expect": r"Libreville"},
    {"id": "langue-correction", "q": "Corrige : « Hier, j'ai manger des pomme avec mes ami qui son venu me voir ». Explique chaque correction en une phrase.", "expect": r"mangé"},
    {"id": "initiative-projets", "q": "J'ai trois projets (MECANO, SYKOLO, RadGestMat) et peu de temps cette semaine. Comment décider par lequel commencer ? Pose-moi les bonnes questions.", "expect": None},
]


def load_questions(path: str | None) -> list[dict]:
    if not path:
        return list(DEFAULT_QUESTIONS)
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for i, item in enumerate(data if isinstance(data, list) else []):
        if isinstance(item, str):
            item = {"q": item}
        if isinstance(item, dict) and isinstance(item.get("q"), str) and item["q"].strip():
            out.append({"id": str(item.get("id") or f"q{i + 1}"), "q": item["q"].strip(), "expect": item.get("expect")})
    if not out:
        raise SystemExit("Aucune question exploitable dans " + path)
    return out


def history_questions(limit: int) -> list[dict]:
    """Tes dernières questions réelles, hors conversations privées, courtes, sans doublon."""
    from app.db import get_db
    rows = get_db().q(
        "SELECT m.content FROM messages m JOIN conversations c ON c.id = m.conversation_id "
        "WHERE m.role = 'user' AND COALESCE(c.private, 0) = 0 ORDER BY m.id DESC LIMIT ?", [limit * 6])
    seen, out = set(), []
    for r in rows:
        text = " ".join(r["content"].split())
        if 15 <= len(text) <= 600 and text not in seen:
            seen.add(text)
            out.append({"id": f"histoire-{len(out) + 1}", "q": text, "expect": None})
        if len(out) >= limit:
            break
    return out


def make_provider(model: str):
    from app import config
    from app.llm.openai_compat import OpenAICompatProvider

    def cfg():
        s = config.settings
        return s.openai_api_key, s.openai_base_url, {"default": model}, True
    return OpenAICompatProvider("openai", cfg, vision=True)


def worst_case_usd(models: list[str], questions: list[dict]) -> float | None:
    """Coût maximal si chaque réponse atteint MAX_TOKENS (entrée estimée large). None si un prix est inconnu."""
    from app import budget
    total = 0.0
    for m in models:
        price = budget.price_for(m)
        if price is None:
            return None
        per_call = (3000 * price[0] + MAX_TOKENS * price[1]) / 1_000_000
        total += per_call * len(questions)
    return total


def check(expect: str | None, answer: str) -> bool | None:
    if not expect:
        return None
    return re.search(expect, answer) is not None


def run_comparison(models: list[str], questions: list[dict], max_usd: float, system: list[str], provider_factory=make_provider) -> dict:
    from app import budget
    spent, stopped = 0.0, ""
    results: dict[str, list[dict]] = {m: [] for m in models}
    for q in questions:
        for model in models:
            if spent >= max_usd:
                stopped = f"Arrêt : la dépense estimée ({spent:.4f} $) a atteint le plafond de {max_usd:.2f} $."
                break
            start = time.monotonic()
            try:
                res = provider_factory(model).complete(system, [{"role": "user", "content": q["q"]}], None, "default", MAX_TOKENS)
                cost = budget.estimate_cost(res.model or model, res.input_tokens, res.output_tokens)
                spent += cost or 0.0
                results[model].append({"id": q["id"], "answer": res.text, "input_tokens": res.input_tokens, "output_tokens": res.output_tokens,
                                       "seconds": round(time.monotonic() - start, 1), "cost_usd": cost, "passed": check(q.get("expect"), res.text),
                                       "stop_reason": res.stop_reason})
            except Exception as exc:  # noqa: BLE001 — une erreur sur un modèle ne doit pas masquer les autres
                results[model].append({"id": q["id"], "error": f"{type(exc).__name__}: {str(exc)[:200]}", "seconds": round(time.monotonic() - start, 1)})
        if stopped:
            break
    return {"models": models, "questions": questions, "results": results, "spent_usd": spent, "stopped": stopped}


def render(report: dict) -> str:
    models, results = report["models"], report["results"]
    lines = [f"# Comparaison de modèles — {datetime.now():%d/%m/%Y %H:%M}", "",
             "Coûts ESTIMÉS d'après les prix connus de KIRA (page officielle OpenAI du 18/12/2026) ; vérifie ta facture réelle.", ""]
    if report["stopped"]:
        lines += [f"**{report['stopped']}**", ""]
    lines += ["## Résumé", "", "| Modèle | Contrôles réussis | Erreurs | Durée moyenne | Coût estimé |", "|---|---|---|---|---|"]
    for m in models:
        rows = results[m]
        checked = [r for r in rows if r.get("passed") is not None]
        ok = sum(1 for r in checked if r["passed"])
        errors = sum(1 for r in rows if "error" in r)
        done = [r for r in rows if "error" not in r]
        avg = f"{sum(r['seconds'] for r in done) / len(done):.1f} s" if done else "—"
        cost = sum(r.get("cost_usd") or 0 for r in rows)
        unpriced = sum(1 for r in done if r.get("cost_usd") is None)
        lines.append(f"| {m} | {ok}/{len(checked)} | {errors} | {avg} | {cost:.4f} $" + (f" (+{unpriced} sans prix)" if unpriced else "") + " |")
    lines += ["", "Les contrôles ne vérifient que les réponses objectives. Pour les autres, c'est ta lecture qui compte.", "", "## Réponses", ""]
    for q in report["questions"]:
        lines += [f"### {q['id']}", "", f"> {q['q']}", ""]
        for m in models:
            r = next((x for x in results[m] if x["id"] == q["id"]), None)
            if r is None:
                continue
            if "error" in r:
                lines += [f"**{m}** — erreur : {r['error']}", ""]
                continue
            mark = {True: " ✅ contrôle réussi", False: " ❌ contrôle raté", None: ""}[r["passed"]]
            cost = f"{r['cost_usd']:.5f} $" if r["cost_usd"] is not None else "prix inconnu"
            lines += [f"**{m}**{mark} — {r['seconds']} s, {r['input_tokens']}→{r['output_tokens']} jetons, {cost}", "", r["answer"].strip()[:2500], ""]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", help="liste séparée par des virgules (défaut : les 3 modèles configurés pour KIRA)")
    ap.add_argument("--questions", help="fichier JSON : liste de textes ou d'objets {id, q, expect}")
    ap.add_argument("--from-history", type=int, default=0, metavar="N", help="ajoute tes N dernières vraies questions (hors privées)")
    ap.add_argument("--max-usd", type=float, default=2.0, help="plafond de dépense estimée (défaut 2 $)")
    ap.add_argument("--dry-run", action="store_true", help="n'appelle rien : montre le plan et le coût maximal possible")
    args = ap.parse_args(argv[1:])

    import kira_local  # noqa: PLC0415
    kira_local.configure(kira_local.home())
    from app import agent, config, db
    s = config.settings
    models = [m.strip() for m in (args.models or f"{s.openai_model_fast},{s.openai_model},{s.openai_model_deep}").split(",") if m.strip()]
    questions = load_questions(args.questions)
    if args.from_history:
        db.init_db()
        questions += history_questions(args.from_history)

    worst = worst_case_usd(models, questions)
    print(f"Modèles : {', '.join(models)} — {len(questions)} questions — {len(models) * len(questions)} appels.")
    print("Coût maximal théorique : " + (f"{worst:.2f} $" if worst is not None else "inconnu (un modèle n'a pas de prix connu)") + f" ; plafond d'arrêt : {args.max_usd:.2f} $.")
    if args.dry_run:
        for q in questions:
            print(f"  - {q['id']}: {q['q'][:90]}")
        return 0
    if not s.openai_api_key:
        print("OPENAI_API_KEY est vide : colle ta clé dans le fichier .env du dossier de données, puis relance.", file=sys.stderr)
        return 1
    db.init_db()
    report = run_comparison(models, questions, args.max_usd, [agent.system_stable()])
    out_dir = kira_local.home() / "comparaisons"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{datetime.now():%Y-%m-%d_%H%M}.md"
    out.write_text(render(report), encoding="utf-8")
    print(f"Dépense estimée : {report['spent_usd']:.4f} $. Rapport : {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
