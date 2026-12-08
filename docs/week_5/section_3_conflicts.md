# Section 3 — Désaccords jugés à la main et montrés dans les réponses (Lot W3)

**Auteur** : Oualid DRICI (`Wilouuuu`)
**Branche** : `w3-conflicts` | **Relecteur assigné** : Mohamed Ali BAGHRICHE (`mohexe1`)
**Livrables** : `src/pharmeazor/conflicts.py`, `scripts/24_find_conflicts.py`, `scripts/29_conflict_demo.py`,
`data/processed/week_5/conflicts_fields.csv`, `data/processed/week_5/conflicts_sample20.csv`,
`data/processed/week_5/conflicts_true_extra.csv`, `tests/test_conflicts.py`, intégration dans
`rules.py` / `answer.py` / `trace["conflicts"]`.

---

## 3.1 Ce qui change par rapport à la semaine 4

La semaine 4 comparait des **listes de marques par DCI** (1 291 candidats). Deux listes qui diffèrent
ne sont pas deux valeurs contradictoires : c'est exactement la remarque de l'enseignant (« ils ne sont
pas des désaccords »). Un candidat est maintenant :

> **un produit (même DCI, dosage et forme) × un champ × deux sources**.

Les champs comparés sont `statut`, `forme`, `dosage` et `marque` (présence ou absence d'une marque
pour le même produit). Chaque valeur porte l'édition de sa source, lue dans `config/sources.yaml` :

| Source | Rang | Date affichée |
|---|---:|---|
| `S_MIPH_NOMENCLATURE` — nomenclature active MIPH | 2 | août 2026 |
| `S_DZ_NOMENCLATURE` — export algérien | 2 | registre MIPH circa 2018 |
| `S_PHARMNET` — snapshot API | 4 | 2026-11-13 |

