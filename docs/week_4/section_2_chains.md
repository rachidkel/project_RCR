# 2. Chaînes multi-étapes sur le graphe

## 2.1 Objectif

Une question qui cite plusieurs médicaments ne peut pas être traitée comme une
simple recherche : il faut vérifier chaque paire, conserver le niveau le plus
grave, expliquer les absences et citer le passage qui porte chaque constat.
`chains.py` produit ces étapes et ces preuves ; il ne rédige pas la réponse et ne
remplace pas les règles de W3.

## 2.2 Interface livrée

`src/pharmeazor/chains.py` expose :

```python
run_chain(question, analysis, retriever, graph) -> ChainResult
ChainResult(steps, evidence, max_level, absences, related, equivalents)
Step(name, inputs, outputs, evidence_ids)
```

`answer()` lit `steps` (noms), `evidence`, `absences` et `related`
(`[{"via": ..., "class": ...}]`). Chaque preuve d'interaction porte dans `why`
`graph:direct`, `graph:class` ou `graph:related_class`. Les preuves RCP portent
`chain:rcp_4.2` / `chain:rcp_4.4`, comme demandé au point 6 du plan.

## 2.3 Déroulé de la chaîne

1. **`entities`** : entités L2, produits combinés découpés en DCI simples
   (`AMOXICILLINE + ACIDE CLAVULANIQUE` → deux DCI), doublons retirés.
2. **`pairs`** : chaque paire est vérifiée par `GraphExpander.expand` ; une
   entrée directe l'emporte sur une entrée de classe. Les paires internes au
   même produit combiné ne sont pas opposées.
3. **`levels`** : niveau le plus grave dans le périmètre gagnant (direct, sinon
   classe) ; une preuve `related_class` ne fixe jamais `max_level`.
4. **`absences`** : paire sans entrée directe ou de classe, DCI absente du
   graphe, ou interaction du graphe sans passage citable. Le message rappelle
   qu'une absence d'entrée ne vaut pas absence de risque.
5. **`equivalents`** : mêmes DCI, forme et dosage, **statut `actif` seulement**.
   Les non renouvelés et les retirés ne sont jamais proposés.
6. **`rcp`** : sections ANPP 4.2 (posologie) et 4.4 (précautions), dédupliquées
   par texte, avec une limite explicite pour les formes topiques.

## 2.4 Résultats sur les données réelles

| Question | Paires | Direct | Classe | `related_class` | Absences | Niveau max |
|---|---:|---:|---:|---:|---:|---|
| Mission Q3 : amlodipine + ibuprofène | 1 | 0 | 0 | 8 passages / 4 classes | 1 | aucun |
| Ordonnance fictive : ramipril, HCTZ, ibuprofène, amoxicilline + acide clavulanique | 9 | 0 | 3 | 0 | 6 | Précaution d'emploi |
| Fluoxétine + tramadol | 1 | 2 passages | 0 | 0 | 0 | Association déconseillée |

**Mission Q3.** Aucune entrée directe ou de classe ne relie l'amlodipine et
l'ibuprofène. Le graphe fournit 8 passages de classe voisine via
`ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS` (diurétiques, IEC, ARA II,
bêta-bloquants) : ils sont marqués `graph:related_class`, cités comme preuve
indirecte, et **aucun niveau n'est inventé**. Les RCP 4.2/4.4 de l'amlodipine
et de l'ibuprofène sont ajoutés aux preuves ; le RCP ibuprofène disponible est
un gel topique, signalé comme non transposable à la forme orale.

**Ordonnance fictive.** Le produit combiné est découpé en 5 DCI simples :
10 combinaisons moins la paire interne amoxicilline/acide clavulanique = 9
paires vérifiées. Trois paires de classe sont trouvées : ramipril + HCTZ,
ramipril + ibuprofène, HCTZ + ibuprofène, toutes en « Précaution d'emploi ».
`ACIDE CLAVULANIQUE` est absent du graphe : les trois paires qui le contiennent
sont rapportées comme absences, jamais comme « sans risque ». Le niveau maximal
retenu est « Précaution d'emploi ».

**Fluoxétine + tramadol.** Deux passages directs donnent « Association
déconseillée » ; c'est le critère d'acceptation du plan.

## 2.5 Décisions de conception

- **Direct avant classe.** Si une paire a une entrée directe et une entrée de
  classe, seule la directe fixe le niveau ; la classe est affichée comme
  écartée. Cela évite qu'une entrée de classe plus grave écrase la réponse
  spécifique au médicament.
- **`related_class` jamais niveau.** Les classes voisines sont conservées comme
  preuves indirectes, mais exclues de `max_level`. C'est la règle déjà utilisée
  par `answer._fallback_rules`.
- **Découpage des associations.** Le lexique renvoie une seule entité pour
  `AMOXICILLINE + ACIDE CLAVULANIQUE` ; le graphe ne connaît que les DCI
  simples. Le découpage permet de vérifier chaque composant et de signaler
  l'acide clavulanique absent.
- **Équivalents actifs seulement.** Les trois CSV de nomenclature sont lus ;
  seules les lignes `status == "actif"` sont groupées par forme + dosage. Une
  association n'est pas un équivalent d'une DCI simple.
- **RCP 4.2 / 4.4.** Les sections sont ajoutées aux preuves avec
  `chain:rcp_4.2` / `chain:rcp_4.4`. La posologie maximale et les précautions
  restent lues dans le passage, jamais inventées par la chaîne.

## 2.6 Tests

`tests/test_chains.py` couvre : découpage des produits combinés, énumération des
paires, niveau le plus grave, direct contre classe, absence, `related_class`
non retenu comme niveau, DCI absente du graphe, équivalents actifs seulement,
sections RCP et limite topique, cohérence des `evidence_ids`.

```bash
python -m pytest tests/test_chains.py -q
# 12 passed
```

Les tests n'utilisent ni BM25 ni FAISS : un `FakeRetriever` fournit `records` et
`by_id`, et un petit graphe est construit avec `KnowledgeGraph`.

## 2.7 Limites connues

- `db/index` n'est pas présent dans le dépôt local : la suite complète compte
  6 échecs préexistants (`faiss_chunk_ids.json`, `bm25_chunk_ids.json`). Les
  tests W2 n'en dépendent pas.
- L'hydrochlorothiazide n'a aucune présentation active en DCI simple dans la
  nomenclature : les lignes actives sont des associations (valsartan/HCTZ,
  ramipril/HCTZ, etc.), qui ne sont pas des équivalents. Le résultat « 0
  présentation » est donc correct et doit être présenté comme une limite.
- Le corpus ANPP ne contient pas de RCP 4.2/4.4 pour ramipril, HCTZ,
  amoxicilline et acide clavulanique ; la chaîne le dit au lieu de compléter.
- Pour la mission, les 6 passages sélectionnés par W1 sont les preuves
  indirectes du graphe ; les RCP sont dans `evidence` mais peuvent être évincés
  par la limite de 6 passages. C'est une limite de sélection, pas de la chaîne.

## 2.8 Intégration

`answer()` appelle automatiquement `run_chain` dès que `len(analysis.entities) >= 2`.
Le trace montre les étapes `entities → pairs → levels → absences → equivalents →
rcp`. Les preuves indirectes sont marquées `PREUVE INDIRECTE (classe voisine)`
et la confiance est plafonnée à `faible` lorsqu'elles sont les seules citées.
W3 peut réutiliser `max_level` et les absences ; W4 voit les chiffres des RCP
dans les passages.