"""Vérification phrase par phrase sur les 10 questions tenues à l'écart (H01–H10).

Même configuration que scripts/26_eval_answers.py (BM25, sans modèle d'embedding) : les réponses
et les verdicts du juge sont relus depuis le même cache.

Usage :
    python scripts/28_verify_answers.py --offline   # hors ligne (défaut) : aucun appel
    python scripts/28_verify_answers.py --online    # complète le cache si besoin

Sorties :
    docs/week_5/verification_heldout.md
    data/processed/week_5/verification_heldout.csv   (colonnes « humain » et « relu_par » à remplir
                                                      à la main ; elles sont gardées si on relance)
"""
import argparse
import collections
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pharmeazor.answer import answer  # noqa: E402
from pharmeazor.config import PROCESSED  # noqa: E402
from pharmeazor.llm import CacheMiss, LLMClient  # noqa: E402
from pharmeazor.verify_report import (answer_rows, merge_human, read_human,  # noqa: E402
                                      render_markdown, summary, write_csv)

HELDOUT = PROCESSED / "week_3" / "heldout_questions.json"
CSV_OUT = PROCESSED / "week_5" / "verification_heldout.csv"
MD_OUT = ROOT / "docs" / "week_5" / "verification_heldout.md"


def main():
    parser = argparse.ArgumentParser(description="Vérification phrase par phrase (H01–H10).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true", help="autoriser les appels manquants")
    mode.add_argument("--offline", action="store_true", help="n'utiliser que le cache (défaut)")
    args = parser.parse_args()

    from pharmeazor.retrieval import Retriever
    retriever = Retriever(load_dense=False)
    llm = LLMClient(offline=not args.online)
    questions = json.loads(HELDOUT.read_text(encoding="utf-8"))["questions"]

    rows, statuses = [], collections.Counter()
    for q in questions:
        try:
            ans = answer(q["question"], retriever=retriever, llm=llm, method="bm25")
        except CacheMiss:
            statuses["cache_miss"] += 1
            print(f"{q['id']} : cache_miss", file=sys.stderr)
            continue
        statuses[ans.status] += 1
        rows += answer_rows(q["id"], ans, retriever.by_id)

    if statuses.get("cache_miss"):
        # Ne rien écrire : un tableau incomplet effacerait aussi les relectures humaines du CSV.
        print(f"{statuses['cache_miss']} réponse(s) absente(s) du cache : rien n'est écrit. "
              "Relancer après le remplissage du cache (ou avec --online).", file=sys.stderr)
        sys.exit(1)
    rows = merge_human(rows, read_human(CSV_OUT))
    write_csv(rows, CSV_OUT)
    MD_OUT.parent.mkdir(parents=True, exist_ok=True)
    MD_OUT.write_text(render_markdown(rows, dict(statuses), llm.call_stats()["this_session"]),
                      encoding="utf-8")

    s = summary(rows)
    print(f"Phrases : {s['phrases']} | étayées (auto) : {s['auto_etayees']} | "
          f"retirées : {s['retirees']} | accord avec l'humain : {s['accord']}")
    print(f"Statuts : {dict(statuses)}")
    print(f"Écrit : {MD_OUT.relative_to(ROOT)} et {CSV_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
