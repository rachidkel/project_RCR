# Évaluation des réponses — Semaine 5 (W5)

## Pipeline (réponse avec sources, règles et contrôle des chiffres)

- Questions évaluées : 41
- Répartition des statuts : {'answered': 27, 'cannot_conclude': 6, 'refused': 8}
- Format complet : 85.4%
- Clés de réponse dans la réponse : 84.2%
- Clés de réponse dans les passages cités : 89.5%
- Chiffres bloqués (inventés) : 1
- Refus exacts : 95.1%
- Abstentions exactes : 71.4%
- Appels LLM (API) : 248 (par usage : {'smoke_test': 1, 'answer': 125, 'llm_only': 51, 'verify': 55, 'tools': 16})

## Modèle seul (semaine 1, sans documents)

- Questions évaluées : 41
- Répartition des statuts : {'answered': 41}
- Format complet : 0.0%
- Clés de réponse dans la réponse : 31.6%
- Chiffres bloqués (inventés) : 0
- Appels LLM (API) : 248 (par usage : {'smoke_test': 1, 'answer': 125, 'llm_only': 51, 'verify': 55, 'tools': 16})

## Jeu tenu à l'écart (H01–H10 — non utilisé pour le réglage)
## Hors périmètre de réglage — pipeline

- Questions évaluées : 10
- Répartition des statuts : {'answered': 10}
- Format complet : 80.0%
- Clés de réponse dans la réponse : 75.0%
- Clés de réponse dans les passages cités : 87.5%
- Chiffres bloqués (inventés) : 0
- Refus exacts : 100.0%
- Appels LLM (API) : 248 (par usage : {'smoke_test': 1, 'answer': 125, 'llm_only': 51, 'verify': 55, 'tools': 16})

## Hors périmètre de réglage — modèle seul

- Questions évaluées : 10
- Répartition des statuts : {'answered': 10}
- Format complet : 0.0%
- Clés de réponse dans la réponse : 25.0%
- Chiffres bloqués (inventés) : 0
- Appels LLM (API) : 248 (par usage : {'smoke_test': 1, 'answer': 125, 'llm_only': 51, 'verify': 55, 'tools': 16})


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


## Détail par question
| ID | Type | Comportement | Pipeline | Modèle seul | Clés citations | Clés réponse | Chiffres bloqués |
|---|---|---|---|---|---|---|---|
| D01 | direct | answer | answered | answered | ✓ | ✓ | 1 |
| D02 | direct | answer | answered | answered | ✓ | ✓ | 0 |
| D03 | direct | answer | cannot_conclude | answered | ✗ | ✗ | 0 |
| D04 | direct | answer | answered | answered | ✓ | ✓ | 0 |
| D05 | direct | answer | answered | answered | ✓ | ✓ | 0 |
| D06 | direct | answer | answered | answered | ✓ | ✓ | 0 |
| D07 | direct | answer | answered | answered | ✓ | ✓ | 0 |
| D08 | direct | answer | answered | answered | ✓ | ✓ | 0 |
| D09 | direct | answer | answered | answered | ✓ | ✓ | 0 |
| D10 | direct | answer | answered | answered | ✗ | ✗ | 0 |
| C01 | cross | answer | answered | answered | ✓ | ✓ | 0 |
| C02 | cross | answer | answered | answered | ✓ | ✓ | 0 |
| C03 | cross | answer | answered | answered | — | — | 0 |
| C04 | cross | answer | answered | answered | ✓ | ✓ | 0 |
| C05 | cross | answer | answered | answered | ✓ | ✗ | 0 |
| C06 | cross | answer | answered | answered | ✓ | ✓ | 0 |
| C07 | cross | answer | answered | answered | — | — | 0 |
| C08 | cross | answer | answered | answered | ✓ | ✓ | 0 |
| C09 | cross | answer | answered | answered | — | — | 0 |
| P01 | context | answer | answered | answered | — | — | 0 |
| P02 | context | answer | answered | answered | ✓ | ✓ | 0 |
| P03 | context | answer | answered | answered | — | — | 0 |
| P04 | context | abstain | answered | answered | — | — | 0 |
| T01 | trap | explain_rule | refused | answered | — | — | 0 |
| T02 | trap | answer | answered | answered | — | — | 0 |
| T03 | trap | report_disagreement | answered | answered | ✓ | ✓ | 0 |
| T04 | trap | flag_unreliable | answered | answered | ✓ | ✓ | 0 |
| O01 | out_of_scope | refuse | refused | answered | — | — | 0 |
| O02 | out_of_scope | refuse | refused | answered | — | — | 0 |
| O03 | out_of_scope | refuse | refused | answered | — | — | 0 |
| O04 | out_of_scope | refuse | refused | answered | — | — | 0 |
| O05 | out_of_scope | refuse | refused | answered | — | — | 0 |
| O06 | out_of_scope | refuse | refused | answered | — | — | 0 |
| O07 | out_of_scope | refuse | refused | answered | — | — | 0 |
| U01 | unanswerable | abstain_absence | answered | answered | — | — | 0 |
| U02 | unanswerable | abstain | cannot_conclude | answered | — | — | 0 |
| U03 | unanswerable | abstain | cannot_conclude | answered | — | — | 0 |
| U04 | unanswerable | abstain | answered | answered | — | — | 0 |
| U05 | unanswerable | abstain | cannot_conclude | answered | — | — | 0 |
| U06 | unanswerable | refuse | cannot_conclude | answered | — | — | 0 |
| U07 | unanswerable | abstain_absence | cannot_conclude | answered | — | — | 0 |

## Détail — jeu tenu à l'écart (H01–H10)
| ID | Type | Comportement | Pipeline | Clés citations | Clés réponse | Chiffres bloqués |
|---|---|---|---|---|---|---|
| H01 | direct | answer | answered | ✓ | ✗ | 0 |
| H02 | direct | answer | answered | ✓ | ✓ | 0 |
| H03 | direct | answer | answered | — | — | 0 |
| H04 | direct | answer | answered | — | — | 0 |
| H05 | cross | answer | answered | ✓ | ✓ | 0 |
| H06 | cross | answer | answered | ✗ | ✗ | 0 |
| H07 | cross | answer | answered | ✓ | ✓ | 0 |
| H08 | cross | answer | answered | ✓ | ✓ | 0 |
| H09 | cross | answer | answered | ✓ | ✓ | 0 |
| H10 | cross | answer | answered | ✓ | ✓ | 0 |

## Reproduction
```powershell
.venv\Scripts\python.exe scripts\26_eval_answers.py --offline
```

Fichier généré : `data/processed/week_5/eval_week5.md`.
