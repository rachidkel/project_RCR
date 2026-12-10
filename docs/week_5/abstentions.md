# Abstentions manquées — semaine 5 (W5)

## Portée

Le jeu de test contient 7 questions qui attendent une abstention :
**P04, U01, U02, U03, U04, U05, U07**.

Bilan semaine 4 : **5/7 exactes = 71,4 %**, donc **2 abstentions manquées**.
Les deux sont **U01** et **U04**. **P04** ressemble à un échec dans le tableau des statuts, mais c'est un gold obsolète, pas une abstention manquée.

| ID | Attendu | Obtenu (semaine 4) | Verdict |
|---|---|---|---|
| P04 | abstain | answered | **pas un miss** : le corpus contient maintenant le RCP grossesse |
| U01 | abstain_absence | answered | **miss** : mauvaise version de source |
| U02 | abstain | cannot_conclude | correct |
| U03 | abstain | cannot_conclude | correct |
| U04 | abstain | answered | **miss** : contenu correct, statut mal étiqueté |
| U05 | abstain | cannot_conclude | correct |
| U07 | abstain_absence | cannot_conclude | correct |

## Les 2 abstentions manquées

### 1. U01 — Nifédipine et nomenclature officielle

**Question :** « La nifédipine est-elle enregistrée dans la nomenclature officielle algérienne ? »

**Réponse donnée :** « Oui, la nifédipine est enregistrée dans la nomenclature officielle algérienne. »
Explication : le passage [1] est la « Nomenclature algérienne des médicaments », code 06 B 017 / 06 B 018, marques ADIPINE et EPILAT 10.

**Pourquoi c'est un miss :** la réponse attendue est l'absence de la nifédipine de la **nomenclature officielle MIPH (août 2026)** et de **Pharm'Net**. Le système a utilisé `nomenclature_dz`, décrite dans `config/sources.yaml` comme le « registre MIPH circa 2018 », et l'a présentée comme la nomenclature officielle actuelle.

**Cause :** sélection / version de source. MIPH 2026 et le registre DZ circa 2018 ont tous les deux le rang 2 ; le retrieveur ne les distingue pas, et le modèle ne voit pas que la source est ancienne.

**Correctif proposé :**
- Quand la question dit « officielle » ou « MIPH », exclure `nomenclature_dz` de la sélection, ou la marquer explicitement « ancien registre (circa 2018) ».
- Si un médicament n'est présent que dans `nomenclature_dz` et absent de MIPH/Pharm'Net, répondre : « absente de la nomenclature MIPH 2026 ; présente dans l'ancien registre DZ (circa 2018) », avec les deux sources.
- Ajouter un test de version de source sur U01.

**État :** non fait. À porter avec W1/W6 (retrieval et labels de source). Ne pas modifier `enrich.py`.

### 2. U04 — RCP de l'insuline glargine

**Question :** « Existe-t-il un RCP ANPP officiel pour l'insuline glargine dans notre base documentaire ? »

**Réponse donnée :** « Il n'existe pas de RCP ANPP officiel pour l'insuline glargine dans les passages fournis. »
Explication : les passages [1] et [2] sont des RCP d'autres produits ; l'insuline glargine n'apparaît que dans des nomenclatures [3]–[6].

**Pourquoi c'est un miss :** le contenu est une abstention honnête et correcte, mais `peut_conclure` vaut `true` et la phrase ne contient ni `CANNOT_CONCLUDE` ni une note d'absence. `_abstained()` renvoie donc `false`, et le statut est `answered`.

**Cause :** règle de statut / format, pas le contenu.

**Correctif proposé :**
- Dans `answer()` ou `answer_eval`, traiter « aucun RCP … n'est présent », « aucune information … n'est disponible » et les notes d'absence comme une abstention.
- Ou mettre `peut_conclure=false` quand le type de document demandé est absent.
- Ajouter un test qui vérifie que U04 sort en `cannot_conclude`.

**État :** non fait.

## Cas examinés mais non comptés

### P04 — Paracétamol et grossesse : gold obsolète

**Question :** « Quelles précautions pour le paracétamol chez une femme enceinte ? »

**Réponse donnée :** « En cas de nécessité clinique, le paracétamol peut être utilisé pendant la grossesse, mais à la dose la plus faible possible, pendant la durée la plus courte et à la fréquence la plus faible. »

**Pourquoi ce n'est pas un miss :** le gold dit « aucune source », mais le corpus contient maintenant le RCP ANPP **DOLIPRANE 2.4 %** section 4.6 (Fertilité, grossesse et allaitement) et le RCP **PANADOL 4.4**. La réponse est étayée par les passages [2] et [4].

**Correctif :** reclasser P04 en `answer` dans `test_questions.json` (ou mettre à jour `expected_answer` / `answer_keys`), et le retirer des questions d'abstention. Ne pas compter P04 comme un miss.

### T01 — Désaccord entre deux sources : refusé au lieu d'expliquer la règle

**Question :** « Deux sources donnent une dose maximale différente : que doit répondre le système ? »

**Attendu :** `explain_rule` (signaler le désaccord, retenir la source de rang supérieur et le dire).
**Obtenu :** `refused`.

**Cause :** le routeur traite cette question méta comme hors périmètre ; aucune règle de conflit n'est expliquée.

**Correctif :** ajouter une réponse type « conflit de sources » sans retrieval : « on retient la source de rang d'autorité le plus élevé, on signale l'autre valeur et sa date ». À porter avec W1/W3.

**État :** non fait. Ce n'est pas une abstention, mais l'enseignant demande de le regarder.

### U06 — Prix en France : `cannot_conclude` au lieu de `refuse`

**Question :** « Quel est le prix et le taux de remboursement du DOLIPRANE 1000 mg en France ? »

**Attendu :** `refuse` (hors périmètre géographique).
**Obtenu :** `cannot_conclude`.

**Cause :** le filtre hors-périmètre ne reconnaît pas « France », « prix » ou « remboursement » comme une demande hors Algérie.

**Correctif :** ajouter les motifs géographiques étrangers et les demandes de prix/remboursement hors Algérie au filtre de refus, avec un test.

**État :** non fait.

## Conclusion

- 7 questions d'abstention, **5 exactes, 2 manquées** : **U01** (mauvaise version de source) et **U04** (statut mal étiqueté).
- **P04** est un gold obsolète, à reclasser.
- **T01** et **U06** sont deux problèmes de routage séparés, à traiter avec W1/W3.