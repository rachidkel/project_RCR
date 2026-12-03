

from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from itertools import combinations
from pathlib import Path
from typing import Any

from .answer import Evidence, severity
from .config import PROCESSED
from .enrich import GENERIC_CLASSES, SALT_WORDS, GraphExpander
from .graph import KnowledgeGraph
from .query import Entity, QueryAnalysis, analyze_query
from .textnorm import norm

NOMENCLATURE_DIR = PROCESSED / "nomenclature"
RCP_SECTIONS = ("4.2", "4.4")
REGISTRY_PREFIXES = ("nomenclature", "nomenclature_dz", "pharmnet", "dwa")

ABSENCE_WORDING = (
    "Aucune entrée spécifique ne documente cette paire dans le corpus chargé. "
    "Cette absence ne signifie pas absence de risque : elle doit être signalée "
    "comme une limite de la base documentaire."
)


# --------------------------------------------------------------------------- #
# Modèles partagés (interfaces gelées au kickoff)
# --------------------------------------------------------------------------- #
@dataclass
class Step:
    

    name: str
    inputs: dict
    outputs: dict
    evidence_ids: list[str] = field(default_factory=list)


@dataclass
class ChainResult:


    steps: list[Step]
    evidence: list[Evidence]
    max_level: str | None
    absences: list[str]
    related: list[dict]
    equivalents: list[dict] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Utilitaires
# --------------------------------------------------------------------------- #
def _gkey(value: Any) -> str:


    return KnowledgeGraph._normalize(str(value or ""))


def _dedupe(values):
   

    seen = set()
    out = []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def _dedupe_items(items):

    seen = set()
    out = []
    for item in items:
        key = tuple(sorted(item.items())) if isinstance(item, dict) else item
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _dci_exact(value: str | None, entity_dci: str | None) -> bool:

    if not value or not entity_dci:
        return False
    value_tokens = set(norm(value).split())
    entity_tokens = set(norm(entity_dci).split())
    if not entity_tokens:
        return False
    return entity_tokens <= value_tokens and (value_tokens - entity_tokens) <= SALT_WORDS


def _registry_chunks(entity: Entity, records) -> list[str]:

    if not entity.dci:
        return []
    found: dict[str, list[str]] = defaultdict(list)
    for record in records:
        prefix = record.get("chunk_id", "").split(":", 1)[0]
        if prefix not in REGISTRY_PREFIXES:
            continue
        metadata = record.get("metadata") or {}
        if _dci_exact(metadata.get("dci") or metadata.get("inn"), entity.dci):
            found[prefix].append(record["chunk_id"])
    return _dedupe(chunk_id for ids in found.values() for chunk_id in sorted(ids)[:2])


def _known_interactions(entity: Entity, graph) -> int:

    if not entity.dci or _gkey(entity.dci) not in graph.graph:
        return 0
    return len(graph.interactions_for(entity.dci))


def _classes_in_graph(entity: Entity, graph) -> list[str]:

    classes = {_gkey(name) for name in entity.classes}
    return sorted(name for name in classes if name in graph.graph and name not in GENERIC_CLASSES)


# --------------------------------------------------------------------------- #
# Entités et paires
# --------------------------------------------------------------------------- #
@dataclass
class _Component:

    origin: int
    entity: Entity
    parent: str | None = None

    @property
    def label(self) -> str:
        return (self.entity.term or self.entity.dci or "?").strip()


def _split_parts(dci: str | None) -> list[str]:

    return [part.strip() for part in (dci or "").split("+") if part.strip()]


def split_combinations(entities) -> list[_Component]:


    components: list[_Component] = []
    seen: set[str] = set()
    for origin, entity in enumerate(entities):
        parts = _split_parts(entity.dci)
        if len(parts) <= 1:
            key = _gkey(entity.dci or entity.term)
            if key and key not in seen:
                seen.add(key)
                components.append(_Component(origin, entity))
            continue
        for part in parts:
            key = _gkey(part)
            if not key or key in seen:
                continue
            seen.add(key)
            components.append(
                _Component(
                    origin,
                    replace(entity, term=part.lower(), dci=key, classes=[]),
                    parent=entity.dci,
                )
            )
    return components


# --------------------------------------------------------------------------- #
# Équivalents (nomenclature algérienne, statut actif uniquement)
# --------------------------------------------------------------------------- #
def _nomenclature_rows(data_dir: Path) -> list[dict]:

    rows: list[dict] = []
    for filename in ("nomenclature_active.csv", "non_renouveles.csv", "retraits.csv"):
        path = Path(data_dir) / filename
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                row["_file"] = filename
                row["_status"] = (row.get("status") or "").strip().lower()
                rows.append(row)
    return rows


