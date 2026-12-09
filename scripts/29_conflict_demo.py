"""W3 — Démonstration : trois désaccords complets, tels que le système les affiche.

Hors ligne : lit les registres déjà présents dans le dépôt, n'appelle ni le
modèle ni le réseau.

Sortie : pour chaque exemple, le produit, le champ, la valeur retenue avec sa
source et son édition, la valeur signalée, puis la ligne exacte insérée dans la
réponse (``FieldConflict.display()``, la même que ``apply_rules`` met dans les
limites et les contrôles).

Usage :
    python scripts/29_conflict_demo.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pharmeazor.conflicts import SHORT_NAMES, field_conflicts, source_meta, stats  # noqa: E402
from pharmeazor.normalize import scope_keys  # noqa: E402

FIELD_TITLES = {
    "statut": "statut réglementaire",
    "dosage": "dosage",
    "forme": "forme galénique",
    "marque": "présence d'une marque",
}


def _annotated_true_ids() -> set[str]:
    """Ids classés « vrai_desaccord » à la main dans les deux CSV de la semaine 5."""
    ids: set[str] = set()
    out_dir = ROOT / "data" / "processed" / "week_5"
    for name in ("conflicts_sample20.csv", "conflicts_true_extra.csv"):
        path = out_dir / name
        if not path.exists():
            continue
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if (row.get("classement") or "").strip() == "vrai_desaccord":
                    ids.add(row["id"])
    return ids


def pick_examples(rows, n: int = 3):
    """Trois vrais désaccords, un par champ, en évitant de répéter la même DCI.

    Priorité aux lignes classées à la main (``conflicts_sample20.csv`` et
    ``conflicts_true_extra.csv``), puis aux vrais désaccords automatiques du
    périmètre projet.
    """
    scope = scope_keys()
    annotated = _annotated_true_ids()
    chosen, used_fields, used_dcis = [], set(), set()

    def take(field_name: str, candidates) -> None:
        for row in sorted(candidates, key=lambda item: item.id):
            if row.dci in used_dcis:
                continue
            chosen.append(row)
            used_fields.add(field_name)
            used_dcis.add(row.dci)
            return

    for manual_only in (True, False):
        for field_name in ("statut", "dosage", "forme", "marque"):
            if field_name in used_fields or len(chosen) == n:
                continue
            candidates = [
                row for row in rows
                if row.field == field_name and row.true_disagreement
                and (not manual_only or row.id in annotated)
                and (manual_only or row.dci in scope)
            ]
            if candidates:
                take(field_name, candidates)
    return chosen[:n]


def main() -> int:
    rows = field_conflicts()
    if not rows:
        print("Aucun candidat : les fichiers sources sont-ils présents ?")
        return 1

    report = stats(rows)
    print("Désaccords au niveau champ — échantillon complet")
    print(f"  candidats : {report['total']}  |  pré-classés vrais : {report['true']} "
          f"({report['rate']:.1%})")
    print("  par champ : " + ", ".join(f"{k}={v}" for k, v in report["by_field"].items()))
    print()

    meta = source_meta()
    examples = pick_examples(rows, n=3)
    for idx, conflict in enumerate(examples, 1):
        print(f"Exemple {idx} — {FIELD_TITLES.get(conflict.field, conflict.field)}")
        print(f"  DCI : {conflict.dci}")
        print(f"  Produit : {conflict.product}")
        print(f"  Valeur retenue : « {conflict.value_a} »")
        print(f"    source : {meta[conflict.source_a]['name']}")
        print(f"    {SHORT_NAMES.get(conflict.source_a)} — édition {conflict.date_a} "
              f"— rang {meta[conflict.source_a]['rank']}")
        print(f"  Valeur signalée : « {conflict.value_b} »")
        print(f"    source : {meta[conflict.source_b]['name']}")
        print(f"    {SHORT_NAMES.get(conflict.source_b)} — édition {conflict.date_b} "
              f"— rang {meta[conflict.source_b]['rank']}")
        print("  Affiché dans la réponse :")
        print(f"    {conflict.display()}")
        print()

    print("Les trois lignes ci-dessus sont celles que les règles ajoutent aux limites "
          "et aux contrôles de la réponse, et que trace.build_trace expose dans "
          "trace['conflicts'] (value_kept / value_other, sources et dates).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
