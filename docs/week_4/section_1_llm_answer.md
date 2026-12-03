# 1. Le modèle de langage et la réponse avec citations

## Ce que ce lot apporte

Jusqu'à la semaine 3, le système retrouvait des passages ; il ne répondait pas. Ce lot ajoute la dernière marche : une question entre, une réponse sort, au format imposé par le cahier des charges — (a) réponse courte, (b) explication, (c) sources avec niveau d'autorité et date, (d) confiance et limites.

Le principe tient en une phrase : **le modèle rédige, les règles décident.** Le modèle écrit le texte à partir des passages qu'on lui donne. Tout le reste — refuser une question, choisir les passages, retenir le niveau d'interaction, accepter une citation ou un chiffre, fixer la confiance — est fait par du code déterministe, avant ou après lui.

```bash
python scripts/22_ask.py "Peut-on associer l'ibuprofène et le ramipril ?"
```

## Le client du modèle (`llm.py`)

Toute communication avec le modèle passe par une seule classe, `LLMClient`, qui applique dans le code les règles d'usage de l'API, pour que personne ne puisse les enfreindre par accident :

| Règle du cahier des charges | Ce que fait le client |
|---|---|
| Un seul modèle : `openai/gpt-oss-120b` | Tout autre modèle est refusé à la création du client |
| Mettre en cache, rejouer le jeu de test depuis le cache | Chaque réponse est enregistrée dans `data/cache/llm_cache.jsonl`, versionné ; une question déjà posée ne rappelle pas l'API ; le mode `--offline` n'appelle jamais l'API |
| Indiquer le nombre d'appels | `call_stats()` compte les appels réels depuis le cache, par usage |
| Appels courts (moins de 4 000 jetons environ) | Un prompt estimé à plus de 3 000 jetons est refusé avant l'envoi ; la réponse est limitée à 1 000 |
| Quota épuisé ou panne : prévenir l'enseignant, ne pas changer de modèle | Nouvelles tentatives sur 429 et 5xx (en respectant `Retry-After`), puis une erreur qui le dit |
| Clé jamais dans le dépôt | La clé est lue dans `.env` et n'est jamais écrite dans le cache |

Le cache conserve, pour chaque appel, les messages envoyés : on peut vérifier que seuls des textes publics ont quitté la machine.

**Appels utilisés pendant le développement : 12** (1 test de connexion, 11 réponses sur quatre versions successives du prompt). Rejouer les mêmes questions coûte 0 appel.

Le modèle est un modèle de raisonnement : une réponse d'une phrase a consommé 127 jetons de sortie, dont l'essentiel en raisonnement interne. C'est pourquoi la limite de réponse est de 1 000 jetons et non 800 comme prévu dans le plan ; une réponse coupée est signalée (`truncated`).

## Le chemin d'une question (`answer.py`)

1. **Analyse** de la question (lot L2 de la semaine 3). Hors périmètre — choisir un traitement, poser un diagnostic, prescrire — : refus immédiat, **sans appel au modèle**.
2. **Passages** : la recherche enrichie de la semaine 3 (hybride, normalisée, avec le graphe), ou la chaîne multi-étapes de W2 pour les questions à plusieurs médicaments.
3. **Règles** (W3) : ordre d'autorité, niveau d'interaction le plus grave, sources faibles et preuves indirectes signalées. Pour une question d'interaction, les fiches des registres sont écartées (elles n'en disent rien) et les passages trouvés par le graphe passent en premier.
4. **Prompt** : au plus six passages numérotés, chacun étiqueté par sa source, son rang, son niveau et, le cas échéant, « PREUVE INDIRECTE ». Le modèle répond en JSON.
5. **Citations** : un numéro qui ne correspond à aucun passage fourni est retiré et signalé.
6. **Chiffres** (W4) : chaque quantité de la réponse doit figurer dans un passage cité. Sinon, elle est remplacée par « [chiffre bloqué] » et signalée.
7. **Niveau** : s'il manque dans la réponse, les règles l'ajoutent. Une preuve indirecte ne fixe jamais ce niveau.
8. **Confiance** : plafonnée par les règles — « faible » si un chiffre a été bloqué ou si toutes les preuves sont indirectes, « moyenne » au plus si une source de rang 4 est citée.

Tant que W2, W3 et W4 ne sont pas fusionnés, des versions minimales de leurs fonctions, avec la même interface, prennent leur place ; les vrais modules seront utilisés automatiquement dès leur arrivée.

## Ce que le vrai modèle a révélé

Les tests avec un modèle simulé passaient tous. Les premières réponses du vrai modèle ont pourtant montré quatre défauts, tous corrigés et désormais couverts par un test qui reproduit la situation observée :