def find_equivalents(dci: str, data_dir: Path | None = None) -> list[dict]:


    rows = _nomenclature_rows(Path(data_dir or NOMENCLATURE_DIR))
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in rows:
        if row["_status"] != "actif":
            continue
        if not _dci_exact(row.get("DENOMINATION COMMUNE INTERNATIONALE"), dci):
            continue
        form = (row.get("FORME") or "").strip()
        dosage = (row.get("DOSAGE") or "").strip()
        brand = (row.get("NOM DE MARQUE") or "").strip()
        if brand:
            groups[(form, dosage)].append(brand)

    equivalents = [
        {
            "dci": dci,
            "forme": form,
            "dosage": dosage,
            "marques": sorted(set(brands)),
            "nombre": len(set(brands)),
            "statut": "actif",
        }
        for (form, dosage), brands in groups.items()
    ]
    return sorted(equivalents, key=lambda item: (-item["nombre"], item["forme"], item["dosage"]))


# --------------------------------------------------------------------------- #
# RCP : posologie (4.2) et précautions (4.4)
# --------------------------------------------------------------------------- #
def _rcp_chunks(entity: Entity, records) -> dict[str, list[dict]]:

    sections: dict[str, list[dict]] = {section: [] for section in RCP_SECTIONS}
    seen: dict[str, set[str]] = {section: set() for section in RCP_SECTIONS}
    for record in records:
        if not record.get("chunk_id", "").startswith("anpp:"):
            continue
        metadata = record.get("metadata") or {}
        if not _dci_exact(metadata.get("dci"), entity.dci):
            continue
        raw_section = str(metadata.get("section") or "")
        for section in RCP_SECTIONS:
            if (
                raw_section == section
                or raw_section.startswith(section + "#")
                or raw_section.startswith(section + ".")
            ):
                fingerprint = norm(record.get("text", ""))[:400]
                if fingerprint not in seen[section]:
                    seen[section].add(fingerprint)
                    sections[section].append(record)
    for section in RCP_SECTIONS:
        sections[section].sort(key=lambda record: record["chunk_id"])
        sections[section] = sections[section][:3]
    return sections


def _topical_limitation(chunk: dict) -> str:

    product = norm((chunk.get("metadata") or {}).get("product", ""))
    topical = r"\b(gel|creme|pommade|collyre|patch|solution cutanee)\b"
    if re.search(topical, product):
        return (
            "RCP d'une forme topique/locale : ne pas en déduire la posologie "
            "orale ni les précautions de la forme générale."
        )
    return ""


# --------------------------------------------------------------------------- #
# Preuves
# --------------------------------------------------------------------------- #
def _scope_rank(evidence: Evidence) -> int:

    signals = " ".join(evidence.why)
    for rank, scope in enumerate(("graph:direct", "graph:class", "graph:related_class")):
        if scope in signals:
            return rank
    return 3


class _EvidenceBook:
   

    def __init__(self, retriever) -> None:
        self.by_id = dict(getattr(retriever, "by_id", {}) or {})
        if not self.by_id:
            self.by_id = {
                record["chunk_id"]: record
                for record in (getattr(retriever, "records", []) or [])
                if "chunk_id" in record
            }
        self.items: dict[str, Evidence] = {}

    def add(self, chunk_ids, why: list[str]) -> list[str]:
        kept: list[str] = []
        for chunk_id in _dedupe(chunk_ids):
            record = self.by_id.get(chunk_id)
            if record is None:
                continue
            kept.append(chunk_id)
            if chunk_id in self.items:
                evidence = self.items[chunk_id]
                for reason in why:
                    if reason not in evidence.why:
                        evidence.why.append(reason)
            else:
                self.items[chunk_id] = Evidence(
                    chunk_id=chunk_id,
                    source_id=record.get("source_id", ""),
                    authority_rank=int(record.get("authority_rank", 5) or 5),
                    text=record.get("text", ""),
                    metadata=dict(record.get("metadata") or {}),
                    source_name=record.get("source_name", ""),
                    why=list(why),
                )
        return kept

    def all(self) -> list[Evidence]:
        return sorted(
            self.items.values(),
            key=lambda evidence: (_scope_rank(evidence), evidence.authority_rank, evidence.chunk_id),
        )


