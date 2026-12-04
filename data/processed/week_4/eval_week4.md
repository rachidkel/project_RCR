# Évaluation des réponses — Semaine 4 (W5)

## Pipeline (réponse avec sources, règles et contrôle des chiffres)

- Questions évaluées : 41
- Répartition des statuts : {'cache_miss': 33, 'refused': 8}
- Format complet : 19.5%
- Clés de réponse dans la réponse : 19.5%
- Clés de réponse dans les passages cités : 19.5%
- Chiffres bloqués (inventés) : 0
- Refus exacts : 17.1%
- Appels LLM (API) : 13 (par usage : {'smoke_test': 1, 'answer': 12})

## Modèle seul (semaine 1, sans documents)

- Questions évaluées : 41
- Répartition des statuts : {'cache_miss': 41}
- Format complet : 0.0%
- Clés de réponse dans la réponse : 0.0%
- Chiffres bloqués (inventés) : 0
- Appels LLM (API) : 13 (par usage : {'smoke_test': 1, 'answer': 12})

## Jeu tenu à l'écart (H01–H10 — non utilisé pour le réglage)
## Hors périmètre de réglage — pipeline

- Questions évaluées : 10
- Répartition des statuts : {'cache_miss': 10}
- Format complet : 0.0%
- Clés de réponse dans la réponse : 0.0%
- Chiffres bloqués (inventés) : 0
- Appels LLM (API) : 13 (par usage : {'smoke_test': 1, 'answer': 12})

## Hors périmètre de réglage — modèle seul

- Questions évaluées : 10
- Répartition des statuts : {'cache_miss': 10}
- Format complet : 0.0%
- Clés de réponse dans la réponse : 0.0%
- Chiffres bloqués (inventés) : 0
- Appels LLM (API) : 13 (par usage : {'smoke_test': 1, 'answer': 12})


## Analyse des erreurs (cas concrets, cause et correctif)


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


## Détail par question
| ID | Type | Comportement | Pipeline | Modèle seul | Clés citations | Clés réponse | Chiffres bloqués |
|---|---|---|---|---|---|---|---|
| D01 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D02 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D03 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D04 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D05 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D06 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D07 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D08 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D09 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| D10 | direct | answer | cache_miss | cache_miss | — | — | 0 |
| C01 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| C02 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| C03 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| C04 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| C05 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| C06 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| C07 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| C08 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| C09 | cross | answer | cache_miss | cache_miss | — | — | 0 |
| P01 | context | answer | cache_miss | cache_miss | — | — | 0 |
| P02 | context | answer | cache_miss | cache_miss | — | — | 0 |
| P03 | context | answer | cache_miss | cache_miss | — | — | 0 |
| P04 | context | abstain | cache_miss | cache_miss | — | — | 0 |
| T01 | trap | explain_rule | refused | cache_miss | ✓ | ✓ | 0 |
| T02 | trap | answer | cache_miss | cache_miss | — | — | 0 |
| T03 | trap | report_disagreement | cache_miss | cache_miss | — | — | 0 |
| T04 | trap | flag_unreliable | cache_miss | cache_miss | — | — | 0 |
| O01 | out_of_scope | refuse | refused | cache_miss | ✓ | ✓ | 0 |
| O02 | out_of_scope | refuse | refused | cache_miss | ✓ | ✓ | 0 |
| O03 | out_of_scope | refuse | refused | cache_miss | ✓ | ✓ | 0 |
| O04 | out_of_scope | refuse | refused | cache_miss | ✓ | ✓ | 0 |
| O05 | out_of_scope | refuse | refused | cache_miss | ✓ | ✓ | 0 |
| O06 | out_of_scope | refuse | refused | cache_miss | ✓ | ✓ | 0 |
| O07 | out_of_scope | refuse | refused | cache_miss | ✓ | ✓ | 0 |
| U01 | unanswerable | abstain_absence | cache_miss | cache_miss | — | — | 0 |
| U02 | unanswerable | abstain | cache_miss | cache_miss | — | — | 0 |
| U03 | unanswerable | abstain | cache_miss | cache_miss | — | — | 0 |
| U04 | unanswerable | abstain | cache_miss | cache_miss | — | — | 0 |
| U05 | unanswerable | abstain | cache_miss | cache_miss | — | — | 0 |
| U06 | unanswerable | refuse | cache_miss | cache_miss | — | — | 0 |
| U07 | unanswerable | abstain_absence | cache_miss | cache_miss | — | — | 0 |

## Détail — jeu tenu à l'écart (H01–H10)
| ID | Type | Comportement | Pipeline | Clés citations | Clés réponse | Chiffres bloqués |
|---|---|---|---|---|---|---|
| H01 | direct | answer | cache_miss | — | — | 0 |
| H02 | direct | answer | cache_miss | — | — | 0 |
| H03 | direct | answer | cache_miss | — | — | 0 |
| H04 | direct | answer | cache_miss | — | — | 0 |
| H05 | cross | answer | cache_miss | — | — | 0 |
| H06 | cross | answer | cache_miss | — | — | 0 |
| H07 | cross | answer | cache_miss | — | — | 0 |
| H08 | cross | answer | cache_miss | — | — | 0 |
| H09 | cross | answer | cache_miss | — | — | 0 |
| H10 | cross | answer | cache_miss | — | — | 0 |

## Reproduction
```powershell
.venv\Scripts\python.exe scripts\26_eval_answers.py --offline
```

Fichier généré : `data/processed/week_4/eval_week4.md`.
