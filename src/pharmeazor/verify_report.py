"""Tableau de vérification phrase par phrase (semaine 5, remarque 1 de l'enseignant).

Une ligne par phrase écrite par le modèle : question, phrase, passages cités, verdict automatique
(règle ou juge), et deux colonnes remplies À LA MAIN dans le CSV (humain, relu_par). Relancer le
script garde ces colonnes et calcule l'accord entre le verdict automatique et la relecture.
"""
from __future__ import annotations

import csv
from pathlib import Path

COLUMNS = ["id", "n", "partie", "phrase", "citations", "passages", "auto", "methode", "raison",
           "affichee", "humain", "relu_par"]
YES, NO, UNDECIDED = "oui", "non", "?"


def _verdict(value) -> str:
    return YES if value is True else NO if value is False else UNDECIDED


def answer_rows(qid: str, ans, by_id: dict, chars: int = 200) -> list[dict]:
    """Lignes d'une réponse. by_id : chunk_id -> enregistrement (pour le texte complet du passage)."""
    cites = {c.n: c for c in ans.citations}
    rows = []
    for i, s in enumerate(ans.verification.get("sentences", []), 1):
        passages = []
        for n in s.get("citations", []):
            c = cites.get(n)
            if c is None:
                continue
            text = (by_id.get(c.chunk_id, {}).get("text") or c.quote or "").replace("\n", " ")
            passages.append(f"[{n}] {c.source_name} ({c.chunk_id}) : {text[:chars]}")
        rows.append({"id": qid, "n": i, "partie": s.get("part", ""), "phrase": s.get("texte", ""),
                     "citations": ", ".join(map(str, s.get("citations", []))),
                     "passages": " | ".join(passages), "auto": _verdict(s.get("supported")),
                     "methode": s.get("method", ""), "raison": s.get("reason", ""),
                     "affichee": NO if s.get("supported") is False else YES,
                     "humain": "", "relu_par": ""})
    return rows


def read_human(path: Path) -> dict:
    """(id, phrase) -> (humain, relu_par) déjà saisis dans un CSV précédent."""
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {(r["id"], r["phrase"]): (r.get("humain", "").strip().lower(), r.get("relu_par", ""))
                for r in csv.DictReader(f) if r.get("humain", "").strip()}


def merge_human(rows: list[dict], human: dict) -> list[dict]:
    for r in rows:
        if (r["id"], r["phrase"]) in human:
            r["humain"], r["relu_par"] = human[(r["id"], r["phrase"])]
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f} % ({a}/{b})" if b else "—"


def summary(rows: list[dict]) -> dict:
    decided = [r for r in rows if r["auto"] in (YES, NO)]
    human = [r for r in rows if r["humain"] in (YES, NO)]
    both = [r for r in human if r["auto"] in (YES, NO)]
    return {
        "phrases": len(rows),
        "auto_etayees": _pct(sum(r["auto"] == YES for r in decided), len(decided)),
        "auto_non_tranchees": sum(r["auto"] == UNDECIDED for r in rows),
        "retirees": sum(r["affichee"] == NO for r in rows),
        "humain_etayees": _pct(sum(r["humain"] == YES for r in human), len(human)),
        "humain_relues": len(human),
        "accord": _pct(sum(r["auto"] == r["humain"] for r in both), len(both)),
        "confusion": {(a, h): sum(r["auto"] == a and r["humain"] == h for r in both)
                      for a in (YES, NO) for h in (YES, NO)},
    }


def render_markdown(rows: list[dict], statuses: dict, calls: dict) -> str:
    s = summary(rows)
    c = s["confusion"]
    lines = [
        "# Vérification phrase par phrase — questions tenues à l'écart (H01–H10)",
        "",
        "Produit par `scripts/28_verify_answers.py`. Chaque phrase écrite par le modèle est "
        "vérifiée contre les passages qu'elle cite : d'abord des règles sûres (sans appel), puis "
        "un juge (le même modèle, un appel par réponse, en cache). La colonne « humain » est "
        "remplie à la main dans `data/processed/week_5/verification_heldout.csv`.",
        "",
        "## Résultats",
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Phrases écrites par le modèle | {s['phrases']} |",
        f"| Phrases étayées selon la vérification automatique | {s['auto_etayees']} |",
        f"| Phrases non tranchées (juge indisponible ou phrase trop courte) | {s['auto_non_tranchees']} |",
        f"| Phrases retirées de la réponse affichée | {s['retirees']} |",
        f"| Phrases étayées selon la relecture humaine | {s['humain_etayees']} |",
        f"| Accord vérification automatique / relecture humaine | {s['accord']} |",
        "",
        "Confusion (automatique × humain) : "
        f"oui/oui {c[(YES, YES)]}, oui/non {c[(YES, NO)]}, non/oui {c[(NO, YES)]}, non/non {c[(NO, NO)]}.",
        "",
        "Statut des réponses : " + ", ".join(f"{k} {v}" for k, v in statuses.items()) + ".",
        f"Appels au modèle pendant ce passage : {calls.get('calls', 0)} réel(s), "
        f"{calls.get('cached', 0)} depuis le cache.",
        "",
        "## Phrases",
        "",
        "| Question | Phrase | Passage(s) cité(s) | Étayée (auto) | Méthode | Raison | Humain |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        cells = [r["id"], r["phrase"], r["passages"] or "—", r["auto"], r["methode"],
                 r["raison"] or "", r["humain"] or ""]
        lines.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ") for x in cells) + " |")
    return "\n".join(lines) + "\n"
