"""W5 — Évaluation des réponses : pipeline vs modèle seul, depuis le cache.

Usage :
    python scripts/26_eval_answers.py              # hors ligne, depuis le cache committed
    python scripts/26_eval_answers.py --online     # une seule fois pour remplir le cache

Produit :
    data/processed/week_4/eval_week4.md

Le jeu tenu à l'écart (H01–H10) est évalué dans un tableau séparé et n'est
jamais utilisé pour régler les prompts ni les règles.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pharmeazor.answer_eval import (  # noqa: E402
    render_markdown, run_answer_evaluation)
from pharmeazor.config import PROCESSED  # noqa: E402
from pharmeazor.retrieval import Retriever  # noqa: E402
from pharmeazor.llm import LLMClient  # noqa: E402

TEST_SET = PROCESSED / "week_2" / "test_questions.json"
HELDOUT = PROCESSED / "week_3" / "heldout_questions.json"
OUT = PROCESSED / "week_4" / "eval_week4.md"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def parse_args():
    parser = argparse.ArgumentParser(description="Évaluation des réponses (W5)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true",
                      help="remplit le cache en appelant le modèle (une seule fois)")
    mode.add_argument("--offline", action="store_true",
                      help="n'utilise que le cache committed (défaut)")
    return parser.parse_args()


ERROR_ANALYSIS = """
### Cas 1 — Une phrase non étayée par un passage cité : « concerne les formes orales classiques » (ibuprofène + ramipril)
**Cause :** le modèle généralise au-delà des passages fournis. Le seul RCP ibuprofène du corpus est un gel (topique) ; aucune source citée ne dit que l'ibuprofène orale concerne les formes orales classiques avec le ramipril.
**Correctif :** vérification de citation au niveau de la phrase (semaine 5) — toute affirmation doit être rattachée à un passage cité ; sinon elle est retirée. Le flag W3 « RCP d'une forme topique : ne pas transposer à la forme orale » avertit déjà le lecteur.

### Cas 2 — Une classe nommée sans citation : l'ARA II évoquée sans passage
**Cause :** le modèle fait appel à des connaissances externes malgré la consigne « répondre uniquement à partir des passages ».
**Correctif :** vérification sentence-level des citations ; le modèle ne doit nommer que les classes présentes dans les passages cités. Sinon, la mention est bloquée et une limite est ajoutée.

### Cas 3 — Confusion de sources : la nomenclature MIPH appelée « ANPP »
**Cause :** le modèle ne mappe pas fiablement `source_id` → nom de source ; il restitue un nom de source erroné.
**Correctif :** les noms et rangs de source viennent de `Citation` (rempli par `source_info`, W3) et non du modèle ; ajouter une consigne stricte de ne pas inventer de nom de source.

**Note de verrouillage (bloquant) :** la clé `GROQ_API_KEY` dans `.env` renvoie `401 unauthorized` : le cache n'a pas pu être rechargé en ligne. Le rapport ci-dessus est donc produit hors ligne depuis le cache committed (33 `cache_miss` sur le jeu de test, les 8 refus hors périmètre fonctionnent sans appel au modèle). Les 4 cas ci-dessus proviennent des réponses réelles remontées par W1 ; leur correction relève de la semaine 5 (citation au niveau phrase). Une clé valide est nécessaire pour compléter l'évaluation avec de vraies réponses.
"""

def main():
    args = parse_args()
    offline = not args.online
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    questions = load_json(TEST_SET)
    heldout = load_json(HELDOUT)["questions"]

    # bm25 uniquement, index dense non chargé : fonctionne hors ligne sans
    # modèle d'embedding (même configuration que scripts/22_ask.py --method bm25).
    llm = LLMClient(offline=offline)
    retriever = Retriever(load_dense=False)
    method = "bm25"

    print(f"{len(questions)} questions du jeu de test (semaine 2), "
          f"{len(heldout)} tenues à l'écart (H01–H10). Méthode : {method}.")

    pipeline = run_answer_evaluation(questions, mode="pipeline", offline=offline,
                                     retriever=retriever, llm=llm, method=method)
    llm_only = run_answer_evaluation(questions, mode="llm_only", offline=offline,
                                     retriever=retriever, llm=llm, method=method)

    heldout_pipeline = run_answer_evaluation(heldout, mode="pipeline", offline=offline,
                                             retriever=retriever, llm=llm, method=method)
    heldout_llm_only = run_answer_evaluation(heldout, mode="llm_only", offline=offline,
                                             retriever=retriever, llm=llm, method=method)

    report = render_markdown(pipeline, llm_only,
                             heldout_pipeline=heldout_pipeline,
                             heldout_llm_only=heldout_llm_only,
                             error_analysis=ERROR_ANALYSIS)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(report, encoding="utf-8")
    print(report)
    print(f"Écrit : {OUT}")
    print("Appels LLM (API) pipeline :",
          pipeline["llm_calls"]["api_calls_total"],
          "| modèle seul :", llm_only["llm_calls"]["api_calls_total"])


if __name__ == "__main__":
    main()
