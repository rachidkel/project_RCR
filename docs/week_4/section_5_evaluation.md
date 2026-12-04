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

### Résultats (hors ligne, depuis le cache committé)

| Mesure (41 questions) | Pipeline | Modèle seul |
|---|---:|---:|
| Format complet en 4 parties | 87,8 % | 0,0 % |
| Clés de réponse dans la réponse (19 questions avec clés) | 89,5 % | 31,6 % |
| Clés de réponse dans les passages cités | 89,5 % | — |
| Refus exacts | 95,1 % | — |
| Abstentions exactes (7 questions) | 71,4 % | — |
| Chiffres inventés bloqués | 3 | — |

Le jeu tenu à l'écart (H01–H10) est rapporté à part dans `eval_week4.md` et n'a servi à aucun réglage. Les questions sans clé de réponse (refus, abstentions) ne comptent plus dans les taux de clés : elles gonflaient les deux colonnes.

### Analyse d'erreurs (3 cas, cause et correctif)
Voir `data/processed/week_4/eval_week4.md`, section « Analyse des erreurs » :
1. phrase non étayée par un passage cité (« concerne les formes orales classiques », ibuprofène + ramipril) → vérification sentence-level des citations (semaine 5).
2. classe nommée sans citation (ARA II) → même mécanisme ; le modèle ne nomme que les classes des passages cités.
3. confusion de sources (MIPH appelé « ANPP ») → les noms de source viennent de `Citation`/`source_info` (W3), pas du modèle.

### Incident résolu
Pendant la semaine, une clé Groq invalide (401) a empêché de remplir le cache en ligne. Le cache a ensuite été rempli avec une clé valide, et l'évaluation se rejoue hors ligne sur la machine qui l'a rempli (voir « Limites connues » dans le rapport).

### Révision effectuée
PR W4 (anishammoudi, `numbers.py` + `lexicon.py`) : revue — `extract_quantities`, `check_numbers`, `extract_dosage_form` conformes à l'interface de la section 4 ; `tests/test_numbers.py` et `tests/test_lexicon.py` verts ; H09 (amiloride, potassium) couvert.
