"""W3 — Désaccords au niveau champ entre les registres pharmaceutiques.

Remplace la comparaison de listes de marques de la semaine 4 : un candidat est
désormais **un produit (même DCI, dosage et forme) × un champ × deux sources**.
Chaque valeur porte l'édition de sa source (``config/sources.yaml``).

Sorties :
  - ``data/processed/week_5/conflicts_fields.csv`` : tous les candidats
    (statut, forme, dosage, marque) avec les deux valeurs datées ;
  - ``data/processed/week_5/conflicts_sample20.csv`` : 20 candidats tirés au
    hasard (graine 2026), colonnes humaines vides. Le fichier n'est **jamais**
    réécrit s'il existe déjà, pour ne pas effacer les classements manuels.

Usage :
    python scripts/24_find_conflicts.py             # écrit / conserve l'échantillon
    python scripts/24_find_conflicts.py --resample  # retire l'échantillon (perd les annotations !)
"""
from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pharmeazor.config import PROCESSED  # noqa: E402
from pharmeazor.conflicts import field_conflicts, sample, stats  # noqa: E402

OUT_DIR = PROCESSED / "week_5"
FIELDS_CSV = OUT_DIR / "conflicts_fields.csv"
SAMPLE_CSV = OUT_DIR / "conflicts_sample20.csv"
SEED = 2026

FIELDS_HEADER = [
    "id", "dci", "product", "field",
    "source_a", "value_a", "date_a",
    "source_b", "value_b", "date_b",
    "true_disagreement",
]
SAMPLE_HEADER = [
    "id", "dci", "product", "field",
    "source_a", "value_a", "date_a",
    "source_b", "value_b", "date_b",
    # la colonne automatique ``true_disagreement`` est volontairement absente :
    # la lecture humaine ne doit pas être influencée par la pré-classification.
    "classement", "commentaire", "relu_par",
]


def write_fields(rows) -> None:
    with open(FIELDS_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS_HEADER)
        writer.writeheader()
        for row in rows:
            writer.writerow(row.as_row())


def write_sample(rows, resample: bool) -> bool:
    """Crée l'échantillon s'il manque. Retourne True s'il a été (ré)écrit."""
    if SAMPLE_CSV.exists() and not resample:
        return False
    drawn = sample(rows, n=20, seed=SEED)   # trie par id avant tirage : reproductible
    with open(SAMPLE_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SAMPLE_HEADER)
        writer.writeheader()
        for row in drawn:
            writer.writerow({
                "id": row.id, "dci": row.dci, "product": row.product,
                "field": row.field,
                "source_a": row.source_a, "value_a": row.value_a, "date_a": row.date_a,
                "source_b": row.source_b, "value_b": row.value_b, "date_b": row.date_b,
                "classement": "", "commentaire": "", "relu_par": "",
            })
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resample", action="store_true",
                        help="retirer un nouvel échantillon de 20 (efface les colonnes humaines)")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = field_conflicts()
    if not rows:
        print("Aucun candidat : les fichiers sources sont-ils présents ?")
        return 1

    write_fields(rows)
    refreshed = write_sample(rows, resample=args.resample)
    report = stats(rows)

    print(f"Candidats au niveau champ écrits dans {FIELDS_CSV} : {len(rows)}")
    for name, count in report["by_field"].items():
        print(f"  - {name}: {count}")
    print(f"Pré-classés vrais désaccords : {report['true']} "
          f"({report['rate']:.1%}) — la lecture humaine tranche dans l'échantillon.")

    if refreshed:
        print(f"\nÉchantillon de 20 (graine {SEED}) écrit dans {SAMPLE_CSV}")
        print("  Colonnes à remplir : classement (vrai_desaccord | reformulation | "
              "classe_differente), commentaire, relu_par.")
    else:
        print(f"\n{SAMPLE_CSV} existe déjà : classements manuels conservés "
              f"(--resample pour retirer un nouvel échantillon).")

    print("\nExemples :")
    for row in sample(rows, n=3, seed=SEED):
        print(f"  [{row.id}] {row.dci} — {row.product}")
        print(f"     {row.display()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