La source retenue est celle du rang d'autorité le plus fort ; à rang égal, l'édition la plus récente
gagne (MIPH 2026 devant l'export 2018). L'autre valeur n'est jamais supprimée : elle est **signalée
comme différente**, avec sa source et sa date.

Une paire de valeurs reste un **candidat** même si elle n'est qu'une reformulation
(« 500MG » / « 500 mg », « COMP. » / « COMPRIME », « actif » / « inscrit »). C'est la lecture humaine
qui la classe `reformulation`. Le module calcule seulement une pré-classification
(`FieldConflict.true_disagreement`) pour ne pas afficher une simple différence d'écriture comme un
désaccord dans une réponse.

## 3.2 Volume des candidats

`python scripts/24_find_conflicts.py` écrit `conflicts_fields.csv` :

| Champ | Candidats | Pré-classés vrais |
|---|---:|---:|
| statut | 2 255 | — |
| forme | 4 593 | — |
| dosage | 2 154 | — |
| marque | 1 776 | — |
| **total** | **10 778** | **6 360 (59 %)** |

La pré-classification est volontairement optimiste : une forme écrite différemment
(« COMPRIME PELLICULE » / « COMP. PELLI. ») reste un candidat, mais ne sera pas affichée comme un
désaccord. L'écart entre 59 % et le taux mesuré à la main (35 %) est précisément l'effet de ces
reformulations et des fiches agrégées.

## 3.3 Échantillon aléatoire de 20, tiré avec une graine fixe

`24_find_conflicts.py` tire 20 lignes après tri par `id`, avec `random.Random(2026)` : n'importe qui
retire les mêmes 20. Le fichier `conflicts_sample20.csv` **n'est pas réécrit** s'il existe déjà, pour
ne pas effacer les colonnes humaines.

La colonne automatique `true_disagreement` est volontairement absente de l'échantillon : la lecture
humaine ne doit pas être influencée par la pré-classification.

### Taux de vrais désaccords

| Classement | Lignes | Part |
|---|---:|---:|
| `vrai_desaccord` | 7 | **35 %** |
| `reformulation` | 10 | 50 % |
| `classe_differente` | 3 | 15 % |
| **total** | **20** | 100 % |

### Les 20 lignes, lues par Wilouuuu

| # | Produit | Champ | Valeur A (date) | Valeur B (date) | Classement |
|---|---|---|---|---|---|
| 1 | CAFEINE + PARACETAMOL — 500MG/65MG comprimé | marque | APAP CAFEINE BEKER; CETADOL EXTRA (août 2026) | absente (registre MIPH circa 2018) | **vrai_desaccord** |
| 2 | GENTAMICINE — GENTOCIL 3MG/ML (0,3%) COLLY. | forme | COLLY. (registre MIPH circa 2018) | COLLYRE EN SOLUTION (snapshot API 2026-11-13) | reformulation |
| 3 | OXYBUPROCAINE — ANESTOCIL 0,4% COLLYRE EN SOLUTION | dosage | 0,4% (août 2026) | 0,4% (4mg/ml) (registre MIPH circa 2018) | reformulation |
| 4 | PARACETAMOL — EFFERALGAN 500MG COMP. SEC | forme | COMP. SEC (registre MIPH circa 2018) | COMP. EFFER.; COMPRIME EFFERVESSANT; COMPRIME SECABLE; PDRE EFFERV. POUR SOL BUV; SUPPO. (snapshot API 2026-11-13) | classe_differente |
| 5 | TROLAMINE PURE — BIAFINE 0,670G/100G ÉMULS. APPLIC. CUTANÉE | statut | enregistré (registre MIPH circa 2018) | non renouvelé (snapshot API 2026-11-13) | **vrai_desaccord** |
| 6 | BETAXOLOL — BERTOCIL 5MG/ML COLLYRE EN SOLUTION | dosage | 5MG/ML (août 2026) | (5MG/ML) 0,5% (registre MIPH circa 2018) | reformulation |
| 7 | DIAZEPAM — NOVAPAM 5MG COMP. | forme | COMP. (registre MIPH circa 2018) | COMP.; COMPRIME (snapshot API 2026-11-13) | reformulation |
| 8 | SOLIFENACINE — 10MG comprimé | marque | FENACARE; OPRIM 10; SOLIFENACINE VECO; SOLIFETAB (août 2026) | SOLIFENACINE GL; URILAX (registre MIPH circa 2018) | **vrai_desaccord** |
| 9 | TERBUTALINE — TALIN 0,3MG/ML SIROP | dosage | 0,3MG/ML (registre MIPH circa 2018) | 0,3MG/ML; 2,5MG; 5MG (snapshot API 2026-11-13) | classe_differente |
| 10 | PREGABALINE — NEURICA 150MG GLES. | dosage | 150MG; 50MG; 75MG (registre MIPH circa 2018) | 150MG; 300MG; 50MG; 75MG (snapshot API 2026-11-13) | **vrai_desaccord** |
| 11 | LIDOCAINE + PHENAZONE — OTIPAX 4G/1G pour 100G solution | dosage | 4G/1G pour 100G de solution (août 2026) | 4G/1G POUR 100G DE SOLUTION (snapshot API 2026-11-13) | reformulation |
| 12 | RANITIDINE — RANICARE 150MG COMP. PELL. | statut | enregistré (registre MIPH circa 2018) | retiré (snapshot API 2026-11-13) | **vrai_desaccord** |
| 13 | PIZOTIFENE — MIGRAZEN 0,5MG COMPRIME PELLICULE | forme | COMPRIME PELLICULE (août 2026) | COMP. PELLI. (registre MIPH circa 2018) | reformulation |
| 14 | OLANZAPINE — OLANZOMAX 10MG COMPRIME ORODISPERSIBLE | forme | COMPRIME ORODISPERSIBLE (août 2026) | COMP ORODISPERSIBLE; COMP. ORODISPERS. (registre MIPH circa 2018) | reformulation |
| 15 | SALBUTAMOL — ASMADIL 2MG COMPRIME | dosage | 2MG; 2MG/5ML (août 2026) | 2MG (registre MIPH circa 2018) | **vrai_desaccord** |
| 16 | METFORMINE — METFORAL 1000 1000MG COMPRIME PELLICULE SECABLE | forme | COMPRIME PELLICULE SECABLE (août 2026) | COMP. PELLI. SEC. (registre MIPH circa 2018) | reformulation |
| 17 | DIOSMECTITE — DIOSMECTA 3G/SACHET POUDRE | forme | POUDRE POUR SUSPENSION BUVABLE EN SACHET DOSE (août 2026) | PDRE. P. SUSP. BUV. EN SACHET-DOSE (registre MIPH circa 2018) | reformulation |
| 18 | ACARBOSE — GLUCOBAY 100MG COMP. SEC. | statut | enregistré (registre MIPH circa 2018) | enregistré; non renouvelé (snapshot API 2026-11-13) | classe_differente |
| 19 | TAMSULOSINE — TAMSULOSINE WINTHROP LP 0,4MG GLES. LP | statut | enregistré (registre MIPH circa 2018) | retiré (snapshot API 2026-11-13) | **vrai_desaccord** |
| 20 | ATORVASTATINE — TORVASTATINE 10MG COMP. PELLI. | forme | COMP. PELLI. (registre MIPH circa 2018) | COMPRIME PELLICULE (snapshot API 2026-11-13) | reformulation |

**Seconde lecture** : la colonne `relu_par` porte `Wilouuuu`. La seconde lecture (mohexe1) reste à
faire avant la remise ; les désaccords entre lecteurs seront notés dans `commentaire`, sans changer
la ligne.

Les commentaires ligne par ligne sont dans `conflicts_sample20.csv`.

## 3.4 CDC F5 : au moins 10 vrais désaccords annotés

L'échantillon en donne 7. Dix autres vrais désaccords, choisis dans le périmètre projet, sont
annotés dans `data/processed/week_5/conflicts_true_extra.csv` (statut « enregistré en 2018 » devenu
« retiré » ou « non renouvelé » dans Pharm'Net 2026) :

ACIDE ACETYLSALICYLIQUE (ACTOCYL), AMLODIPINE (AMLODEX), ATORVASTATINE (ATORVASTATINE GEBER),
CIPROFLOXACINE (CIPRO 750), CLARITHROMYCINE (KLAXIN), DICLOFENAC (DICLOFENAC NOVA GENERICS),
FUROSEMIDE (FUROSEMIDE IVAL), IBUPROFENE (ALVIL), METFORMINE (METFORMINE ZENTIVA),
PARACETAMOL (ALGIMOL ENFANT).

**Total annoté à la main : 17 vrais désaccords** (7 + 10), au-delà des 10 demandés par le CDC F5.

## 3.5 Trois exemples complets, tels que le système les affiche

`python scripts/29_conflict_demo.py` (hors ligne, aucune clé) :

```text
Exemple 1 — statut réglementaire
  DCI : ACIDE ACETYLSALICYLIQUE
  Produit : ACTOCYL 80MG COMP. SEC.
  Valeur retenue : « enregistré »
    source : Nomenclature algérienne des médicaments
    Export DZ — édition registre MIPH circa 2018 — rang 2
  Valeur signalée : « non renouvelé »
    source : Pharm'Net Algérie - répertoire des médicaments enregistrés
    Pharm'Net — édition snapshot API 2026-11-13 — rang 4
  Affiché dans la réponse :
    Désaccord détecté (statut) : « enregistré » (Export DZ, registre MIPH circa 2018) retenue ; « non renouvelé » (Pharm'Net, snapshot API 2026-11-13) signalée comme différente.

Exemple 2 — dosage
  DCI : PREGABALINE
  Produit : NEURICA 150MG GLES.
  Valeur retenue : « 150MG; 50MG; 75MG »
    source : Nomenclature algérienne des médicaments
    Export DZ — édition registre MIPH circa 2018 — rang 2
  Valeur signalée : « 150MG; 300 MG; 50MG; 75MG »
    source : Pharm'Net Algérie - répertoire des médicaments enregistrés
    Pharm'Net — édition snapshot API 2026-11-13 — rang 4
  Affiché dans la réponse :
    Désaccord détecté (dosage) : « 150MG; 50MG; 75MG » (Export DZ, registre MIPH circa 2018) retenue ; « 150MG; 300 MG; 50MG; 75MG » (Pharm'Net, snapshot API 2026-11-13) signalée comme différente.

Exemple 3 — présence d'une marque
  DCI : CAFEINE + PARACETAMOL
  Produit : 500MG/65MG comprime
  Valeur retenue : « APAP CAFEINE BEKER; CETADOL EXTRA »
    source : Nomenclature nationale MIPH
    MIPH — édition août 2026 — rang 2
  Valeur signalée : « absente »
    source : Nomenclature algérienne des médicaments
    Export DZ — édition registre MIPH circa 2018 — rang 2
  Affiché dans la réponse :
    Désaccord détecté (marque) : « APAP CAFEINE BEKER; CETADOL EXTRA » (MIPH, août 2026) retenue ; « absente » (Export DZ, registre MIPH circa 2018) signalée comme différente.
```

Les trois lignes sont des vrais désaccords classés à la main (section 3.3 et 3.4), pas des
reformulations.

## 3.6 Dans la réponse et dans la trace

- `rules.apply_rules` cherche les désaccords de chaque DCI de registre présente dans les preuves,
  **seulement si les deux sources sont présentes** (`conflicts_for_sources`). Les reformulations
  automatiques sont écartées.
- Pour qu'une réponse ne devienne pas une liste de toutes les divergences des registres, on se
  limite aux **DCI de la question** (entités reconnues par L2) et à **trois** désaccords au plus,
  un par champ, dans l'ordre statut > dosage > forme > marque.
- Chaque vrai désaccord est ajouté à `trace["conflicts"]` (contrat W2 : `field`, `value_kept`,
  `source_kept`, `date_kept`, `value_other`, `source_other`, `date_other`, plus `display`).
- La ligne `Désaccord détecté …` est ajoutée aux **limites** de la réponse et, sur le passage de la
  source signalée, aux **contrôles**. La source faible n'est donc jamais montrée sans être nommée.
- **Le prompt ne change pas** : les désaccords sont ajoutés après l'appel au modèle. Le gel du
  mercredi et le cache restent intacts (test dédié dans `tests/test_rules.py`).

## 3.7 Vérification

```powershell
.venv\Scripts\python.exe -m pytest tests -q                    # 268 passed
.venv\Scripts\python.exe scripts\24_find_conflicts.py          # 10 778 candidats
.venv\Scripts\python.exe scripts\29_conflict_demo.py           # 3 exemples hors ligne
```

Tests ajoutés ou modifiés :
- `tests/test_conflicts.py` : 10 tests (dates des sources, deux valeurs datées, normalisation
  forme/dosage, vrais désaccords, reformulations, affichage, contrat de trace, échantillon
  reproductible, restriction aux sources présentes, statistiques) ;
- `tests/test_rules.py` : détection au niveau champ + désaccord affiché dans la réponse, avec
  vérification que le prompt ne contient pas la ligne du désaccord.

## 3.8 Limites connues

- Une absence dans l'export 2018 n'est pas toujours une contradiction : une marque peut n'avoir
  existé qu'après 2018. C'est pour cela que la ligne n° 1 et la ligne n° 8 sont classées
  `vrai_desaccord` (deux états pour le même produit) mais restent discutables ; la seconde lecture
  tranchera.
- Certaines fiches Pharm'Net agrègent plusieurs formes ou plusieurs statuts sous la même marque : la
  comparaison porte alors sur des ensembles, pas sur un produit unique (`classe_differente`).
- L'échantillon de 20 est petit : le taux de 35 % est une estimation, pas une mesure définitive.
- La comparaison de statuts ne couvre pas l'export 2018 seul (le champ `status` du fichier
  correspond au mode de fabrication F/I, pas au statut d'enregistrement) ; la présence dans l'export
  est traitée comme « enregistré circa 2018 ».

## 3.9 Description de PR (matériau pour le rapport)

**Titre** : W3 — désaccords au niveau champ, jugés à la main et montrés dans les réponses

**Ce qui a été fait** : comparaison produit × champ × deux sources au lieu de listes de marques ;
sources datées depuis `config/sources.yaml` ; 10 778 candidats ; échantillon de 20 reproductible
(graine 2026) classé à la main : 7 vrais désaccords (35 %), 10 reformulations, 3 classes
différentes ; 10 vrais désaccords supplémentaires annotés (17 au total, CDC F5) ; 3 exemples
complets affichés hors ligne ; désaccords affichés dans les limites/contrôles et exposés dans
`trace["conflicts"]`, sans modifier le prompt.

**Commandes** : section 3.7.

**Relecteur** : mohexe1. **PR** : à ouvrir depuis `w3-conflicts` (numéro à compléter après création).
