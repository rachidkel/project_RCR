"""W3 — Désaccords au niveau champ entre les registres pharmaceutiques.

La semaine 4 comparait des **listes de marques** par DCI : deux listes qui
diffèrent ne sont pas forcément deux valeurs contradictoires, d'où la remarque
de l'enseignant. Ici, un candidat est :

    un produit (même DCI, dosage et forme) × un champ × deux sources

Champs comparés : ``statut``, ``forme``, ``dosage`` et ``marque`` (présence ou
absence d'une marque pour le même produit). Chaque valeur est datée avec
l'édition de sa source (``config/sources.yaml``) :

- ``S_MIPH_NOMENCLATURE`` : nomenclature active août 2026 ;
- ``S_DZ_NOMENCLATURE`` : export 2018, « registre MIPH circa 2018 » ;
- ``S_PHARMNET`` : snapshot API 2026-11-13 (rang 4).

Deux valeurs identiques après normalisation (« 500MG » / « 500 mg »,
« actif » / « inscrit ») restent des **candidats** : l'humain les classe
``reformulation``. ``true_disagreement`` est la pré-classification automatique
utilisée pour ne montrer dans une réponse que les désaccords réels.

Exemple :
    from pharmeazor.conflicts import field_conflicts, sample

    rows = field_conflicts("RAMIPRIL")        # tous les champs, toutes les paires
    vingt = sample(rows, n=20, seed=2026)     # échantillon reproductible
    print(vingt[0].display())                 # ligne telle que le système l'affiche
"""
from __future__ import annotations

import csv
import random
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from .config import PROCESSED, RAW
from .normalize import canonical_key
from .textnorm import norm

SOURCES_YAML = Path(__file__).resolve().parents[2] / "config" / "sources.yaml"

MIPH_ACTIVE = PROCESSED / "nomenclature" / "nomenclature_active.csv"
MIPH_NON_RENOUVELES = PROCESSED / "nomenclature" / "non_renouveles.csv"
MIPH_RETRAITS = PROCESSED / "nomenclature" / "retraits.csv"
DZ_EXPORT = RAW / "nomenclature" / "algerian_drug_nomenclature.csv"
PHARMNET_ALL = PROCESSED / "pharmnet" / "produits.csv"

REGISTRY_SOURCES = ("S_MIPH_NOMENCLATURE", "S_DZ_NOMENCLATURE", "S_PHARMNET")

SHORT_NAMES = {
    "S_MIPH_NOMENCLATURE": "MIPH",
    "S_DZ_NOMENCLATURE": "Export DZ",
    "S_PHARMNET": "Pharm'Net",
}

# Ordre d'autorité : rang d'abord, puis date de l'édition (MIPH 2026 > export 2018).
# Le premier de chaque paire est la source retenue, le second la source signalée.
PAIRS = (
    ("S_MIPH_NOMENCLATURE", "S_DZ_NOMENCLATURE"),
    ("S_MIPH_NOMENCLATURE", "S_PHARMNET"),
    ("S_DZ_NOMENCLATURE", "S_PHARMNET"),
)

# Statuts canoniques : la valeur brute reste affichée, la classe sert à décider
# si deux sources disent vraiment la même chose.
_STATUS_LABELS = {
    "enregistre": "enregistré",
    "non_renouvele": "non renouvelé",
    "retire": "retiré",
}

_STATUS_RAW = {
    "actif": "enregistre",
    "inscrit": "enregistre",
    "enregistre": "enregistre",
    "non_renouvele": "non_renouvele",
    "non renouvele": "non_renouvele",
    "retire": "retire",
}

PHARMNET_STATUS = {
    "ENREGISTRE": "enregistre",
    "NON_RENOUVELE": "non_renouvele",
    "RETIRE": "retire",
}

_FORM_CLASSES = (
    ("poudre", ("PDRE", "PDR", "POUDRE")),
    ("comprime", ("COMP",)),
    ("gelule", ("GELULE", "GLES", "CAPSULE", "GELLULE")),
    ("suppositoire", ("SUPPO",)),
    ("collyre", ("COLLY",)),
    ("injectable", ("INJ", "INJECT")),
    ("suspension", ("SUSP",)),
    ("sirop", ("SIROP",)),
    ("sachet", ("SACH",)),
)

_TOPICAL = ("CREME", "POMMADE", "LOTION", "EMULSION")


