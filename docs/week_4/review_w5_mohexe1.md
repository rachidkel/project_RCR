# Relecture du lot W5 (Évaluation des réponses) — Mohamed Ali BAGHRICHE (`mohexe1`)

**Auteur relu** : Oualid Drici (`Wilouuuu`)  
**PR** : #11 (`w5-evaluation`, commits `02e8243`..`f676f9f`)  
**Livrables vérifiés** : `src/pharmeazor/answer_eval.py`, `scripts/26_eval_answers.py`, `tests/test_answer_eval.py`, `data/processed/week_4/eval_week4.md`, `docs/week_4/section_5_evaluation.md`.

---

## Points validés

- [x] **Interface conforme** : `run_answer_evaluation(questions, mode="pipeline" | "llm_only", offline=True, ...)` respecte la signature gelée.
- [x] **Aucun appel réseau en test** : les 11 tests de `tests/test_answer_eval.py` passent hors ligne avec des doubles (`FakeLLM`, `FakeRetriever`).
- [x] **Évaluation sur le texte complet** : `evaluate_one()` vérifie `answer_keys` sur le texte complet du chunk (`retriever.by_id`), et non sur l'extrait tronqué à 300 caractères.
- [x] **Séparation du jeu tenu à l'écart** : `H01–H10` est évalué et rapporté dans une section dédiée sans servir au réglage.
- [x] **Transparence sur le blocage du cache** : `eval_week4.md` se rejoue hors ligne depuis le cache committé (le blocage initial dû à une clé Groq invalide, 401, est résolu), et documente les 4 cas concrets d'erreurs du modèle remontés par W1.

## Remarque mineure (non bloquante)

- Dès qu'une clé `GROQ_API_KEY` valide sera disponible pour rafraîchir `data/cache/llm_cache.jsonl`, il faudra relancer `scripts/26_eval_answers.py` une fois en ligne puis figer les métriques finales hors ligne (`--offline`).

**Verdict** : **Approuvé.**