**Les renvois aux passages étaient pris pour des chiffres.** « Les deux passages ([4] et [5]) » devenait « ([chiffre bloqué] et [chiffre bloqué]) », et le remplacement touchait toutes les occurrences du chiffre dans le texte. Les renvois — `[4]`, `[1]-[4]`, « passages (3 et 4) » — sont maintenant ignorés, et seul un nombre isolé est masqué, jamais l'intérieur d'un autre nombre ou d'un mot.

**Le contrôle des chiffres dépendait de la casse.** Le registre écrit « 500MG », le modèle « 500 mg » : même valeur, même unité, mais 35 chiffres bloqués sur la question du paracétamol. La comparaison ignore désormais la casse et les espaces. Une conversion (« 0,5 g » pour « 500MG ») reste bloquée : le cahier des charges demande le chiffre tel qu'il est écrit.

**La sélection des passages cachait les preuves.** Les passages étaient triés par autorité avant d'en garder six. Pour « amlodipine + AINS », quatre sections de RCP sur le CYP3A4, de rang 1 mais muettes sur les AINS, évinçaient les passages du Thésaurus. Le modèle répondait honnêtement qu'il ne pouvait pas conclure — parce qu'on lui cachait la réponse. Les six passages sont maintenant choisis par pertinence (et, pour une interaction, ceux du graphe d'abord), puis seulement rangés par autorité.

**Le modèle ignorait les preuves indirectes.** Avec deux passages indirects, il concluait qu'il n'existait « aucune donnée directe ou indirecte ». Le prompt reçoit maintenant, en cas d'absence, une note qui nomme les classes voisines et la classe qui les relie.

Un cinquième défaut est apparu plus tard, en branchant sur `answer()` des versions d'essai des modules W2, W3 et W4 : à une question de dosage sur le paracétamol, les règles ajoutaient « Niveau retenu : précaution d'emploi », tiré d'un passage du Thésaurus remonté par la recherche. Le niveau d'interaction n'est désormais ajouté que pour une question d'interaction. Le même essai a montré deux branchements incomplets, corrigés aussi : la date de collecte propre à chaque RCP de l'ANPP n'était pas transmise au module des sources (W3), et les classes voisines renvoyées par la chaîne (W2) n'étaient pas lues.

Résultat sur la question de mission : le système dit qu'il n'existe pas d'entrée directe pour amlodipine + AINS dans le Thésaurus, cite les six interactions de classe (AINS avec bêta-bloquants, ARA II et IEC), précise qu'elles ne prouvent pas la même interaction avec l'amlodipine, signale chaque citation comme preuve indirecte, et donne une confiance faible.

## Ce qui reste imparfait

Quatre erreurs du modèle subsistent, toutes du même type : une phrase que le passage cité ne soutient pas.

- Sur ibuprofène + ramipril, plusieurs réponses ont ajouté que la précaution « concerne les formes orales classiques », ce qu'aucun passage ne dit, malgré une règle du prompt qui l'interdit.
- Sur amlodipine + AINS, une réponse intermédiaire a mentionné les ARA II sans citer les passages correspondants.
- Sur le paracétamol, l'explication attribue la nomenclature du MIPH à « l'ANPP ».
- Toujours sur le paracétamol, la liste des dosages se termine par un « n. » parasite.

Un prompt ne peut pas garantir qu'une phrase est fidèle à sa source ; seule une vérification phrase par phrase contre la citation le peut. C'est l'objet de la vérification des citations de la semaine 5. Ces quatre cas sont transmis à W5 pour l'analyse d'erreurs.

Les dates de collecte s'affichent « à confirmer » pour toutes les sources sauf les RCP de l'ANPP, les seules qui stockent la leur. Elles viendront de `config/sources.yaml` (W3), alimenté par le tableau des sources.

## Vérification

`tests/test_llm.py` (12 tests) et `tests/test_answer.py` (28 tests) tournent sans réseau : un faux Groq simule succès, quota dépassé, clé invalide, panne et réponse coupée ; un faux modèle renvoie des réponses correctes, illisibles, avec un chiffre inventé ou une citation inexistante. Un test passe une vraie question dans le vrai corpus. La suite complète passe (123 tests).

```bash
python -m pytest tests/test_llm.py tests/test_answer.py -v
python scripts/22_ask.py --offline "Peut-on associer l'amlodipine avec les AINS ?"
```

Fichiers : `src/pharmeazor/llm.py`, `src/pharmeazor/answer.py`, `scripts/22_ask.py`, `tests/test_llm.py`, `tests/test_answer.py`, `data/cache/llm_cache.jsonl`.
