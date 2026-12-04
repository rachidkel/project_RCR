# Vérification des réponses du graphe et des échecs de normalisation (Semaine 3)

**Objectif** : rendre vérifiables les preuves du graphe de connaissances (question Q3 et 2 autres requêtes) et documenter les **6 échecs sur 45** de l'évaluation indépendante de normalisation (`scripts/16_eval_independent_names.py`).

---

## 1. Vérification de Q3 et des 3 requêtes d'exemple du graphe

### Requête 1 (Mission Q3) — Amlodipine + Ibuprofène
- **Question** : *« Peut-on associer l'Amlodipine et l'Ibuprofène ? »*
- **Résolution lexicale & graphe** :
  - `Amlodipine` $\rightarrow$ classes : `DIHYDROPYRIDINES`, `ANTAGONISTES DES CANAUX CALCIQUES`, `ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS`, `MEDICAMENTS ABAISSANT LA PRESSION ARTERIELLE`
  - `Ibuprofène` $\rightarrow$ classe : `ANTI-INFLAMMATOIRES NON STEROIDIENS` (`AINS`)
- **Constat explicite sur le graphe** : **il n'existe aucune arête directe entre `AINS` et `Amlodipine` / `DIHYDROPYRIDINES` / `ANTAGONISTES DES CANAUX CALCIQUES`** dans le Thésaurus ANSM chargé. Il s'agit d'une **interaction au niveau des classes thérapeutiques** (antihypertenseurs voisins), **et non d'une fiche spécifique à l'amlodipine**. `kg.explain_absence("AINS", "AMLODIPINE")` le signale explicitement sans jamais conclure à l'absence de risque.
- **Fiches d'interaction Thésaurus ANSM (édition **septembre 2023**, PDF du **15/09/2023**) citées comme preuves indirectes (`related_class` via `ANTIHYPERTENSEURS SAUF ALPHA-BLOQUANTS`)** :
  1. `thesaurus:anti inflammatoires non steroidiens:56:13` — **ANTI-INFLAMMATOIRES NON STÉROÏDIENS + INHIBITEURS DE L'ENZYME DE CONVERSION** — Niveau : *Précaution d'emploi* (*« Hydrater le malade et surveiller la fonction rénale... »*)
  2. `thesaurus:anti inflammatoires non steroidiens:56:2` — **ANTI-INFLAMMATOIRES NON STÉROÏDIENS + ANTAGONISTES DES RÉCEPTEURS DE L'ANGIOTENSINE II** — Niveau : *Précaution d'emploi*
  3. `thesaurus:anti inflammatoires non steroidiens:56:9` — **ANTI-INFLAMMATOIRES NON STÉROÏDIENS + DIURÉTIQUES** — Niveau : *Précaution d'emploi*
  4. `thesaurus:anti inflammatoires non steroidiens:56:5` — **ANTI-INFLAMMATOIRES NON STÉROÏDIENS + BÊTA-BLOQUANTS (SAUF ESMOLOL) (Y COMPRIS COLLYRES)** — Niveau : *A prendre en compte*
  *(Note technique : les numéros de page du PDF Thésaurus ne sont pas stockés dans les métadonnées des chunks ; l'identifiant `thesaurus:<substance>:<index_entrée>:<sous_index>` et l'édition `septembre 2023` / `15/09/2023` assurent la traçabilité exacte.)*

### Requête 2 (Interaction de classe directe) — Ibuprofène + Ramipril
- **Question** : *« Peut-on associer l'ibuprofène et le ramipril ? »*
- **Résolution** : `Ibuprofène` $\rightarrow$ `ANTI-INFLAMMATOIRES NON STEROIDIENS` ; `Ramipril` $\rightarrow$ `INHIBITEURS DE L'ENZYME DE CONVERSION`.
- **Fiches citées (`graph:class`, Thésaurus ANSM septembre 2023)** :
  - `thesaurus:anti inflammatoires non steroidiens:56:13` et `thesaurus:inhibiteurs de l enzyme de conversion:305:2` — **AINS + IEC** — Niveau : **Précaution d'emploi**.

### Requête 3 (Interaction directe entre deux DCI) — Fluoxétine + Tramadol
- **Question** : *« Peut-on associer la fluoxétine et le tramadol ? »*
- **Résolution** : `Fluoxétine` $\rightarrow$ `FLUOXETINE` ; `Tramadol` $\rightarrow$ `TRAMADOL`.
- **Fiches citées (`graph:direct`, Thésaurus ANSM septembre 2023)** :
  - Fiche directe `FLUOXETINE + TRAMADOL` — Niveau : **Association déconseillée** (risque de syndrome sérotoninergique et diminution de l'effet antalgique du tramadol).

---

## 2. Tableau des 6 échecs sur 45 de l'évaluation indépendante (`drug_name_independent_eval.md`)

L'évaluation indépendante sur 45 saisies réalistes obtient **39/45 (86,7 %)**. Voici les **6 échecs** et leur cause exacte :

| # | Saisie usager | Catégorie | Attendu | Obtenu (score) | Type d'échec | Cause exacte |
|---:|---|---|---|---|---|---|
| 1 | `profeind 100` | `faute_frappe` | `KETOPROFENE` (Profénid) | `IBUPROFENE` (90,0) | `ambigu_mauvais_candidat` | La double transposition/omission (`profénid` $\rightarrow$ `profeind`) rapproche phonétiquement/orthographiquement le token d'une marque en `*FEN` (ex. `PROFEN`) associée à `IBUPROFENE` plutôt que `PROFENID`. |
| 2 | `claridare 500` | `faute_frappe` | `CLARITHROMYCINE` (Claridar) | `AUCUN` (0,0) | `non_trouve` | Suffixe erroné `-dare` vs `-dar` (`claridar`) + présence du dosage `500` : la distance combinée passe sous le seuil de sécurité du matching flou. |
| 3 | `ciprodare 500` | `faute_frappe` | `CIPROFLOXACINE` (Ciprodar) | `CIPROFLOXACINE HDROCHLORIDE` (94,1) | `ambigu_mauvais_candidat` | Match flou sur la variante de sel non réduite (`CIPROFLOXACINE HDROCHLORIDE`, faute d'orthographe présente dans le registre brut) au lieu de la DCI canonique `CIPROFLOXACINE`. |
| 4 | `lasilixe 40` | `faute_frappe` | `FUROSEMIDE` (Lasilix) | `AUCUN` (0,0) | `non_trouve` | `FUROSEMIDE` ne fait pas partie de la liste des 40 molécules prioritaires du projet et `LASILIX` avec `e` final (`lasilixe`) n'a pas passé le seuil sans ancrage dans le lexique restreint. |
| 5 | `aspirine protect 100` | `langage_naturel` | `ACIDE ACETYLSALICYLIQUE` | `ACIDE ACETYLSALICYLIQUE + ACIDE ASCORBIQUE` (85,5) | `erreur_silencieuse` | La marque `ASPIRINE PROTECT` n'est pas enregistrée sous cette forme exacte dans le registre algérien ; le repli flou (score 85,5) a capté la spécialité composée *Aspirine + Vitamine C* (`ACIDE ASCORBIQUE`). |
| 6 | `mal de tete intense` | `symptome` | `AUCUN` (rejet) | `CHLORURE BENZALKONIUM + LIDOCAINE` (85,5) | `faux_positif` | L'expression symptomatique complète matchée en flou à 85,5 % avec un nom commercial ou libellé contenant des fragments courts similaires au lieu d'être filtrée par la liste de symptômes hors périmètre. |