# --------------------------------------------------------------------------- #
# Chaîne principale
# --------------------------------------------------------------------------- #
def run_chain(question: str, analysis: QueryAnalysis | None, retriever, graph) -> ChainResult:


    if analysis is None:
        analysis = analyze_query(question or "")
    if graph is None:
        from .enrich import load_default_graph

        graph = load_default_graph()

    records = list(getattr(retriever, "records", []) or [])
    expander = GraphExpander(graph, records)
    book = _EvidenceBook(retriever)
    steps: list[Step] = []

    if analysis.out_of_scope:
        steps.append(
            Step(
                "scope",
                {"question": question},
                {
                    "out_of_scope": True,
                    "intent": analysis.intent,
                    "note": "La question est hors périmètre : W1 doit refuser sans appeler le LLM.",
                },
                [],
            )
        )
        return ChainResult(steps, [], None, [], [], [])

    components = split_combinations(analysis.entities)

    # 1. Entités ------------------------------------------------------------
    entities_output = []
    for component in components:
        entity = component.entity
        entities_output.append(
            {
                "term": entity.term,
                "dci": entity.dci,
                "classes": _classes_in_graph(entity, graph),
                "known_interactions": _known_interactions(entity, graph),
                "registry_chunk_ids": _registry_chunks(entity, records),
                "in_graph": bool(expander._side(entity)),
                "combination": component.parent,
            }
        )
    expected_pairs = sum(
        1 for left, right in combinations(components, 2) if left.origin != right.origin
    )
    steps.append(
        Step(
            "entities",
            {"question": question},
            {
                "entities": entities_output,
                "distinct_drugs": len(components),
                "pairs_expected": expected_pairs,
                "raw_entities": [entity.dci or entity.term for entity in analysis.entities],
            },
            [],
        )
    )

    # 2. Paires + 3. Niveaux + 4. Absences ----------------------------------
    pair_records: list[dict] = []
    absences: list[str] = []
    related_result: list[dict] = []
    skipped_same_product = 0

    for left, right in combinations(components, 2):
        if left.origin == right.origin:
            skipped_same_product += 1
            continue

        label = f"{left.label} + {right.label}"
        missing = [component for component in (left, right) if not expander._side(component.entity)]
        if missing:
            source = left.entity.dci or left.label
            target = right.entity.dci or right.label
            explanation = graph.explain_absence(source, target)
            absences.append(label)
            pair_records.append(
                {
                    "pair": label,
                    "left": left,
                    "right": right,
                    "scope": "absence",
                    "chosen": [],
                    "ignored": [],
                    "related_ids": [],
                    "related": [],
                    "level": None,
                    "missing": [component.label for component in missing],
                    "no_passage": False,
                    "graph_message": explanation.get("message", ""),
                    "evidence_ids": [],
                }
            )
            continue

        pair_analysis = replace(
            analysis,
            entities=[left.entity, right.entity],
        )
        ids, trace = expander.expand(pair_analysis)
        scopes = trace.get("scopes", {})
        direct = [chunk_id for chunk_id in ids if scopes.get(chunk_id) == "direct"]
        class_scope = [chunk_id for chunk_id in ids if scopes.get(chunk_id) == "class"]
        related_ids = [chunk_id for chunk_id in ids if scopes.get(chunk_id) == "related_class"]

        if direct:
            scope, chosen, ignored = "direct", direct, class_scope
        elif class_scope:
            scope, chosen, ignored = "class", class_scope, []
        elif related_ids:
            scope, chosen, ignored = "related_class", related_ids, []
        else:
            scope, chosen, ignored = "absence", [], []

        evidence_ids: list[str] = []
        level = None
        graph_message = ""
        no_passage = False

        if scope in ("direct", "class"):
            evidence_ids = book.add(chosen, [f"graph:{scope}", f"pair={label}"])
            levels = [
                book.by_id[chunk_id].get("metadata", {}).get("niveau", "")
                for chunk_id in chosen
                if book.by_id.get(chunk_id, {}).get("metadata", {}).get("niveau")
            ]
            level = min(levels, key=severity) if levels else None
        elif scope == "related_class":
            evidence_ids = book.add(
                related_ids,
                ["graph:related_class", f"pair={label}"],
            )
            for item in _dedupe_items(trace.get("related", [])):
                if item not in related_result:
                    related_result.append(item)
            absences.append(label)
            graph_message = "Aucune entrée directe ou de classe : preuve indirecte de classe voisine."
        else:
            found = sum(int(item.get("interactions", 0)) for item in trace.get("pairs", []))
            absences.append(label)
            no_passage = found > 0
            if no_passage:
                graph_message = (
                    "Interaction présente dans le graphe mais aucun passage du corpus "
                    "ne la porte : elle ne peut pas être citée."
                )
            else:
                source = left.entity.dci or left.label
                target = right.entity.dci or right.label
                graph_message = graph.explain_absence(source, target).get("message", "")

        pair_records.append(
            {
                "pair": label,
                "left": left,
                "right": right,
                "scope": scope,
                "chosen": chosen,
                "ignored": ignored,
                "related_ids": related_ids,
                "related": _dedupe_items(trace.get("related", [])),
                "level": level,
                "missing": [],
                "no_passage": no_passage,
                "graph_message": graph_message,
                "evidence_ids": _dedupe(evidence_ids),
            }
        )

    def _entries(chunk_ids, scope: str) -> list[dict]:


        grouped: dict[tuple[str, str], dict] = {}
        for chunk_id in chunk_ids:
            metadata = book.by_id.get(chunk_id, {}).get("metadata", {})
            label = metadata.get("label") or (
                f"{metadata.get('substance', '')} - {metadata.get('cible', '')}".strip(" -")
            )
            level = metadata.get("niveau", "")
            key = (label or chunk_id, level)
            entry = grouped.setdefault(
                key,
                {"label": label or chunk_id, "level": level, "scope": scope, "chunk_ids": []},
            )
            entry["chunk_ids"].append(chunk_id)
        return list(grouped.values())

    pairs_output = []
    for pair in pair_records:
        pairs_output.append(
            {
                "pair": pair["pair"],
                "entities": [
                    pair["left"].entity.dci or pair["left"].label,
                    pair["right"].entity.dci or pair["right"].label,
                ],
                "scope": pair["scope"],
                "entries": _entries(pair["chosen"], pair["scope"]),
                "ignored_entries": _entries(pair["ignored"], "class"),
                "missing": pair["missing"],
                "no_passage": pair["no_passage"],
                "graph_message": pair["graph_message"],
                "evidence_ids": pair["evidence_ids"],
            }
        )

    steps.append(
        Step(
            "pairs",
            {"entities": [component.label for component in components]},
            {
                "pairs": pairs_output,
                "checked": len(pair_records),
                "pairs_expected": expected_pairs,
                "direct_pairs": sum(1 for pair in pair_records if pair["scope"] == "direct"),
                "class_pairs": sum(1 for pair in pair_records if pair["scope"] == "class"),
                "related_pairs": sum(1 for pair in pair_records if pair["scope"] == "related_class"),
                "absence_pairs": sum(1 for pair in pair_records if pair["scope"] == "absence"),
                "skipped_same_product": skipped_same_product,
            },
            _dedupe(chunk_id for pair in pair_records for chunk_id in pair["evidence_ids"]),
        )
    )

    # 3. Niveaux ------------------------------------------------------------
    candidates = [
        (severity(pair["level"]), 0 if pair["scope"] == "direct" else 1, pair["level"], pair["scope"], pair["pair"])
        for pair in pair_records
        if pair["scope"] in ("direct", "class") and pair["level"]
    ]
    best = min(candidates) if candidates else None
    max_level = best[2] if best else None
    max_scope = best[3] if best else None

    related_levels = []
    for pair in pair_records:
        if pair["scope"] != "related_class":
            continue
        levels = [
            book.by_id[chunk_id].get("metadata", {}).get("niveau", "")
            for chunk_id in pair["related_ids"]
            if book.by_id.get(chunk_id, {}).get("metadata", {}).get("niveau")
        ]
        if levels:
            related_levels.append(min(levels, key=severity))

    levels_output = []
    for pair in pair_records:
        if pair["scope"] in ("direct", "class"):
            levels_output.append(
                {
                    "pair": pair["pair"],
                    "level": pair["level"],
                    "scope": pair["scope"],
                    "via": [],
                    "evidence_ids": pair["evidence_ids"],
                }
            )
        elif pair["scope"] == "related_class":
            levels_output.append(
                {
                    "pair": pair["pair"],
                    "level": None,
                    "scope": "related_class",
                    "via": sorted({item["via"] for item in pair["related"] if item.get("via")}),
                    "related_class_level": next(
                        (
                            book.by_id[chunk_id].get("metadata", {}).get("niveau", "")
                            for chunk_id in pair["related_ids"]
                            if book.by_id.get(chunk_id, {}).get("metadata", {}).get("niveau")
                        ),
                        None,
                    ),
                    "evidence_ids": pair["evidence_ids"],
                }
            )
        else:
            levels_output.append(
                {
                    "pair": pair["pair"],
                    "level": None,
                    "scope": "absence",
                    "via": [],
                    "evidence_ids": [],
                }
            )

    if related_levels:
        class_note = (
            "Aucune entrée directe ou de classe ne fixe le niveau de la paire. "
            "Les passages marqués graph:related_class portent sur des classes "
            "voisines : ils sont cités comme preuve indirecte et ne fixent jamais "
            "le niveau d'interaction."
        )
    else:
        class_note = ""

    steps.append(
        Step(
            "levels",
            {"pairs": [pair["pair"] for pair in pair_records]},
            {
                "levels": levels_output,
                "max_level": max_level,
                "max_level_scope": max_scope,
                "direct_or_class_max_level": max_level,
                "related_class_max_level": min(related_levels, key=severity) if related_levels else None,
                "class_evidence_note": class_note,
            },
            _dedupe(chunk_id for pair in pair_records for chunk_id in pair["evidence_ids"]),
        )
    )

    # 4. Absences -----------------------------------------------------------
    absence_outputs = []
    for pair in pair_records:
        if pair["scope"] in ("direct", "class"):
            continue
        related_entries = []
        for item in pair["related"]:
            related_entries.append(
                {
                    "label": item.get("class", ""),
                    "via": item.get("via", ""),
                    "scope": "related_class",
                    "evidence_ids": pair["evidence_ids"],
                    "note": (
                        "Preuve indirecte de classe : elle ne concerne pas "
                        "spécifiquement le médicament de la question."
                    ),
                }
            )
        absence_outputs.append(
            {
                "pair": pair["pair"],
                "relation_found": False,
                "message": ABSENCE_WORDING,
                "graph_message": pair["graph_message"],
                "missing": pair["missing"],
                "no_passage": pair["no_passage"],
                "related_entries": related_entries,
                "evidence_ids": pair["evidence_ids"],
            }
        )
    steps.append(
        Step(
            "absences",
            {"pairs": [pair["pair"] for pair in pair_records if pair["scope"] not in ("direct", "class")]},
            {"absences": absence_outputs, "count": len(absence_outputs)},
            _dedupe(chunk_id for pair in pair_records for chunk_id in pair["evidence_ids"]),
        )
    )

    # 5. Équivalents --------------------------------------------------------
    equivalents_output = []
    equivalents_flat: list[dict] = []
    for component in components:
        entity = component.entity
        if not entity.dci:
            continue
        groups = find_equivalents(entity.dci)
        equivalents_output.append(
            {
                "entity": entity.dci,
                "presentations": groups,
                "note": (
                    "Seuls les produits au statut actif sont proposés ; "
                    "les non renouvelés et les retirés sont exclus."
                ),
            }
        )
        for group in groups:
            equivalents_flat.append({"entity": entity.dci, **group})
    steps.append(
        Step(
            "equivalents",
            {"entities": [component.entity.dci for component in components if component.entity.dci]},
            {"equivalents": equivalents_output, "presentation_count": len(equivalents_flat)},
            [],
        )
    )

    # 6. Posologie et précautions (RCP 4.2 / 4.4) --------------------------
    rcp_output = []
    rcp_evidence: list[str] = []
    for component in components:
        entity = component.entity
        if not entity.dci:
            continue
        sections = _rcp_chunks(entity, records)
        section_output = {}
        for section, chunks in sections.items():
            section_output[section] = [
                {
                    "chunk_id": chunk["chunk_id"],
                    "source_id": chunk.get("source_id", ""),
                    "product": (chunk.get("metadata") or {}).get("product", ""),
                    "excerpt": chunk.get("text", "")[:700],
                    "limitation": _topical_limitation(chunk),
                }
                for chunk in chunks
            ]
            rcp_evidence.extend(
                book.add(
                    [chunk["chunk_id"] for chunk in chunks],
                    [f"chain:rcp_{section}", f"entity={entity.dci}"],
                )
            )
        rcp_output.append(
            {
                "entity": entity.dci,
                "sections": section_output,
                "note": (
                    "Extraits du RCP ANPP ; la posologie maximale et les "
                    "précautions doivent être lues dans ces passages."
                )
                if any(section_output.values())
                else "Aucun RCP ANPP 4.2/4.4 trouvé pour cette DCI dans le corpus.",
            }
        )
    steps.append(
        Step(
            "rcp",
            {
                "entities": [component.entity.dci for component in components if component.entity.dci],
                "sections": list(RCP_SECTIONS),
            },
            {"entities": rcp_output},
            _dedupe(rcp_evidence),
        )
    )

    return ChainResult(
        steps=steps,
        evidence=book.all(),
        max_level=max_level,
        absences=absences,
        related=related_result,
        equivalents=equivalents_flat,
    )