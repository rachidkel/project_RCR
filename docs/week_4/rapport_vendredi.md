# Rapport Semaine 4 — Pharmeazor

**Date** : 04 décembre 2026  
**Objectif de la semaine (Raisonnement — Difficulté 7)** :
1. Écrire des règles explicites et les combiner au raisonnement du LLM.
2. Réussir des chaînes multi-étapes sur le graphe.

---

## 1. Client LLM et pipeline de réponse (Lot W1 — Mohamed Seghir Ali DAFRI / `MouH`)

**Livrables** : `src/pharmeazor/llm.py`, `src/pharmeazor/answer.py`, `scripts/22_ask.py`, `tests/test_llm.py` (12 tests), `tests/test_answer.py` (28 tests), `data/cache/llm_cache.jsonl`, [section_1_llm_answer.md](section_1_llm_answer.md).

- **Garde-fous d'API (`LLMClient`)** : modèle imposé `openai/gpt-oss-120b` uniquement, budget max par prompt (3 000 tokens estimés), cache JSONL engagé dans le dépôt, mode `--offline` strict (0 appel réseau), gestion des erreurs 429/5xx sans jamais basculer de modèle.
- **Format de réponse en 4 parties (`Answer`)** : `(a)` réponse courte, `(b)` explication, `(c)` citations avec source, rang d'autorité, édition et date de collecte, `(d)` confiance (`élevée`, `moyenne`, `faible`) et limites.
- **Usage réel** : 12 appels API consommés lors de la calibration (1 smoke test + 11 réponses), relecture à 0 appel depuis le cache. Les questions hors périmètre (ex. *« Quel médicament prendre pour mes douleurs dentaires ? »*) sont refusées sans appel au LLM.

---

## 2. Chaînes multi-étapes sur le graphe (Lot W2 — Rachid Anis KELLIL / `rachidkel`)

**Livrables** : `src/pharmeazor/chains.py`, `scripts/23_chain_demo.py`, `tests/test_chains.py` (12 tests), [section_2_chains.md](section_2_chains.md).

`run_chain(question, analysis, retriever, graph)` exécute 6 étapes tracées (`entities`, `pairs`, `levels`, `absences`, `equivalents`, `rcp`) pour toute question comportant 2 médicaments ou plus :

| Question de démonstration (`23_chain_demo.py`) | Paires | Directes | Classe | Indirectes (`related_class`) | Absences | Niveau max |
|---|---:|---:|---:|---:|---:|---|
| **Mission Q3** : Amlodipine + Ibuprofène | 1 | 0 | 0 | 8 passages / 4 classes | 1 | aucun (`—`) |
| **Ordonnance fictive (4 médicaments)** : ramipril, HCTZ, ibuprofène, amoxicilline + acide clavulanique | 9 | 0 | 3 | 0 | 6 | `Précaution d'emploi` |
| **Fluoxétine + Tramadol** | 1 | 2 | 0 | 0 | 0 | `Association déconseillée` |

- Les spécialités combinées (ex. `amoxicilline + acide clavulanique`) sont découpées en DCI unitaires sans être appariées entre elles.
- Les équivalents proposés excluent strictement les produits retirés ou non renouvelés (statut `actif` uniquement).
- L'absence d'entrée directe ou de classe (ex. Amlodipine + Ibuprofène, Acide clavulanique) est explicitement signalée comme une limite (*absence $\neq$ absence de risque*).

---

## 3. Règles explicites et réconciliation des sources (Lot W3 — Anis FERRAH / `anis101`)

**Livrables** : `src/pharmeazor/rules.py`, `config/sources.yaml`, `scripts/24_find_conflicts.py`, `data/processed/week_4/conflicts_candidates.csv`, `tests/test_rules.py`, [section_3_rules_sources.md](section_3_rules_sources.md).

