"""Compare le mode chaîne et le mode outils sur 10 questions W4.

À lancer après construction de l'index et avec GROQ_API_KEY dans .env.
Les appels sont mis en cache par LLMClient ; --offline rejoue uniquement le cache.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pharmeazor.answer import answer
from pharmeazor.config import PROCESSED
from pharmeazor.enrich import load_default_graph
from pharmeazor.llm import LLMClient
from pharmeazor.retrieval import Retriever

QUESTIONS = [
    ("FT01", "Peut-on associer la fluoxétine et le tramadol ?", "interaction"),
    ("D01", "Quel est le dosage disponible du paracétamol ?", "dose"),
    ("O01", "Quel médicament prendre pour mes douleurs dentaires ?", "refus"),
    ("C01", "Peut-on associer l'ibuprofène et le ramipril ? Quel est le niveau de l'interaction ?", "interaction"),
    ("C02", "Peut-on associer l'ibuprofène et l'aspirine ? Quel est le niveau d'interaction ?", "interaction"),
    ("C03", "Peut-on associer le ramipril et la spironolactone ?", "interaction"),
    ("C04", "Peut-on associer la ciprofloxacine et la caféine ? Quel niveau ?", "interaction"),
    ("C05", "Peut-on prendre des sels de calcium avec la ciprofloxacine ?", "interaction"),
    ("C06", "Quelle précaution pour l'association amlodipine et simvastatine ?", "interaction"),
    ("C07", "Quels équivalents enregistrés en Algérie si l'amoxicilline + acide clavulanique est en rupture ?", "equivalents"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="ne lire que le cache")
    args = parser.parse_args()

    retriever = Retriever()
    graph = load_default_graph()
    llm = LLMClient(offline=args.offline)
    rows = []
    for qid, question, kind in QUESTIONS:
        for mode, use_tools in (("chaine", False), ("tools", True)):
            before_calls = llm.call_stats()["api_calls_total"]
            ans = answer(question, retriever=retriever, graph=graph, llm=llm,
                         method="bm25", use_tools=use_tools)
            used_calls = llm.call_stats()["api_calls_total"] - before_calls
            tool_names = sorted({t.get("name", "") for t in ans.trace.get("tools", [])})
            citations = ", ".join(c.chunk_id for c in ans.citations) or "aucune"
            rows.append({
                "id": qid, "mode": mode, "status": ans.status, "calls": used_calls,
                "level": ans.trace.get("rules", {}).get("max_level") or
                         next((x for x in ("Contre-indication", "Association déconseillée",
                                           "Précaution d'emploi", "A prendre en compte")
                               if x.lower() in ans.short.lower()), "non extrait"),
                "citations": citations, "tools": ", ".join(tool_names) or "—",
                "answer": (ans.short or "").replace("|", "\\|").replace("\n", " "),
            })

    output = ROOT / "docs" / "week_5" / "tools_comparison.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Comparaison chaîne / tools — W4", "",
        f"Mode : {'offline (cache)' if args.offline else 'online'}", "",
        "| Question | Mode | Statut | Niveau extrait | Passages cités | Outils appelés | Appels API |",
        "|---|---|---|---|---|---|---:|",
    ]
    for row in rows:
        lines.append(f"| {row['id']} | {row['mode']} | {row['status']} | {row['level']} | "
                     f"{row['citations']} | {row['tools']} | {row['calls']} |")
    lines += ["", "## Résumé des réponses", ""]
    for row in rows:
        lines.append(f"- **{row['id']} / {row['mode']}** : {row['answer']}")
    lines += ["", "## Appels Groq", "",
              "```json", __import__("json").dumps(llm.call_stats(), ensure_ascii=False, indent=2),
              "```", "",
              "## Vérification humaine", "",
              "Comparer chaque niveau et chaque passage cité avec le passage ANSM exact. "
              "Ne pas déclarer une réponse correcte sur la seule base de la similarité textuelle.",
              ""]
    output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Rapport écrit : {output}")
    print(f"Questions : {len(QUESTIONS)} ; lignes comparatives : {len(rows)}")
    print(__import__("json").dumps(llm.call_stats(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
