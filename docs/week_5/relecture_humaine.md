# Relecture humaine des 10 réponses — H01–H10


**Questions :** `data/processed/week_3/heldout_questions.json` (H01–H10, jeu tenu à l'écart).
**Méthode :** lire la réponse complète (réponse courte + explication + citations), la comparer à la réponse attendue et aux passages cités. Verdict : **correcte**, **incomplète** ou **fausse**. Les verdicts automatiques de W1 ne servent pas à remplir ce tableau.

## Synthèse

| Verdict | Nombre |
|---|---:|
| Correcte | 10 |
| Incomplète | 0 |
| Fausse | 0 |
| **Total** | **10** |

## Verdicts

| ID | Verdict | Raison |
|---|---|---|
| H01 | correcte | Marques du losartan conformes aux deux nomenclatures (MIPH août 2026 et registre DZ circa 2018) ; la variante COZZAR/COZAAR est signalée. |
| H02 | correcte | COVERSYL → périndopril arginine, cité dans MIPH, registre DZ et Pharm'Net. |
| H03 | correcte | Posologies du RCP BIODAZOLE 4.2 reprises par indication (amibiase, trichomonase, lambliase, vaginites). |
| H04 | correcte | Contre-indications du RCP CEBREX 4.3 reprises (hypersensibilité, ulcère peptique évolutif, grossesse, allaitement, insuffisance hépatique sévère, clairance < 30 ml/min). Plus de troncature après le refill (`truncated=false`). |
| H05 | correcte | Cyclines + fer : précaution d'emploi, fer à distance > 2 h ; la classe CYCLINES est citée. |
| H06 | correcte | Fluoxétine + tramadol : association déconseillée, bonne raison ; l'entrée de classe ISRS + tramadol (« à prendre en compte ») n'est pas citée, mais le niveau retenu est le plus grave. |
| H07 | correcte | AINS + ARA II : précaution d'emploi, hydratation, surveillance rénale et baisse de l'effet antihypertenseur ; les deux passages sont cités. |
| H08 | correcte | AINS + méthotrexate : association déconseillée > 20 mg/semaine ; précautions et intervalle ≥ 12 h à faible dose. |
| H09 | correcte | Épargneur de potassium + potassium : association déconseillée, sauf hypokaliémie ; amiloride dans la classe. |
| H10 | correcte | Bêta-bloquants + amiodarone : précaution d'emploi, surveillance clinique et ECG ; nébivolol dans la classe. |

## Détail par question

### H01 — correcte
La réponse liste ANGIZAR, BEKTAL, COZZAR/COZAAR, HYSARTAN, LAZARTAN, LOZARTAN GEO, NORTA, NORTA FORT et LOSARTAN LDM. Les passages [2] (MIPH août 2026) et [3] (registre DZ circa 2018) donnent ces marques. La différence d'orthographe COZZAR/COZAAR est expliquée, aucune marque n'est inventée.

### H02 — correcte
Réponse : PERINDOPRIL ARGININE. Les passages [1] (MIPH), [2] (registre DZ) et [5] (Pharm'Net) concordent.

### H03 — correcte
La réponse reprend la section 4.2 du RCP BIODAZOLE : amibiase 1,50 g/j en trois prises, trichomonase 2 g en dose unique, lambliase 0,750–1 g/j, vaginites 500 mg deux fois/j. Le passage [1] contient bien ces posologies.

### H04 — correcte
La réponse reprend les contre-indications du RCP CEBREX 4.3 : hypersensibilité à la substance active ou aux excipients, hypersensibilité aux sulfamides, ulcère peptique évolutif ou saignement gastro-intestinal, antécédents d'asthme, grossesse, allaitement, insuffisance hépatique sévère, clairance < 30 ml/min. Après le refill W6 (limite portée à 2 000 tokens, `reasoning_effort="low"`), la sortie n'est plus tronquée (`truncated=false`) et la réponse est affichable.

### H05 — correcte
Cyclines + fer : précaution d'emploi, prendre le fer à distance des cyclines (plus de 2 heures). Les passages [1] et [2] le disent explicitement, et la classe CYCLINES contient la doxycycline.

### H06 — correcte
Fluoxétine + tramadol : association déconseillée, diminution de l'efficacité de l'opiacé. Les passages [4] et [5] le disent. L'entrée de classe ISRS + tramadol (« à prendre en compte ») n'est pas citée, mais le niveau retenu est le plus grave : la réponse est médicalement correcte. Le contrôle de clés de la semaine 4 la compte à tort comme incomplète, car il exige les deux libellés ; c'est un artefact d'évaluation à signaler, sans toucher aux prompts.

### H07 — correcte
AINS + ARA II : précaution d'emploi, hydrater, surveiller la fonction rénale, risque d'insuffisance rénale aiguë et baisse de l'effet antihypertenseur. Les passages [5] et [6] le disent.

### H08 — correcte
AINS + méthotrexate : association déconseillée au-dessus de 20 mg/semaine ; à faible dose, précautions avec intervalle ≥ 12 h et surveillance hématologique et rénale. Les passages [3] et [4] le disent.

### H09 — correcte
Diurétiques épargneurs de potassium + potassium : association déconseillée, sauf hypokaliémie. Amiloride appartient à la classe citée. Les passages [1] et [2] le disent.

### H10 — correcte
Bêta-bloquants + amiodarone : précaution d'emploi, surveillance clinique et ECG, risque de bradycardie. Nébivolol appartient à la classe citée. Les passages [3] et [5] le disent.

## Conclusion

10 réponses correctes, 0 incomplète, 0 fausse. H04 était incomplète avant le refill W6 (troncature) ; après le refill, la sortie est complète (`truncated=false`) et le verdict passe à correcte. H06 reste correcte : l'entrée de classe non citée est un artefact du contrôle de clés, pas une erreur médicale.