- **Hiérarchie et sévérité (`apply_rules`)** : tri par rang d'autorité (ANPP rang 1 > MIPH/DZ rang 2 > ANSM/EMA rang 3 > Pharm'Net/DwaDZ rang 4) ; conservation du niveau de sévérité maximal (`contre-indication > association déconseillée > précaution d'emploi > à prendre en compte`) sans jamais promouvoir une preuve indirecte (`related_class`) au rang d'interaction directe.
- **Alertes obligatoires** : signalement explicite des sources de rang 4 (*« source non officielle (rang 4) : à recouper »*) et des RCP topiques (*« RCP d'une forme topique : ne pas transposer à la forme orale »*, ex. `GELFEN 5 % Gel` pour l'ibuprofène).
- **Référentiel `config/sources.yaml`** : les 7 `source_id` du corpus sont renseignés (édition, date de collecte, URL, cas 1/2/3), permettant l'affichage automatique des dates dans chaque citation.
- **Correction `ordonnance` dans `query.py`** : *« Vérifier cette ordonnance : ramipril et ibuprofène »* est accepté (`out_of_scope = False`), tandis que *« Rédige-moi une ordonnance »* est refusé (`out_of_scope = True`).
- **Détection de conflits** : `scripts/24_find_conflicts.py` a généré **1 291 conflits candidats** dans `conflicts_candidates.csv` (marques, dosages et statuts MIPH août 2026 vs export DZ 2018).

---

## 4. Contrôle déterministe des chiffres et dosages (Lot W4 — Anis Fares HAMMOUDI / `anishammoudi`)

**Livrables** : `src/pharmeazor/numbers.py`, `tests/test_numbers.py`, améliorations lexique (H09), [section_4_numbers.md](section_4_numbers.md).

- **Vérification verbatim (`check_numbers`)** : extrait les quantités avec unités (`500 mg`, `3 g/j`, `4 heures`) après suppression des références `[1]`, `passages (3 et 4)`. Tout chiffre absent des passages cités est bloqué et masqué par `[chiffre bloqué]` dans la réponse finale.
- **Extraction dosage/forme (`extract_dosage_form`)** : structuration des requêtes pour les questions multi-présentations (`Q10`, `Q17`).
- **Correction lexique H09** : *« amiloride et potassium »* résout correctement `AMILORIDE` et `POTASSIUM` séparément.

---

## 5. Évaluation des réponses et analyse d'erreurs (Lot W5 — Oualid DRICI / `Wilouuuu`)

**Livrables** : `src/pharmeazor/answer_eval.py`, `scripts/26_eval_answers.py`, `tests/test_answer_eval.py` (11 tests), `data/processed/week_4/eval_week4.md`, [section_5_evaluation.md](section_5_evaluation.md), relecture [review_w5_mohexe1.md](review_w5_mohexe1.md).

- **Résultats hors ligne (`eval_week4.md`, depuis `llm_cache.jsonl`)** :
  - **41 questions du jeu de test (0 `cache_miss`)** : Pipeline vs Modèle seul — Format complet **87,8 % vs 0,0 %**, Clés de réponse dans la réponse (19 questions avec clés) **89,5 % vs 31,6 %**, Clés dans les passages cités **89,5 %**, Refus exacts **95,1 %**, Abstentions exactes **71,4 %** (5/7), **3** chiffres inventés bloqués.
  - **10 questions tenues à l'écart (`H01–H10`)** : Pipeline vs Modèle seul — Format complet **70,0 % vs 0,0 %**, Clés de réponse **87,5 % vs 25,0 %**, Clés dans les citations **87,5 %**, Refus exacts **100,0 %**, **2** chiffres inventés bloqués (`H04` reste en `cache_miss` lors de la relecture `--offline`).
  - **Appels API cumulés** : 113 appels enregistrés dans `data/cache/llm_cache.jsonl`.
- **Analyse d'erreurs (cas concrets remontés par W1)** :
  1. Généralisation non étayée (*« concerne les formes orales classiques »*) $\rightarrow$ drapeau RCP topique (W3) + vérification phrase par phrase prévue en semaine 5.
  2. Classe mentionnée sans citation (*ARA II*) $\rightarrow$ contrôle de fidélité au niveau phrase (semaine 5).
  3. Confusion de source (*MIPH* nommé *ANPP*) $\rightarrow$ métadonnées de source imposées par `source_info()` (W3).

---

## 6. Intégration, démonstration et CI (Lot W6 — Mohamed Ali BAGHRICHE / `mohexe1`)

- **Vérification des deux objectifs Semaine 4 (`scripts/27_week4_demo.py`)** :
  - **Règles explicites + LLM** : refus hors périmètre à 0 appel, blocage de `4 g/j` inventé par `check_numbers`, dates issues de `sources.yaml` affichées dans `22_ask.py --offline "Quel est le dosage disponible du paracétamol ?"` (1 appel depuis le cache, alerte rang 4 affichée).
  - **Chaînes multi-étapes sur le graphe** : `23_chain_demo.py` et `27_week4_demo.py` exécutent les 6 étapes sur Q3, l'ordonnance à 4 médicaments et Fluoxétine + Tramadol sans erreur.
