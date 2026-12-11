# Section 5 — Évaluation semaine 5 et comparaison semaine 4 → semaine 5 (Lot W5)

Le rapport brut généré par `python scripts/26_eval_answers.py --offline` est écrit dans `data/processed/week_5/eval_week5.md`. Les tableaux ci-dessous regroupent les synthèses complémentaires (vérification phrase par phrase, mode outils, rejeu hors ligne et comparaison semaine 4 → semaine 5) pour qu'une relance du script n'écrase pas ces analyses.

## Taux de phrases étayées (H01–H10)

| Mesure | Valeur |
|---|---:|
| Phrases écrites par le modèle | 26 |
| Phrases étayées selon la vérification automatique | 84.6 % (22/26) |
| Phrases non tranchées | 0 |
| Phrases retirées de la réponse affichée | 4 |
| Phrases étayées selon la relecture humaine | 92.3 % (24/26) |
| Accord vérification automatique / relecture humaine | 76.9 % (20/26) |
| Confusion (automatique × humain) | oui/oui 20, oui/non 2, non/oui 4, non/non 0 |

Source : `docs/week_5/verification_heldout.md` et `data/processed/week_5/verification_heldout.csv` (relecture : rachidkel).

## Mode outils (W4)

| Mesure | Chaîne | Outils |
|---|---:|---:|
| Questions | 10 | 10 |
| Niveau identique | — | 10/10 |
| Appels d'outils | 0 | 12 |
| Appels API | 0 | 0 (cache) |

Source : `docs/week_5/tools_comparison.md`. Aucune régression de niveau ; les outils n'ajoutent pas d'appel réseau.

## Rejeu hors ligne

- `python scripts/26_eval_answers.py --offline` : **0 `cache_miss`** attendu sur 41 + 10 questions après remplissage post-départage BM25 (`retrieval.py`).
- Le cache est versionné dans `data/cache/llm_cache.jsonl` : le résultat est identique sans clé API.
- La CI exécute les tests et `scripts/26_eval_answers.py --offline` avec `GROQ_API_KEY` vide.

## Comparaison semaine 4 → semaine 5

| Mesure | Semaine 4 | Semaine 5 |
|---|---:|---:|
| Format complet (41 questions) | 87.8 % | 85.4 % |
| Clés de réponse dans la réponse | 89.5 % | 84.2 % |
| Clés de réponse dans les passages cités | 89.5 % | 89.5 % |
| Refus exacts | 95.1 % | 95.1 % |
| Abstentions exactes | 71.4 % | 71.4 % |
| Chiffres bloqués | 3 | 1 |
| H01–H10 étayées (auto) | — | 84.6 % |
| H01–H10 étayées (humain) | — | 92.3 % |
| `cache_miss` | 1 (H04) | 0 |

Le léger recul du format (87.8 → 85.4) et des clés dans la réponse (89.5 → 84.2) vient du filtre phrase par phrase : les phrases non étayées sont retirées, y compris lorsqu'elles portaient une clé. Les clés dans les passages cités restent à 89.5 % (la recherche n'a pas régressé) et les chiffres bloqués passent de 3 à 1.
