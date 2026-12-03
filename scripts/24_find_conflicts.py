"""W3 — Détection de désaccords entre registres pharmaceutiques (début de F5).

Compare pour chaque DCI normalisée (via `canonical_key`) les entrées de :
  - Nomenclature nationale MIPH (rang 2 : active, non renouvelés, retraits)
  - Export algérien 2018 (rang 2 : algerian_drug_nomenclature.csv)
  - Pharm'Net Algérie (rang 4 : produits.csv)

Écrit les candidats annotés dans `data/processed/week_4/conflicts_candidates.csv`,
en priorisant les molécules du périmètre projet (dont T03 ramipril et T04 clarithromycine).

Usage :
    python scripts/24_find_conflicts.py
"""
from __future__ import annotations

import csv
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pharmeazor.config import PROCESSED, RAW  # noqa: E402
from pharmeazor.normalize import canonical_key  # noqa: E402
from pharmeazor.textnorm import norm  # noqa: E402

MIPH_ACTIVE = PROCESSED / "nomenclature" / "nomenclature_active.csv"
MIPH_NON_RENOUVELES = PROCESSED / "nomenclature" / "non_renouveles.csv"
MIPH_RETRAITS = PROCESSED / "nomenclature" / "retraits.csv"
DZ_EXPORT = RAW / "nomenclature" / "algerian_drug_nomenclature.csv"
PHARMNET_ALL = PROCESSED / "pharmnet" / "produits.csv"
DRUGS_VERIFIED = PROCESSED / "drugs_verified.csv"
OUT_CSV = PROCESSED / "week_4" / "conflicts_candidates.csv"

# Anomalies de classe connues dans Pharm'Net (rang 4) pour des antibiotiques (dont T04).
_SUSPECT_PHARMNET_CLASSES = {
    "CLARITHROMYCINE": "Métabolisme, Diabète & Nutrition",
    "AMOXICILLINE": "Métabolisme, Diabète & Nutrition",
    "CIPROFLOXACINE": "Métabolisme, Diabète & Nutrition",
    "METRONIDAZOLE": "Métabolisme, Diabète & Nutrition",
}


def _norm_dose(val: str) -> str:
    """Normalise un dosage en préservant décimales, '%' et '/' (évite de coller '0.03' en '003')."""
    txt = unicodedata.normalize("NFKD", (val or "").strip())
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    txt = re.sub(r"\s+", "", txt.replace(",", ".")).upper()
    return "" if txt in ("", "N", "NAN", "NONE") else txt


def _norm_brand(val: str) -> str:
    return norm(val).upper()