@dataclass(frozen=True)
class FieldConflict:
    """Un désaccord candidat : un produit, un champ, deux sources datées."""

    id: str
    dci: str
    product: str
    field: str
    source_a: str
    value_a: str
    date_a: str
    source_b: str
    value_b: str
    date_b: str
    product_key: str = ""

    @property
    def true_disagreement(self) -> bool:
        """Pré-classification : les deux valeurs diffèrent-elles vraiment ?

        Une simple différence d'écriture (« 500MG » / « 500 mg », « COMPRIME
        PELLICULE » / « COMP. PELLI. ») donne ``False`` : c'est une
        reformulation, pas un désaccord. La lecture humaine tranche ensuite.
        """
        if self.field == "statut":
            return _status_set(self.value_a) != _status_set(self.value_b)
        if self.field == "dosage":
            return _dose_set(self.value_a) != _dose_set(self.value_b)
        if self.field == "forme":
            return _form_set(self.value_a) != _form_set(self.value_b)
        return True  # marque : les ensembles de marques diffèrent par construction

    @property
    def verdict(self) -> str:
        return "vrai_desaccord" if self.true_disagreement else "reformulation"

    def display(self) -> str:
        """Ligne telle qu'elle apparaît dans la réponse : les deux valeurs datées."""
        kept = SHORT_NAMES.get(self.source_a, self.source_a)
        other = SHORT_NAMES.get(self.source_b, self.source_b)
        return (
            f"Désaccord détecté ({self.field}) : « {self.value_a} » ({kept}, {self.date_a}) "
            f"retenue ; « {self.value_b} » ({other}, {self.date_b}) signalée comme différente."
        )

    def as_trace(self) -> dict:
        """Forme attendue par ``trace.build_trace`` (contrat W2)."""
        return {
            "id": self.id,
            "dci": self.dci,
            "product": self.product,
            "field": self.field,
            "value_kept": self.value_a,
            "source_kept": self.source_a,
            "date_kept": self.date_a,
            "value_other": self.value_b,
            "source_other": self.source_b,
            "date_other": self.date_b,
            "display": self.display(),
        }

    def as_row(self) -> dict:
        """Ligne CSV pour ``conflicts_fields.csv``."""
        return {
            "id": self.id,
            "dci": self.dci,
            "product": self.product,
            "field": self.field,
            "source_a": self.source_a,
            "value_a": self.value_a,
            "date_a": self.date_a,
            "source_b": self.source_b,
            "value_b": self.value_b,
            "date_b": self.date_b,
            "true_disagreement": "oui" if self.true_disagreement else "non",
        }