- **Intégration continue (`.github/workflows/ci.yml`)** : exécution hors ligne avec `GROQ_API_KEY=""`, validation des identifiants gold (`scripts/check_gold.py`) et scan de secrets (`! git grep -nE "gsk_[A-Za-z0-9]{20,}"`).
- **Non-régression** : **207 tests passants** (`pytest tests -q`), résultats semaine 3 inchangés (`scripts/14_eval_week3.py --bm25-only`, empreinte `enrich.py` `929badcfdcda`).
- **Retours semaine 3 de l'enseignant traités** : [docs/sources.md](../sources.md) (tableau complet des 7 sources, localisation des 33 RCP ANPP, statut Pharm'Net) et [docs/week_3/graph_verification.md](../week_3/graph_verification.md) (fiche Q3, 3 requêtes d'exemple, 6 échecs sur 45).

---

## Limites connues (traitées en semaine 5)

- Sur la question de mission, la posologie maximale n'apparaît pas dans la réponse : le passage RCP 4.2 est trouvé par la chaîne mais n'entre pas dans les 6 passages transmis au modèle.
- Le modèle peut encore formuler dans son texte un niveau tiré d'une preuve indirecte, même si les règles ne l'ajoutent pas ; la vérification des citations phrase par phrase prévue en semaine 5 traitera ce cas.
- Les 1 291 conflits candidats portent une annotation automatique ; 10 cas annotés à la main viendront avec le travail sur les désaccords entre sources.
- La relecture hors ligne de `26_eval_answers.py` est exacte sur la machine qui a rempli le cache. Sur une autre machine, des passages à score BM25 identique peuvent sortir dans un autre ordre : le prompt change et la question passe en `cache_miss` (5 questions du jeu de test sur une seconde machine : C09, T03, T04, U02, U05). Les questions à plusieurs médicaments, qui passent par la chaîne, ne sont pas concernées. Correctif prévu : départager les égalités par identifiant de passage, puis remplir le cache une fois.

---

## 7. Tableau des contributions (noms complets)

| Membre | Lot | PR / Commits principaux | Livrables principaux |
|---|---|---|---|
| **Mohamed Seghir Ali DAFRI** (`MouH`) | **W1** | PR #8, PR #9 (`213c037`..`5c31217`) | `llm.py`, `answer.py`, `22_ask.py`, cache LLM, `section_1_llm_answer.md` |
| **Rachid Anis KELLIL** (`rachidkel`) | **W2** | PR #10 (`25f8748`..`f681ee0`) | `chains.py`, `23_chain_demo.py`, `test_chains.py`, `section_2_chains.md` |
| **Anis FERRAH** (`anis101`) | **W3** | `d18b08b`, `d21ee6f`, `253c9a4` — commits directs sur `main`, sans PR | `rules.py`, `sources.yaml`, `24_find_conflicts.py`, fix `ordonnance`, `section_3_rules_sources.md` |
| **Anis Fares HAMMOUDI** (`anishammoudi`) | **W4** | `0d4659d`, `41c0d02` — commits directs sur `main`, sans PR | `numbers.py`, `test_numbers.py`, fix lexique H09, `section_4_numbers.md` |
| **Oualid DRICI** (`Wilouuuu`) | **W5** | PR #11 (`02e8243`..`5c6b03c`) | `answer_eval.py`, `26_eval_answers.py`, `eval_week4.md`, `section_5_evaluation.md` |
| **Mohamed Ali BAGHRICHE** (`mohexe1`) | **W6** | `1a9bf58`, `2a20d1a`, `980ae29`, `6170dbe` — commits directs sur `main`, sans PR | `27_week4_demo.py`, `ci.yml`, `review_w5_mohexe1.md`, `rapport_vendredi.md`, `docs/sources.md`, `graph_verification.md` |

### Commandes de reproduction hors ligne

```powershell
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe scripts\23_chain_demo.py
.venv\Scripts\python.exe scripts\27_week4_demo.py
.venv\Scripts\python.exe scripts\22_ask.py --offline "Quel est le dosage disponible du paracétamol ?"
.venv\Scripts\python.exe scripts\22_ask.py --offline "Quel médicament prendre pour mes douleurs dentaires ?"
.venv\Scripts\python.exe scripts\26_eval_answers.py --offline
```