def _project_dcis() -> list[str]:
    if not DRUGS_VERIFIED.exists():
        return []
    seen, out = set(), []
    with open(DRUGS_VERIFIED, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            raw = row.get("dci") or row.get("DCI") or ""
            for part in raw.split("+"):
                k = canonical_key(part.strip())
                if k and k not in seen:
                    seen.add(k)
                    out.append(k)
    return out


def _load_miph() -> dict[str, dict]:
    data: dict[str, dict] = defaultdict(
        lambda: {"active_brands": set(), "inactive_brands": {}, "active_dosages": set()}
    )
    for path, status in (
        (MIPH_ACTIVE, "actif"),
        (MIPH_NON_RENOUVELES, "non_renouvele"),
        (MIPH_RETRAITS, "retire"),
    ):
        if not path.exists():
            continue
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                k = canonical_key(row.get("DENOMINATION COMMUNE INTERNATIONALE") or "")
                if not k:
                    continue
                brand = _norm_brand(row.get("NOM DE MARQUE") or "")
                dose = _norm_dose(row.get("DOSAGE") or "")
                if status == "actif":
                    if brand:
                        data[k]["active_brands"].add(brand)
                    if dose:
                        data[k]["active_dosages"].add(dose)
                elif brand:
                    data[k]["inactive_brands"][brand] = status
    return data


def _load_dz() -> dict[str, dict]:
    data: dict[str, dict] = defaultdict(
        lambda: {"brands": set(), "dosages": set(), "statuses": defaultdict(set)}
    )
    if not DZ_EXPORT.exists():
        return data
    with open(DZ_EXPORT, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            k = canonical_key(row.get("inn") or "")
            if not k:
                continue
            brand = _norm_brand(row.get("brand_name") or "")
            dose = _norm_dose(row.get("dosage") or "")
            status = (row.get("status") or "").strip().upper()
            if brand:
                data[k]["brands"].add(brand)
                if status:
                    data[k]["statuses"][brand].add(status)
            if dose:
                data[k]["dosages"].add(dose)
    return data


def _load_pharmnet() -> dict[str, dict]:
    data: dict[str, dict] = defaultdict(
        lambda: {
            "active_brands": set(),
            "inactive_brands": {},
            "active_dosages": set(),
            "classes": set(),
        }
    )
    if not PHARMNET_ALL.exists():
        return data
    with open(PHARMNET_ALL, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            k = canonical_key(row.get("dci") or "")
            if not k:
                continue
            brand = _norm_brand(row.get("nom_commercial") or "")
            dose = _norm_dose(row.get("dosage") or "")
            reg = (row.get("registre") or "").strip().upper()
            cls = (row.get("classe_libelle") or "").strip()
            if reg == "ENREGISTRE":
                if brand:
                    data[k]["active_brands"].add(brand)
                if dose:
                    data[k]["active_dosages"].add(dose)
            elif brand and reg:
                data[k]["inactive_brands"][brand] = reg.lower()
            if cls:
                data[k]["classes"].add(cls)
    return data


def find_conflicts() -> list[dict]:
    """Détecte et annote les désaccords entre MIPH, l'export DZ 2018 et Pharm'Net."""
    miph = _load_miph()
    dz = _load_dz()
    pn = _load_pharmnet()

    project_list = _project_dcis()
    project_set = set(project_list)
    all_dcis = project_list + sorted(
        (set(miph) | set(dz) | set(pn)) - project_set
    )

    rows: list[dict] = []
    idx = 0

    def add_row(**kw) -> None:
        nonlocal idx
        idx += 1
        rows.append({"id": f"C{idx:03d}", **kw})

    for dci in all_dcis:
        m = miph.get(dci)
        d = dz.get(dci)
        p = pn.get(dci)

        # 1. Marques : MIPH actif (août 2026) vs Export DZ (circa 2018) — inclut T03 ramipril.
        if m and d and m["active_brands"] and d["brands"]:
            only_dz = sorted(d["brands"] - m["active_brands"])
            only_miph = sorted(m["active_brands"] - d["brands"])
            if only_dz:
                retired_or_nr = [
                    f"{b} ({m['inactive_brands'].get(b) or (p['inactive_brands'].get(b) if p else None) or 'absent MIPH 2026'})"
                    for b in only_dz[:6]
                ]
                note = (
                    "Marques présentes dans l'export DZ 2018 absentes de la nomenclature MIPH "
                    f"active août 2026 ({', '.join(retired_or_nr)})"
                )
                if dci == "RAMIPRIL":
                    note = f"[T03] {note}"
                add_row(
                    dci=dci,
                    conflict_type="marques_miph_vs_export_dz",
                    source_higher="S_MIPH_NOMENCLATURE",
                    rank_higher=2,
                    value_higher="; ".join(sorted(m["active_brands"])[:10]),
                    source_lower="S_DZ_NOMENCLATURE",
                    rank_lower=2,
                    value_lower="; ".join(sorted(d["brands"])[:10]),
                    only_in_lower="; ".join(only_dz[:10]),
                    only_in_higher="; ".join(only_miph[:10]),
                    winning_rule="Retenir S_MIPH_NOMENCLATURE (édition août 2026 plus récente que 2018) et signaler les marques retirées/non renouvelées",
                    annotation=note,
                )

        # 2. Dosages : MIPH actif vs Export DZ 2018.
        if m and d and m["active_dosages"] and d["dosages"]:
            only_dz_d = sorted(d["dosages"] - m["active_dosages"])
            only_miph_d = sorted(m["active_dosages"] - d["dosages"])
            if only_dz_d or only_miph_d:
                add_row(
                    dci=dci,
                    conflict_type="dosages_miph_vs_export_dz",
                    source_higher="S_MIPH_NOMENCLATURE",
                    rank_higher=2,
                    value_higher="; ".join(sorted(m["active_dosages"])[:10]),
                    source_lower="S_DZ_NOMENCLATURE",
                    rank_lower=2,
                    value_lower="; ".join(sorted(d["dosages"])[:10]),
                    only_in_lower="; ".join(only_dz_d[:10]),
                    only_in_higher="; ".join(only_miph_d[:10]),
                    winning_rule="Retenir les dosages actifs de S_MIPH_NOMENCLATURE (août 2026) et signaler les divergences d'historique",
                    annotation=(
                        f"Dosages divergents entre MIPH 2026 ({len(m['active_dosages'])}) "
                        f"et export DZ 2018 ({len(d['dosages'])})"
                    ),
                )

        # 3. Statut réglementaire : marques actives dans l'export DZ mais retirées / non renouvelées dans MIPH ou Pharm'Net.
        if m and d and d["brands"]:
            status_diffs = []
            for b in sorted(d["brands"]):
                st = m["inactive_brands"].get(b) or (p["inactive_brands"].get(b) if p else None)
                if st and b not in m["active_brands"]:
                    status_diffs.append(f"{b}={st}")
            if status_diffs:
                add_row(
                    dci=dci,
                    conflict_type="statut_export_dz_vs_miph_pharmnet",
                    source_higher="S_MIPH_NOMENCLATURE",
                    rank_higher=2,
                    value_higher="non renouvelé / retiré",
                    source_lower="S_DZ_NOMENCLATURE",
                    rank_lower=2,
                    value_lower="présent dans export 2018",
                    only_in_lower="; ".join(status_diffs[:10]),
                    only_in_higher="",
                    winning_rule="Ne jamais proposer une présentation retirée ou non renouvelée comme équivalent actif",
                    annotation=f"Spécialités de l'export 2018 devenues inactives : {', '.join(status_diffs[:6])}",
                )

        # 4. Marques / dosages : MIPH actif vs Pharm'Net ENREGISTRE.
        if m and p and m["active_brands"] and p["active_brands"]:
            only_pn = sorted(p["active_brands"] - m["active_brands"])
            only_miph_pn = sorted(m["active_brands"] - p["active_brands"])
            if only_pn or only_miph_pn:
                add_row(
                    dci=dci,
                    conflict_type="marques_miph_vs_pharmnet",
                    source_higher="S_MIPH_NOMENCLATURE",
                    rank_higher=2,
                    value_higher="; ".join(sorted(m["active_brands"])[:10]),
                    source_lower="S_PHARMNET",
                    rank_lower=4,
                    value_lower="; ".join(sorted(p["active_brands"])[:10]),
                    only_in_lower="; ".join(only_pn[:10]),
                    only_in_higher="; ".join(only_miph_pn[:10]),
                    winning_rule="S_MIPH_NOMENCLATURE (rang 2) prime sur S_PHARMNET (rang 4, signalé)",
                    annotation="Écart de marques enregistrées entre nomenclature officielle MIPH et Pharm'Net",
                )

        # 5. Anomalie de classe thérapeutique dans Pharm'Net (rang 4, ex. T04 clarithromycine).
        suspect_cls = _SUSPECT_PHARMNET_CLASSES.get(dci)
        if p and suspect_cls and suspect_cls in p["classes"]:
            tag = "[T04] " if dci == "CLARITHROMYCINE" else ""
            add_row(
                dci=dci,
                conflict_type="classe_suspecte_pharmnet",
                source_higher="S_ANPP_RCP / S_MIPH_NOMENCLATURE",
                rank_higher=1,
                value_higher="antibactérien / anti-infectieux",
                source_lower="S_PHARMNET",
                rank_lower=4,
                value_lower="; ".join(sorted(p["classes"])),
                only_in_lower=suspect_cls,
                only_in_higher="",
                winning_rule="Signaler S_PHARMNET (rang 4) comme non fiable et ne pas reprendre la classe erronée sans réserve",
                annotation=f"{tag}Pharm'Net classe {dci} (antibiotique) dans '{suspect_cls}'",
            )

    return rows


def main() -> int:
    rows = find_conflicts()
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "id",
        "dci",
        "conflict_type",
        "source_higher",
        "rank_higher",
        "value_higher",
        "source_lower",
        "rank_lower",
        "value_lower",
        "only_in_lower",
        "only_in_higher",
        "winning_rule",
        "annotation",
    ]
    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    by_type: dict[str, int] = defaultdict(int)
    for r in rows:
        by_type[r["conflict_type"]] += 1

    print(f"Candidats de désaccord écrits dans {OUT_CSV} : {len(rows)}")
    for ctype, count in sorted(by_type.items()):
        print(f"  - {ctype}: {count}")
    print("\nExemples (périmètre projet, dont T03 et T04) :")
    for r in rows[:12]:
        print(f"  [{r['id']}] {r['dci']} ({r['conflict_type']}) — {r['annotation']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
