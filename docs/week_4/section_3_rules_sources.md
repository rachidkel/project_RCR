# 3. Règles explicites et réconciliation des sources (W3)

## 3.1 Objectif

Le modèle de langage rédige la réponse, mais **les règles explicites décident** de la hiérarchie d'autorité, du niveau d'interaction retenu, des avertissements obligatoires et du traitement des désaccords entre sources. Dès sa présence dans `src/pharmeazor/rules.py`, `answer()` remplace automatiquement ses versions de repli par `apply_rules` et `source_info`.

## 3.2 Référentiel des sources (`config/sources.yaml`)

Les 7 identifiants de sources présents dans `corpus.jsonl` sont renseignés dans `config/sources.yaml` (nom, rang d'autorité de 1 à 4, édition, date de collecte, URL et cas réglementaire 1/2/3 issus de `docs/week_1/legal_sources.md`, `docs/sources/` et des manifestes `data/raw/`) :

| `source_id` | Rang | Cas | Édition | Date de collecte |
|---|---:|:---:|---|---|
| `S_ANPP_RCP` | 1 | 2 | RCP en vigueur à la date de collecte | `2026-11-21` *(date du chunk prioritaire)* |
| `S_MIPH_NOMENCLATURE` | 2 | 1 | août 2026 | `2026-11-10` |
| `S_DZ_NOMENCLATURE` | 2 | 1 | registre MIPH circa 2018 | `2026-11-15` |
| `S_ANSM_THESAURUS` | 3 | 2 | septembre 2023 | `2026-11-10` |
| `S_EMA` | 3 | 1 | EPAR Open Data UE (2026-11-13) | `2026-11-13` |
| `S_PHARMNET` | 4 | 2 | snapshot API 2026-11-13 | `2026-11-13` |
| `S_DWA` | 4 | 3 | échantillon manuel résiduel | `2026-11-13` |

`source_info(source_id, metadata)` donne toujours priorité à la date de collecte propre au passage (notamment chaque RCP ANPP) avant de se replier sur `config/sources.yaml`.

## 3.3 Règles explicites (`src/pharmeazor/rules.py`)

`apply_rules(evidence, analysis)` retourne un `RuleReport(kept, flagged, max_level, absence_notes, conflicts, refusal)` :

1. **Filtrage des registres sur les interactions** : pour toute question d'intention `interaction` ou `contraindication`, les fiches des registres (`nomenclature`, `nomenclature_dz`, `pharmnet`, `dwa`) sont écartées.
2. **Règle d'or (autorité)** : les passages conservés sont triés par `authority_rank` croissant (ANPP rang 1 en tête ; à rang égal, la nomenclature MIPH août 2026 prime sur l'export DZ 2018).
3. **Gravité maximale et niveaux conditionnels** : le niveau le plus grave parmi `Contre-indication > Association déconseillée > Précaution d'emploi > A prendre en compte` est retenu sans jamais provenir d'une preuve indirecte (`related_class`). Lorsque le Thésaurus attache un seuil posologique au niveau (ex. acide acétylsalicylique `>=1g par prise et/ou >=3g par jour` ou méthotrexate `> 20 mg/semaine`), la condition est conservée avec `max_level` et signalée dans `flagged`.
4. **Signalements obligatoires** :
   - Source non officielle (rang ≥ 4) : `source non officielle (rang 4) : à recouper`.
   - Preuve indirecte (`related_class`) : `preuve indirecte : interaction de classe voisine`.
   - RCP topique ANPP (`gel`, `crème`, `pommade`, `collyre`, `patch`, `solution cutanée`…) : `RCP d'une forme topique : ne pas transposer à la forme orale` (couvre notamment `GELFEN 5 %, Gel`).
   - Désaccord entre registres sur une même DCI : enregistré dans `conflicts` et signalé sur la source de rang/édition inférieur.
5. **Absence ≠ sécurité et filet de refus** : `absence_notes` rappelle explicitement qu'une absence d'entrée n'équivaut pas à une absence de risque lorsqu'aucune interaction directe n'est présente ; `refusal` bloque en dernier ressort les demandes de prescription personnalisée.

## 3.4 Correction du faux refus sur « ordonnance » (`src/pharmeazor/query.py`)

La vérification d'une ordonnance existante relève du rôle du pharmacien : seule la **rédaction** ou demande de prescription doit être refusée. Le motif de `MEDICAL_ADVICE_PATTERNS` a été restreint à la prescription active (`prescrire`, `que dois-je prescrire`, `rédiger une ordonnance`, `rédige-moi une ordonnance`, etc.) :
- `"Vérifier cette ordonnance : ramipril et ibuprofène"` → acceptée (`out_of_scope=False`, `intent="interaction"`, entités `RAMIPRIL`, `IBUPROFENE`).
- `"Rédige-moi une ordonnance"` → refusée (`out_of_scope=True`, sans appel au modèle).

## 3.5 Détection des désaccords inter-registres (`scripts/24_find_conflicts.py`)

`scripts/24_find_conflicts.py` compare par DCI canonique (`canonical_key`) la nomenclature MIPH (active, non renouvelés, retraits), l'export algérien 2018 et Pharm'Net, et écrit **1 291** candidats annotés dans `data/processed/week_4/conflicts_candidates.csv` :

| Type de désaccord | Effectif | Exemple concret |
|---|---:|---|
| `statut_export_dz_vs_miph_pharmnet` | 490 | Marques de l'export 2018 devenues `non_renouvele` ou `retire` |
| `dosages_miph_vs_export_dz` | 383 | Paracétamol : 16 dosages actifs MIPH 2026 vs 24 dans l'export 2018 |
| `marques_miph_vs_export_dz` | 332 | **[T03] Ramipril** : `RAMIPRIL IVAL`, `RAMITEC`, `RENIPRIL` présents en 2018, absents de MIPH 2026 |
| `marques_miph_vs_pharmnet` | 82 | Écarts de spécialités enregistrées entre MIPH (rang 2) et Pharm'Net (rang 4) |
| `classe_suspecte_pharmnet` | 4 | **[T04] Clarithromycine** classée dans `Métabolisme, Diabète & Nutrition` par Pharm'Net |

## 3.6 Vérification

```powershell
.venv\Scripts\python.exe scripts\24_find_conflicts.py
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe scripts\check_gold.py
.venv\Scripts\python.exe scripts\14_eval_week3.py --bm25-only
```

- Suite de tests hors ligne (`tests/test_rules.py` : 10 tests, `tests/test_query.py` : 18 tests) : **145 passed, 1 skipped** (test FAISS ignoré sans index dense).
- Gold (`scripts/check_gold.py`) : **52 identifiants vérifiés** sur 23 questions.
- Métriques semaine 3 (`scripts/14_eval_week3.py --bm25-only`) inchangées : L2 Entity F1 `0.957`, Intent accuracy `0.957`, Abstention accuracy `0.957` ; BM25 MRR `raw` `0.100`, `normalized` `0.521`, `graph` `0.305`, `normalized+graph` `0.630`.
- Empreinte `enrich.py` du jeu tenu à l'écart (H01–H10) inchangée : `929badcfdcda`.