# ------------------------------------------------------------------ normalisation
def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _ascii(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def dose_key(value: str) -> str:
    """Clé de dosage : casse, espaces, virgule et points de suspension ignorés."""
    text = re.sub(r"\s+", "", _ascii(value).replace(",", ".")).upper()
    return "" if text in ("", "N", "NAN", "NONE") else text


def form_class(value: str) -> str:
    """Classe galénique grossière : deux écritures de la même forme se rejoignent."""
    text = re.sub(r"\s+", " ", _ascii(value).replace(".", " ")).upper().strip()
    if not text:
        return ""
    for name, needles in _FORM_CLASSES:
        if any(needle in text for needle in needles):
            return name
    if any(needle in text for needle in _TOPICAL):
        return "topique"
    if "SOL" in text and "BUV" in text:
        return "solution_buvable"
    return text.lower()


def status_class(value: str) -> str:
    text = norm(value)
    if text in _STATUS_RAW:
        return _STATUS_RAW[text]
    for key, label in _STATUS_RAW.items():
        if key in text:
            return label
    return text


def _status_set(value: str) -> set[str]:
    return {status_class(part) for part in _split_values(value) if part}


def _dose_set(value: str) -> set[str]:
    return {dose_key(part) for part in _split_values(value) if part}


def _form_set(value: str) -> set[str]:
    return {form_class(part) for part in _split_values(value) if part}


def _split_values(value: str) -> list[str]:
    return [part.strip() for part in str(value or "").split(";") if part.strip()]


def _labels(values) -> str:
    return "; ".join(sorted({_clean(v) for v in values if _clean(v)}))


def _status_labels(values) -> str:
    return "; ".join(sorted({_STATUS_LABELS.get(status_class(v), _clean(v)) for v in values if _clean(v)}))


# ------------------------------------------------------------------ sources datées
@lru_cache(maxsize=1)
def source_meta() -> dict[str, dict]:
    """Rang, édition (date affichée) et nom court lus dans config/sources.yaml."""
    raw = {}
    if SOURCES_YAML.exists():
        raw = yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8")) or {}
    meta = {}
    for source_id in REGISTRY_SOURCES:
        info = dict(raw.get(source_id) or {})
        meta[source_id] = {
            "rank": int(info.get("rank", 5)),
            "date": str(info.get("edition") or info.get("collected_at") or "date inconnue"),
            "name": str(info.get("name") or source_id),
            "short": SHORT_NAMES.get(source_id, source_id),
        }
    return meta


# ------------------------------------------------------------------ chargement
@dataclass
class _Product:
    source: str
    dci: str
    brand: str
    brand_key: str
    dose: str
    dose_key: str
    form: str
    form_class: str
    status: str
    status_class: str


def _add(records: dict, source: str, dci: str, brand: str, dose: str, form: str, status: str) -> None:
    key = canonical_key(dci)
    brand = _clean(brand)
    if not key or not brand:
        return
    records[source][key].append(
        _Product(
            source=source,
            dci=key,
            brand=brand,
            brand_key=norm(brand),
            dose=_clean(dose),
            dose_key=dose_key(dose),
            form=_clean(form),
            form_class=form_class(form),
            status=_clean(status),
            status_class=status_class(status),
        )
    )


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


@lru_cache(maxsize=1)
def _records() -> dict[str, dict[str, list[_Product]]]:
    """Toutes les fiches produit, groupées par source puis par DCI canonique."""
    records: dict[str, dict[str, list[_Product]]] = {
        source: defaultdict(list) for source in REGISTRY_SOURCES
    }

    miph = "S_MIPH_NOMENCLATURE"
    for path, status in (
        (MIPH_ACTIVE, "actif"),
        (MIPH_NON_RENOUVELES, "non_renouvele"),
        (MIPH_RETRAITS, "retire"),
    ):
        for row in _read_csv(path):
            _add(records, miph, row.get("DENOMINATION COMMUNE INTERNATIONALE", ""),
                 row.get("NOM DE MARQUE", ""), row.get("DOSAGE", ""),
                 row.get("FORME", ""), status)

    for row in _read_csv(DZ_EXPORT):
        _add(records, "S_DZ_NOMENCLATURE", row.get("inn", ""), row.get("brand_name", ""),
             row.get("dosage", ""), row.get("form", ""), "inscrit")

    for row in _read_csv(PHARMNET_ALL):
        registre = _clean(row.get("registre")).upper()
        status = PHARMNET_STATUS.get(registre, registre.lower())
        _add(records, "S_PHARMNET", row.get("dci", ""), row.get("nom_commercial", ""),
             row.get("dosage", ""), row.get("forme", ""), status)

    return records


# ------------------------------------------------------------------ candidats
def _product_label(rows: list[_Product]) -> str:
    first = sorted(rows, key=lambda r: (r.brand_key, r.dose_key, r.form_class))[0]
    parts = [first.brand]
    if first.dose:
        parts.append(first.dose)
    if first.form:
        parts.append(first.form)
    return _clean(" ".join(parts))


def _make(dci: str, product: str, product_key: str, field_name: str,
          source_a: str, values_a, source_b: str, values_b, meta: dict) -> dict:
    return {
        "dci": dci,
        "product": product,
        "product_key": product_key,
        "field": field_name,
        "source_a": source_a,
        "value_a": values_a,
        "date_a": meta[source_a]["date"],
        "source_b": source_b,
        "value_b": values_b,
        "date_b": meta[source_b]["date"],
    }


def _brand_candidates(dci: str, source_a: str, source_b: str,
                      rows_a: list[_Product], rows_b: list[_Product], meta: dict) -> list[dict]:
    out: list[dict] = []
    by_a: dict[str, list[_Product]] = defaultdict(list)
    by_b: dict[str, list[_Product]] = defaultdict(list)
    for row in rows_a:
        by_a[row.brand_key].append(row)
    for row in rows_b:
        by_b[row.brand_key].append(row)

    for brand_key in sorted(set(by_a) & set(by_b)):
        ga, gb = by_a[brand_key], by_b[brand_key]
        product = _product_label(ga)
        product_key = f"{dci}|{ga[0].brand_key}"

        doses_a, doses_b = _labels(r.dose for r in ga), _labels(r.dose for r in gb)
        if {r.dose for r in ga} != {r.dose for r in gb}:
            out.append(_make(dci, product, product_key, "dosage",
                             source_a, doses_a or "absent", source_b, doses_b or "absent", meta))

        forms_a, forms_b = _labels(r.form for r in ga), _labels(r.form for r in gb)
        if {r.form for r in ga} != {r.form for r in gb}:
            out.append(_make(dci, product, product_key, "forme",
                             source_a, forms_a or "absent", source_b, forms_b or "absent", meta))

        statuts_a = {r.status_class for r in ga}
        statuts_b = {r.status_class for r in gb}
        if statuts_a != statuts_b:
            out.append(_make(dci, product, product_key, "statut",
                             source_a, _status_labels(r.status for r in ga),
                             source_b, _status_labels(r.status for r in gb), meta))
    return out


def _brand_presence_candidates(dci: str, source_a: str, source_b: str,
                               rows_a: list[_Product], rows_b: list[_Product],
                               meta: dict) -> list[dict]:
    """Même produit (DCI, dosage, forme) mais marques présentes différentes."""
    products_a: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    products_b: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for row in rows_a:
        products_a[(row.dose_key, row.form_class)].setdefault(row.brand_key, row.brand)
    for row in rows_b:
        products_b[(row.dose_key, row.form_class)].setdefault(row.brand_key, row.brand)

    out: list[dict] = []
    for key in sorted(set(products_a) & set(products_b)):
        brands_a, brands_b = set(products_a[key]), set(products_b[key])
        if brands_a == brands_b:
            continue
        only_a = sorted(brands_a - brands_b)
        only_b = sorted(brands_b - brands_a)
        dose, form = key
        product = _clean(f"{dose or 'dosage non précisé'} {form or 'forme non précisée'}")
        value_a = _labels(products_a[key][brand] for brand in only_a) if only_a else "absente"
        value_b = _labels(products_b[key][brand] for brand in only_b) if only_b else "absente"
        out.append(_make(dci, product, f"{dci}|{dose}|{form}", "marque",
                         source_a, value_a or "absente", source_b, value_b or "absente", meta))
    return out


@lru_cache(maxsize=1)
def _all_conflicts() -> tuple[FieldConflict, ...]:
    records = _records()
    meta = source_meta()
    seen: dict[tuple, dict] = {}

    for source_a, source_b in PAIRS:
        common = sorted(set(records[source_a]) & set(records[source_b]))
        for dci in common:
            rows_a, rows_b = records[source_a][dci], records[source_b][dci]
            candidates = _brand_candidates(dci, source_a, source_b, rows_a, rows_b, meta)
            candidates += _brand_presence_candidates(dci, source_a, source_b, rows_a, rows_b, meta)
            for item in candidates:
                key = (item["dci"], item["field"], item["product"], item["source_a"],
                       item["value_a"], item["source_b"], item["value_b"])
                if key and key not in seen:
                    seen[key] = item

    ordered = sorted(seen.values(), key=lambda c: (
        c["dci"], c["field"], c["product"], c["source_a"], c["value_a"],
        c["source_b"], c["value_b"]))
    out = []
    for idx, item in enumerate(ordered, start=1):
        out.append(FieldConflict(
            id=f"C{idx:05d}",
            dci=item["dci"],
            product=item["product"],
            field=item["field"],
            source_a=item["source_a"],
            value_a=item["value_a"],
            date_a=item["date_a"],
            source_b=item["source_b"],
            value_b=item["value_b"],
            date_b=item["date_b"],
            product_key=item["product_key"],
        ))
    return tuple(out)


def field_conflicts(dci: str | None = None) -> list[FieldConflict]:
    """Tous les candidats, ou ceux d'une seule DCI (clé canonique acceptée)."""
    rows = _all_conflicts()
    if dci:
        key = canonical_key(dci)
        rows = tuple(row for row in rows if row.dci == key)
    return list(rows)


def conflicts_for_sources(dci: str, sources) -> list[FieldConflict]:
    """Candidats dont **les deux** sources figurent dans les preuves d'une réponse."""
    present = set(sources)
    return [row for row in field_conflicts(dci)
            if row.source_a in present and row.source_b in present]


def sample(conflicts: list[FieldConflict], n: int = 20, seed: int = 2026) -> list[FieldConflict]:
    """Échantillon aléatoire reproductible : la liste est triée par id avant tirage."""
    ordered = sorted(conflicts, key=lambda row: row.id)
    if n >= len(ordered):
        return ordered
    return random.Random(seed).sample(ordered, n)


def stats(conflicts: list[FieldConflict] | None = None) -> dict:
    """Comptage par champ et part de vrais désaccords (pré-classification)."""
    rows = conflicts if conflicts is not None else field_conflicts()
    by_field: dict[str, int] = defaultdict(int)
    true = 0
    for row in rows:
        by_field[row.field] += 1
        true += int(row.true_disagreement)
    return {
        "total": len(rows),
        "by_field": dict(sorted(by_field.items())),
        "true": true,
        "rate": (true / len(rows)) if rows else None,
    }
