"""Pose une ou plusieurs questions au système et affiche la réponse au format imposé.

Usage :
    python scripts/22_ask.py "Peut-on associer l'ibuprofène et le ramipril ?"
    python scripts/22_ask.py "question 1" "question 2"
    python scripts/22_ask.py --offline "question"     # cache seulement, aucun appel
    python scripts/22_ask.py --method bm25 "question" # sans modèle d'embedding
    python scripts/22_ask.py --trace "question"       # passages et étapes utilisés
    python scripts/22_ask.py --json "question"        # sortie JSON
"""
import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pharmeazor.answer import answer, render  # noqa: E402
from pharmeazor.llm import LLMClient, LLMError  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Pharmeazor : réponse avec citations.")
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--method", default="hybrid", choices=("bm25", "dense", "hybrid"))
    parser.add_argument("--offline", action="store_true",
                        help="n'utiliser que le cache (aucun appel au modèle)")
    parser.add_argument("--trace", action="store_true", help="afficher la trace")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    args = parser.parse_args()

    from pharmeazor.retrieval import Retriever
    retriever = Retriever(load_dense=args.method != "bm25")
    llm = LLMClient(offline=args.offline)

    status = 0
    for question in args.questions:
        try:
            ans = answer(question, retriever=retriever, llm=llm, method=args.method)
        except LLMError as err:
            print(f"Question : {question}\n\nErreur du modèle : {err}\n")
            status = 2
            continue
        if args.json:
            print(json.dumps(asdict(ans), ensure_ascii=False, indent=2))
        else:
            print(render(ans))
            if args.trace:
                print("\nTrace :", json.dumps(ans.trace, ensure_ascii=False, indent=2))
            print("\n" + "-" * 78 + "\n")

    stats = llm.call_stats()["this_session"]
    print(f"Appels au modèle : {stats['calls']} réel(s), {stats['cached']} depuis le cache.",
          file=sys.stderr)
    sys.exit(status)


if __name__ == "__main__":
    main()
