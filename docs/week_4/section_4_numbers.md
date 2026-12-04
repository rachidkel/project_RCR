# 4. Chiffres et dosages (W4)

## 4.1 Objectif

Le modèle de langage rédige la réponse, mais **un chiffre faux dans une réponse
pharmaceutique est dangereux**. `src/pharmeazor/numbers.py` est le contrôle déterministe
qui s'applique après le modèle : toute quantité écrite dans la réponse (`500 mg`,
`3 g/j`, `≥ 1 g`, `2 heures`) doit figurer dans un passage **cité** ; sinon elle est
bloquée et `answer()` la remplace par « [chiffre bloqué] ». Le module est repris
automatiquement par `answer()` dès qu'il existe, sans modifier `answer.py`.

## 4.2 Interface

```python
extract_quantities(text) -> list[Quantity]        # Quantity(raw, value, unit, start, end, full)
check_numbers(answer_text, cited_passages) -> NumberCheck   # NumberCheck(ok, blocked)
extract_dosage_form(question) -> dict             # {"dosage": "500MG", "forme": "COMPRIME"} ou {}
```

`raw` est le texte **tel qu'écrit dans la réponse** : c'est exactement ce que `answer()`
masque (`blocked[i].raw`). Pour « 3200 mg par jour », `raw` vaut `3200 mg` : on masque la
quantité, « par jour » reste lisible, mais il compte dans la comparaison.

## 4.3 Règle de contrôle

Une quantité de la réponse est **acceptée** si, dans les passages cités :

1. elle apparaît mot pour mot, à la casse, aux espaces et à la virgule/point décimal près
   (`500 mg` = `500MG`, `0,5 g` = `0.5 g`) ;
2. ou une quantité de même valeur et de même unité canonique y figure
   (`3 g/j` = `3 g par jour`, `4 heures` = `4 h`) ;
3. ou c'est un nombre sans unité dont la valeur figure dans les passages.

Sinon elle est **bloquée**. Une conversion (`0,5 g` pour `500MG`, `1 g` pour `1000 mg`)
reste bloquée : le modèle n'a pas le droit de calculer. Une même valeur avec une autre
unité (`3 mg` pour `3 g`) ou une autre périodicité (`3 g par semaine` pour `3 g par jour`)
est bloquée aussi.

Ne sont **pas** des quantités : les renvois `[1]`, `passages (3 et 4)` (retirés par
`strip_references`), les dates (`2026-11-21`, `21/11/2026`), les années isolées
(`septembre 2023`), les numéros de rubrique (`rubrique 4.2`), les puces `1.`, les
ordinaux (`1er`, `2e`) et les identifiants (`CYP3A4`, `B12`).

**Limites connues :**
- le sens d'un opérateur (`≥` contre `≤`) n'est pas vérifié, seul le nombre l'est ;
- le contrôle vérifie la présence du chiffre dans un passage cité, pas qu'il s'applique à
  la bonne population ou au bon médicament (c'est le rôle du contrôle phrase par phrase,
  semaine 5) ;
- il faut lui passer le **texte complet** des passages cités, pas seulement les 300
  premiers caractères de `Citation.quote`.

## 4.4 Résultats

| Cas (réponses réelles du modèle, passage : `PARACETAMOL 500MG COMPRIME. Ne pas dépasser 3 g par jour, espacer de 4 heures.`) | Bloqué |
|---|---|
| `Dosage : 500 mg [1].` | rien |
| `Jusqu'à 4 g/j.` | `4 g/j` |
| `0,5 g` | `0,5 g` |
| `voir passages (3 et 4) et [1]-[2]` | rien |
| `3 g par jour, toutes les 4 heures` | rien |

- `tests/test_numbers.py` : **43 tests**, tous verts, hors ligne.
- Les 28 tests de `tests/test_answer.py` (W1) passent **sans modification** avec ce module
  à la place de la version de repli.
- Test de bout en bout (démo W6) : le modèle simulé écrit « Ne pas dépasser 3200 mg par
  jour, ou 1200 mg par jour [1] » ; `answer()` renvoie « Ne pas dépasser
  [chiffre bloqué] par jour, ou 1200 mg par jour [1] », `blocked_numbers == ["3200 mg"]`
  et la confiance est ramenée à « faible ».

## 4.5 `extract_dosage_form` (Q10, Q17)

Quand une question vise une DCI qui a beaucoup de présentations, la fonction extrait le
dosage et la forme **au format des registres** pour filtrer les fiches :

| Question | Résultat |
|---|---|
| `amoxicilline 500 mg comprimé pelliculé` | `{"dosage": "500MG", "forme": "COMPRIME PELLICULE"}` |
| `amoxicilline 125 mg/5 ml suspension buvable` | `{"dosage": "125MG/5ML", "forme": "SUSPENSION BUVABLE"}` |
| `sirop de paracétamol 2,4 %` | `{"dosage": "2,4%", "forme": "SIROP"}` |
| `Quelles sont les marques d'amoxicilline enregistrées en Algérie ?` (Q10) | `{}` |
| `Quelles sont les interactions des inhibiteurs de l'enzyme de conversion ?` (Q17) | `{}` |

La forme renvoyée est un libellé de la colonne `FORME` de `nomenclature_active.csv` (le
plus long gagne : « comprimé pelliculé sécable » avant « comprimé »). `enrich.py` n'est pas
modifié (empreinte H01–H10).

## 4.6 Corrections du lexique (H09)

Question H09 : « Peut-on donner des sels de potassium à un patient sous amiloride ? »

- **Avant :** `amiloride` → `AMILORIDE + HYDROCHLOROTHIAZIDE` (seule forme enregistrée,
  trouvée par recherche floue) ; `potassium` / `sels de potassium` → ambigu entre des
  solutions d'électrolytes ; la question trouvait une seule entité, fausse.
- **Après :** `amiloride` → `AMILORIDE` (6 classes du Thésaurus dont « diurétiques
  épargneurs de potassium ») ; `potassium`, `sel de potassium`, `sels de potassium` →
  `POTASSIUM` (entrée du Thésaurus). La question trouve `{AMILORIDE, POTASSIUM}` avec
  l'intention `interaction`. Ces deux entrées sont marquées `registered: false` (connues du
  Thésaurus, pas enregistrées seules en Algérie).
- **Inchangés :** `amiloride hydrochlorothiazide` → combinaison ; `chlorure de potassium`
  → `CHLORURE`.
- `scripts/16_eval_independent_names.py` : **39/45 → 40/45** (86,7 % → 88,9 %), aucune
  régression ; rapports `drug_name_independent_eval.md/.csv` régénérés.
- Bug latent corrigé dans `build_lexicon()` : un conflit dont `alias` est une liste (classe
  cible absente du Thésaurus) faisait planter le filtre `c.get("alias") not in resolved_now`
  (`TypeError: unhashable type: 'list'`).

H09 n'a servi qu'à corriger la résolution des noms : il n'a pas servi à régler des prompts
ni des règles.

## 4.7 Démo

```bash
python -m pytest tests/test_numbers.py -q
PYTHONPATH=src python -c "from pharmeazor.numbers import check_numbers as c; \
print(c('Jusqu\'à 4 g/j.', ['PARACETAMOL 500MG. Ne pas dépasser 3 g par jour.']).blocked)"
```
