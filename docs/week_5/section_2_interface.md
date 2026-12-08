# Section 2 — Interface web et affichage de la trace (Lot W2)

**Auteur** : Mohamed Ali BAGHRICHE (`mohexe1`)  
**Branche** : `w2-interface` | **Relecteur assigné** : Oualid DRICI (`Wilouuuu`)  
**Livrables** : `src/pharmeazor/trace.py`, `app/streamlit_app.py`, `tests/test_trace.py`, `requirements.txt` (`streamlit==1.68.0`), `README.md` (section *Lancer l'interface*).

---

## 2.1 Contrat de trace unifié (`src/pharmeazor/trace.py`)

La fonction `build_trace(ans, llm=None, retriever=None) -> dict` normalise `Answer` et `Answer.trace` vers un format unique exploitable par l'interface web et l'audit :

- `route` : `"refused"` | `"search"` | `"chain"` | `"tools"`
- `passages` : liste des passages sélectionnés (`n`, `chunk_id`, `source_id`, `rank`, `why`)
- `graph` : relations utilisées (`direct`, `class`, `related`, `absence`)
- `chain` : étapes de la chaîne multi-étapes (`name`, `inputs`, `outputs`, `evidence_ids`)
- `rules` : alertes (`flags`) et niveau maximal (`max_level`)
- `conflicts` : conflits détectés avec les deux valeurs, sources et dates
- `numbers` : chiffres bloqués (`blocked`)
- `verification` : taux et phrases retirées (`rate`, `removed`)
- `tools` : appels d'outils (`name`, `args`, `result`)
- `llm` : appels réels vs lus depuis le cache (`calls`, `cached`)

3 tests unitaires (`tests/test_trace.py`) couvrent les routes `refused`, `search`, `chain` et `tools` sans appel réseau.

---

## 2.2 Interface web Streamlit (`app/streamlit_app.py`)

- **Mode hors ligne par défaut** : interrupteur *« Hors ligne (cache seulement) »* activé au démarrage (0 appel API, aucune clé requise).
- **4 questions de démonstration pré-remplies** dans la barre latérale :
  1. **Q3 — Amlodipine + Ibuprofène** (`✅ Réponse sourcée`)
  2. **Ordonnance — 4 médicaments** (`✅ Réponse sourcée`)
  3. **Dosage — Paracétamol** (`✅ Réponse sourcée`)
  4. **Hors périmètre — Refus** (`🚫 Hors périmètre (refus)`)
- **Restitution en 4 parties `(a)(b)(c)(d)`** : chaque référence `[n]` dans le texte est un lien cliquable (`#source-n`) ouvrant le passage complet depuis `Retriever.by_id` avec sa source, son rang d'autorité, son édition et sa date de collecte.
- **Onglet *Trace du raisonnement*** : affiche la route, le nombre d'appels réels vs en cache, les passages, les 6 étapes détaillées de la chaîne multi-étapes, les relations du graphe, les règles/conflits, les chiffres bloqués, la vérification phrase par phrase et les appels d'outils.

## 2.3 Vérification

```powershell
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\streamlit.exe run app\streamlit_app.py
```

- Suite de tests complète : **210 passed** (`tests/test_trace.py` : 3 passed).
- Vérification automatisée `streamlit.testing.v1.AppTest` sur les 4 boutons de démonstration : **0 exception**, affichage conforme des 4 statuts et des citations.
