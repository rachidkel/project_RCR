# W4 — Outils réels appelés par le modèle (anishammoudi)

## Modifications

- `src/pharmeazor/tools.py` : schémas JSON et exécution déterministe des trois outils.
  - `lookup_interaction` utilise `chains.run_chain`, donc le graphe et les passages du corpus ; il renvoie le niveau, le scope, le `chunk_id` et le texte exact.
  - `check_numbers` réutilise `numbers.check_numbers` et ne vérifie que les `passage_ids` fournis.
  - `find_equivalents` réutilise `chains.find_equivalents`, qui ne retourne que les produits actifs, avec filtres dosage/forme.
- `src/pharmeazor/llm.py` : `complete(..., tools=...)` envoie les schémas à Groq et récupère les `tool_calls`. Les schémas sont inclus dans la clé de cache ; les résultats d'outils sont dans les messages suivants et sont donc également couverts par la clé.
- `src/pharmeazor/answer.py` : `answer(..., use_tools=True)` autorise au maximum trois tours d'outils. Les passages retournés par `lookup_interaction` sont promus dans les sources citables. Les règles, le contrôle des nombres et la vérification W1 continuent de s'appliquer à la réponse finale.
- `tests/test_tools.py` : tests sans réseau du dispatch, des outils, du cache, des schémas et du parcours `answer(use_tools=True)`.
- `scripts/31_tools_comparison.py` et `tools_comparison.md` : comparaison chaîne / tools sur 10 questions.

## Reproduction

Depuis la racine du dépôt, dans l'environnement virtuel :

```bash
python -m pip install -r requirements.txt
python scripts/05_clean_thesaurus.py
python scripts/08_build_index.py --bm25-only
python -m pytest tests/test_tools.py tests/test_llm.py tests/test_answer.py -q
```

Avec une clé Groq personnelle dans `.env` (`GROQ_API_KEY=...`) :

```bash
python scripts/31_tools_comparison.py
```

Puis rejouer depuis le cache :

```bash
python scripts/31_tools_comparison.py --offline
```

## Test fonctionnel ciblé

Le test fonctionnel sur les données locales du dépôt a appelé `lookup_interaction` pour
« fluoxétine + tramadol ». Le graphe a renvoyé le passage
`thesaurus:tramadol:580:4`, niveau « Association déconseillée », portée `direct`.
Le parcours `answer(..., use_tools=True)` a ensuite cité ce passage dans sa réponse finale.
Ce test a utilisé un transport Groq simulé : il valide le mécanisme de bout en bout sans
prétendre avoir effectué un appel API réel.

## Résultats de tests de cette livraison

```text
python -m pytest tests/test_tools.py tests/test_llm.py tests/test_answer.py -q
66 passed, 1 skipped
```

Le lancement de toute la suite dans l'environnement de préparation a été limité par
l'absence du paquet `bm25s` (déclaré dans `requirements.txt`, mais non installable ici
faute d'accès réseau). Après exclusion des tests qui importent ce paquet, 230 tests ont
passé et 7 tests de lexique ont échoué parce que l'archive fournie ne contient pas
`data/interim/thesaurus/interactions_medicamenteuses.json`. Ces échecs concernent les
données W4 antérieures / l'état incomplet de l'archive, pas les nouveaux tests des outils.
