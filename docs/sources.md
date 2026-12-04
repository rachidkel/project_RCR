# Tableau des sources et conformité — Pharmeazor

**Dernière mise à jour** : 04/12/2026  
**Références** : `docs/week_1/legal_sources.md`, `config/sources.yaml`, `docs/week_2/note_arret_collecte_anpp.md`, `docs/sources/pharmnet.md`, `docs/sources/anpp.md`.

---

## 1. Tableau récapitulatif des sources (`corpus.jsonl` : 9 977 passages)

| Source (`source_id`) | Cas | Conditions d'utilisation & `robots.txt` (copie datée) | Méthode de collecte | Documents / Passages dans le corpus |
|---|---|---|---|---:|
| **ANPP — RCP officiels** (`S_ANPP_RCP`) | **Cas 2** | `rcp.anpp.dz/robots.txt` (`User-agent: *`, `Disallow:` vide — vérifié le **20/11/2026**). **Règle enseignant du 21/11/2026 : collecte manuelle uniquement** (`docs/week_2/note_arret_collecte_anpp.md`, script `scripts/14_collect_anpp.py` supprimé). | **Manuelle uniquement** (téléchargement pièce par pièce via navigateur ; aucune republication). | **33 RCP** (431 passages) |
| **Nomenclature nationale MIPH** (`S_MIPH_NOMENCLATURE`) | **Cas 1** | `miph.gov.dz/robots.txt` (`User-agent: *`, `Disallow:` vide — vérifié le **20/11/2026**). Publication officielle ouverte du Ministère de l'Industrie Pharmaceutique. | Téléchargement manuel du fichier Excel officiel (`NOMENCLATURE_VERSION_AOUT_2026.xlsx`). | **1 fichier officiel** (1 387 passages) |
| **Nomenclature algérienne historique** (`S_DZ_NOMENCLATURE`) | **Cas 1** | Données publiques d'un registre national antérieur (circa 2018), import local (`data/raw/nomenclature/algerian_drug_nomenclature.csv`, 4 627 lignes — vérifié le **21/11/2026**). | Import local (fichier archivé, aucune collecte réseau). | **1 registre** (1 299 passages) |
| **Thésaurus ANSM** (`S_ANSM_THESAURUS`) | **Cas 2** | `ansm.sante.fr/robots.txt` (`User-agent: *`, `Allow: /` — vérifié le **20/11/2026**). Référentiel clinique public à usage documentaire. | Téléchargement manuel des 3 PDF officiels (édition **15/09/2023**, septembre 2023). | **3 PDF / 3 218 interactions** (3 218 passages) |
| **EMA — European Medicines Agency** (`S_EMA`) | **Cas 1** | `www.ema.europa.eu/robots.txt` (`Allow` pour les pages médicaments ; `/core/`, `/search/` exclus — vérifié le **20/11/2026**). Open data UE. | Export tabulaire officiel EPAR (`ema_medicines_clean.csv`). | **1 export EPAR** (2 365 passages) |
| **Pharm'Net (`pharmnet-dz.com`)** | **Cas 2** | `pharmnet-dz.com/robots.txt` (`Allow: /`, espaces privés `/administration`, `/mon-profil` exclus — vérifié le **21/11/2026**). Annuaire public ; API REST Supabase publique avec clé *publishable* exposée dans le front web et soumise aux politiques RLS. **Données de démonstration exclues.** | Snapshot via API Supabase publique (`scripts/04_build_pharmnet.py`, 1 req / 3 s, pagination 1 000 lignes) le **13/11/2026** ; retraitement hors ligne (`--from-raw`) uniquement depuis. | **1 snapshot** (1 247 passages) |
| **DwaDZ (`dzair-pharma.net`)** | **Cas 3** | `www.dzair-pharma.net/robots.txt` (interdit `/admin`, `/api/`, `/diff` et bloque explicitement **23 agents IA** — vérifié le **21/11/2026**). | **Collecte automatisée strictement proscrite.** Échantillon manuel résiduel de début de projet uniquement. | **30 lignes manuelles** (30 passages) |

*(Note : DailyMed / NLM — Cas 1, `dailymed.nlm.nih.gov/dailymed/robots.txt` vérifié le 21/11/2026 — n'est pas intégré au corpus actuel : 0 passage.)*

---

## 2. Localisation et politique de conservation des 33 RCP de l'ANPP

- **Emplacement des fichiers bruts dans le dépôt** : `data/raw/anpp/pdfs/` (33 fichiers PDF identifiés par UUID, accompagnés de `data/raw/anpp/manifest.json` et `data/raw/anpp/collect.log`).
- **Passages indexés** : extraits et découpés par section RCP (4.1 Indications, 4.2 Posologie, 4.3 Contre-indications, 4.4 Mises en garde, 4.5 Interactions, 4.8 Effets indésirables) dans `data/processed/week_2/corpus.jsonl` sous `source_id = "S_ANPP_RCP"` (**431 passages**).
- **Politique d'usage et de rétention** :
  1. Le collecteur automatisé `scripts/14_collect_anpp.py` a été **supprimé** (`commit 2116375`, 21/11/2026).
  2. Les 33 RCP déjà téléchargés sont conservés **strictement pour l'étude et l'évaluation du jeu de test** (passages utiles aux questions de posologie, contre-indications et formes topiques/orales), **sans aucune republication ni diffusion**.

---

## 3. Statut Pharm'Net (API Supabase)

- **Vérification ToU & `robots.txt` (21/11/2026)** : `robots.txt` autorise `/` (hors espaces privés) et l'API REST Supabase publique est accessible via la clé anonyme exposée par le front-end sous contrôle RLS (aucun accès aux tables privées `interactions`, utilisateurs ou commandes ; données de démonstration exclues).
- **Pratique appliquée depuis le 13/11/2026** : aucun nouveau crawl en ligne ; le pipeline travaille exclusivement sur le snapshot figé `data/raw/pharmnet/20261113_235452_*.json` via `python scripts/04_build_pharmnet.py --from-raw 20261113_235452`. Si la politique de collecte manuelle stricte doit s'appliquer également à Pharm'Net, l'accès réseau de `scripts/04_build_pharmnet.py` peut être désactivé immédiatement sans impact sur le corpus existant.
