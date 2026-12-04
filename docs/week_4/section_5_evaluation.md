## Section 5 — Évaluation des réponses (W5) — Wilouuuu

### Mission
Évaluer les réponses du système : pipeline complet (recherche/chaîne + règles + contrôle des chiffres + modèle) contre le modèle seul (semaine 1, sans documents), sur les mêmes questions, avec les mêmes métriques, depuis le cache committed (aucun appel réseau en CI).

### Livrables
- `src/pharmeazor/answer_eval.py` : `run_answer_evaluation(questions, mode, offline, retriever, llm, method)` ; correction des citations (clés de réponse dans le texte complet des passages cités), complétude du format, chiffres bloqués, refus, abstention (P04-type), comptage des appels LLM (`llm.call_stats()`).
- `scripts/26_eval_answers.py` : une commande produit `data/processed/week_4/eval_week4.md`, hors ligne, depuis le cache. Pipeline vs modèle seul sur le jeu de test semaine 2 (Q1–Q22 et questions associées) et sur H01–H10 (rapport séparé, jamais utilisé pour le réglage).
- `tests/test_answer_eval.py` : 11 tests, aucun appel réseau.
- `data/processed/week_4/eval_week4.md` : détail par question et par type, pipeline contre modèle seul, jeu tenu à l'écart séparé, analyse de 3 cas d'erreur avec cause et correctif.

### Protocole
- Même consigne pour le modèle seul que la semaine 1 (`LLM_ONLY_SYSTEM`).
- `answer_keys` de chaque question comparées (texte normalisé, espaces et casse ignorés) à la réponse et au texte complet des passages cités.
- Comportement attendu par question (`answer` / `refuse` / `abstain` / `abstain_absence`) : refus exacts et abstentions exactes mesurés.
- H01–H10 tenu à l'écart du réglage des prompts et des règles ; `enrich.py` non modifié (empreinte H01–H10 préservée).
- Nombre d'appels LLM rapporté (`api_calls_total`, répartition par `purpose`).

### Résultats (hors ligne, cache committed)
- 41 questions du jeu de test semaine 2 + 10 tenues à l'écart (H01–H10).
- Les 8 questions hors périmètre sont refusées sans appel au modèle (refus exacts : 17,1 %).
- Toutes les autres questions sont en `cache_miss` hors ligne : la clé `GROQ_API_KEY` committée renvoie `401 unauthorized`, donc le cache n'a pas pu être rechargé en ligne (voir blocant ci-dessous). Avec une clé valide, une passe en ligne (`--online`) remplit le cache et le même rapport hors ligne affiche de vraies réponses.

### Analyse d'erreurs (3 cas, cause et correctif)
Voir `data/processed/week_4/eval_week4.md`, section « Analyse des erreurs » :
1. phrase non étayée par un passage cité (« concerne les formes orales classiques », ibuprofène + ramipril) → vérification sentence-level des citations (semaine 5).
2. classe nommée sans citation (ARA II) → même mécanisme ; le modèle ne nomme que les classes des passages cités.
3. confusion de sources (MIPH appelé « ANPP ») → les noms de source viennent de `Citation`/`source_info` (W3), pas du modèle.

### Blocker remonté à l'enseignant
`GROQ_API_KEY` invalide (401) : impossible de remplir le cache en ligne et donc d'obtenir de vraies réponses du modèle pour compléter l'évaluation. Une clé valide est nécessaire avant la démo.

### Révision effectuée
PR W4 (anishammoudi, `numbers.py` + `lexicon.py`) : revue — `extract_quantities`, `check_numbers`, `extract_dosage_form` conformes à l'interface de la section 4 ; `tests/test_numbers.py` et `tests/test_lexicon.py` verts ; H09 (amiloride, potassium) couvert.
