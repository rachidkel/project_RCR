"""Règles explicites et métadonnées de sources (Semaine 4, W3).

Combine l'ordre d'autorité des sources, le niveau d'interaction le plus grave
(avec conservation des conditions de dose ou de contexte), le signalement des
sources faibles (rang 4), des preuves indirectes, des RCP topiques et des
désaccords entre registres.

Exemple :
    from pharmeazor.rules import apply_rules, source_info
    report = apply_rules(evidence, analysis)
    info = source_info("S_ANSM_THESAURUS")
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from pharmeazor.answer import (
    INTERACTION_INTENTS,
    KNOWN_SOURCES,
    LEVELS,
    REFUSAL,
    REGISTRY_PREFIXES,
    UNKNOWN,
    Evidence,
    severity,
)
from pharmeazor.textnorm import norm

SOURCES_YAML = Path(__file__).resolve().parents[2] / "config" / "sources.yaml"

_TOPICAL = re.compile(
    r"\b(gel|creme|pommade|collyre|patch|solution cutanee|emulsion cutanee|lotion)\b"
)

_LEVEL_PATTERNS = [
    ("Contre-indication", re.compile(r"\bcontre[- ]?indication\b", re.IGNORECASE)),
    ("Association déconseillée", re.compile(r"\bassociation\s+d[ée]conseill[ée]e\b", re.IGNORECASE)),
    ("Précaution d'emploi", re.compile(r"\bpr[ée]caution(?:s)?\s+d['’]emploi\b", re.IGNORECASE)),
    ("A prendre en compte", re.compile(r"\b[àa]\s+prendre\s+en\s+compte\b", re.IGNORECASE)),
]

_DOSE_COND_RE = re.compile(
    r"(?:"
    r"(?:>=|<=|=<|≥|≤|>|<)\s*\d+(?:[.,]\d+)?\s*(?:mg|g|µg|mcg|ml|UI)"
    r"(?:\s*(?:/|par)\s*(?:prise|jour|semaine|kg|heures?|j|h))?"
    r"(?:\s+et/ou\s+(?:>=|<=|=<|≥|≤|>|<)\s*\d+(?:[.,]\d+)?\s*(?:mg|g|µg|mcg|ml|UI)"
    r"(?:\s*(?:/|par)\s*(?:prise|jour|semaine|kg|heures?|j|h))?)?"
    r"|de\s+\d+(?:[.,]\d+)?\s*(?:à|a)\s*\d+(?:[.,]\d+)?\s*(?:mg|g|µg|mcg|ml|UI)"
    r"(?:\s*(?:/|par)\s*(?:prise|jour|semaine|kg|heures?|j|h))?"
    r"|sup[ée]rieures?\s+[àa]\s+\d+(?:[.,]\d+)?\s*(?:mg|g|µg|mcg|ml|UI)(?:\s*(?:/|par)\s*(?:jour|semaine|kg|j))?"
    r")",
    re.IGNORECASE,
)

_EXTRA_REFUSAL_PATTERNS = [
    re.compile(r"\bquel traitement choisir\b"),
    re.compile(r"\bque me conseillez[- ]vous\b"),
    re.compile(r"\bpuis[- ]je arreter mon traitement\b"),
    re.compile(r"\bai[- ]je besoin d[' ]un\b"),
]


@dataclass
class RuleReport:
    """Résultat déterministe de l'application des règles sur un lot de preuves."""

    kept: list[Evidence]
    flagged: list[tuple[str, str]]          # (chunk_id, raison affichée au lecteur)
    max_level: str | None
    absence_notes: list[str] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    refusal: str | None = None


def _indirect(ev: Evidence) -> bool:
    return any("related_class" in w for w in ev.why)


def _topical(ev: Evidence) -> bool:
    if ev.source_id != "S_ANPP_RCP":
        return False
    product = ev.metadata.get("product") or ev.text[:160]
    return bool(_TOPICAL.search(norm(product)))


def _canonical_level(raw_level: str) -> str:
    """Ramène un libellé de niveau (éventuellement composé) au niveau le plus grave."""
    idx = severity(raw_level)
    if 0 <= idx < len(LEVELS):
        for label, pat in _LEVEL_PATTERNS:
            if pat.search(raw_level) and severity(label) == idx:
                return label
        return LEVELS[idx].capitalize()
    return raw_level.strip()


def _extract_conditions(ev: Evidence, primary_level: str) -> list[str]:
    """Extrait les seuils de dose conditionnant le niveau d'interaction retenu."""
    body = (ev.text or "").split(" | Classe ", 1)[0]
    # Retirer l'en-tête "A + B — Niveau — " pour éviter le bruit du titre.
    parts = body.split(" — ", 2)
    desc = parts[2] if len(parts) == 3 else body

    # Si plusieurs niveaux coexistent dans la description, isoler le bloc du niveau retenu.
    matches = [(label, m.start(), m.end()) for label, pat in _LEVEL_PATTERNS for m in pat.finditer(desc)]
    matches.sort(key=lambda item: item[1])
    segment = desc
    for i, (label, start, end) in enumerate(matches):
        if severity(label) == severity(primary_level):
            next_start = matches[i + 1][1] if i + 1 < len(matches) else len(desc)
            # Cas "Avec le méthotrexate utilisé à des doses > 20 mg/semaine : - contre-indication"
            prefix = desc[max(0, start - 90) : start]
            segment = (prefix if ":" in prefix or "doses" in norm(prefix) else "") + desc[end:next_start]
            break

    conds: list[str] = []
    for m in _DOSE_COND_RE.finditer(segment):
        cond = re.sub(r"\s+", " ", m.group(0)).strip()
        if cond not in conds:
            conds.append(cond)
    return conds


def _format_level(ev: Evidence) -> tuple[str | None, str | None]:
    """Retourne (niveau_formaté, note_conditionnelle) pour une preuve d'interaction."""
    raw_level = (ev.metadata.get("niveau") or "").strip()
    if not raw_level:
        return None, None
    primary = _canonical_level(raw_level)
    conds = _extract_conditions(ev, primary)
    has_compound = "+" in raw_level
    if conds:
        cond_text = " ; ".join(conds)
        formatted = f"{primary} (selon dose : {cond_text})"
        flag = f"niveau conditionnel ({primary}) : {cond_text}"
        return formatted, flag
    if has_compound:
        return raw_level, f"niveau dépendant du contexte : {raw_level}"
    return raw_level, None


_SOURCE_PRIORITY = {
    "S_ANPP_RCP": 0,
    "S_MIPH_NOMENCLATURE": 1,
    "S_DZ_NOMENCLATURE": 2,
    "S_ANSM_THESAURUS": 3,
    "S_EMA": 4,
    "S_PHARMNET": 5,
    "S_DWA": 6,
}


def _authority_key(ev: Evidence) -> tuple[int, int]:
    return (ev.authority_rank, _SOURCE_PRIORITY.get(ev.source_id, 99))


def _detect_registry_conflicts(kept: list[Evidence]) -> tuple[list[dict], list[tuple[str, str]]]:
    """Compare les fiches de registres d'une même DCI présentes dans les preuves."""
    by_dci: dict[str, list[Evidence]] = {}
    for ev in kept:
        prefix = ev.chunk_id.split(":", 1)[0]
        if prefix not in REGISTRY_PREFIXES:
            continue
        dci = norm(ev.metadata.get("dci") or ev.metadata.get("inn") or "")
        if dci:
            by_dci.setdefault(dci, []).append(ev)

    conflicts: list[dict] = []
    flagged: list[tuple[str, str]] = []
    for dci, group in by_dci.items():
        if len(group) < 2:
            continue
        ordered = sorted(group, key=_authority_key)
        ref = ordered[0]
        ref_brands = {norm(b): b for b in ref.metadata.get("marques", []) if b}
        ref_doses = {norm(d): d for d in ref.metadata.get("dosages", []) if d}
        for other in ordered[1:]:
            other_brands = {norm(b): b for b in other.metadata.get("marques", []) if b}
            only_other_brands = sorted(v for k, v in other_brands.items() if k not in ref_brands)
            only_ref_brands = sorted(v for k, v in ref_brands.items() if k not in other_brands)
            if only_other_brands and ref_brands:
                summary = (
                    f"{other.source_id} (rang {other.authority_rank}) liste "
                    f"{len(only_other_brands)} marque(s) absente(s) de "
                    f"{ref.source_id} (rang {ref.authority_rank}) : "
                    f"{', '.join(only_other_brands[:5])}"
                )
                conflicts.append({
                    "dci": dci.upper(),
                    "field": "marques",
                    "higher_source": ref.source_id,
                    "lower_source": other.source_id,
                    "only_in_lower": only_other_brands,
                    "only_in_higher": only_ref_brands,
                    "summary": summary,
                })
                flagged.append((other.chunk_id, f"désaccord entre sources : {summary}"))

            other_doses = {norm(d): d for d in other.metadata.get("dosages", []) if d}
            only_other_doses = sorted(v for k, v in other_doses.items() if k not in ref_doses)
            if only_other_doses and ref_doses:
                summary = (
                    f"{other.source_id} (rang {other.authority_rank}) liste "
                    f"des dosages absents de {ref.source_id} (rang {ref.authority_rank}) : "
                    f"{', '.join(only_other_doses[:5])}"
                )
                conflicts.append({
                    "dci": dci.upper(),
                    "field": "dosages",
                    "higher_source": ref.source_id,
                    "lower_source": other.source_id,
                    "only_in_lower": only_other_doses,
                    "summary": summary,
                })
                flagged.append((other.chunk_id, f"désaccord de dosages : {summary}"))
    return conflicts, flagged


def _check_extra_refusal(analysis) -> str | None:
    """Filet de sécurité si une demande de prescription/conseil échappe à L2."""
    raw = norm(getattr(analysis, "raw", "") or "")
    if not raw:
        return None
    for pat in _EXTRA_REFUSAL_PATTERNS:
        if pat.search(raw):
            return REFUSAL
    return None


def apply_rules(evidence: list[Evidence], analysis) -> RuleReport:
    """Applique la hiérarchie des sources, la gravité et les garde-fous cliniques."""
    refusal = _check_extra_refusal(analysis)
    if refusal:
        return RuleReport([], [], None, refusal=refusal)

    intent = getattr(analysis, "intent", None)
    # 1. Interaction : les registres (nomenclatures, Pharm'Net, DWA) n'en disent rien.
    if intent in INTERACTION_INTENTS:
        evidence = [e for e in evidence if e.chunk_id.split(":", 1)[0] not in REGISTRY_PREFIXES]

    # 2. Règle d'or : l'autorité la plus haute d'abord (rang 1 = ANPP).
    kept = sorted(evidence, key=_authority_key)

    # 3. Niveau le plus grave (avec condition de dose si présente), jamais d'une classe voisine.
    direct_candidates = [e for e in kept if e.metadata.get("niveau") and not _indirect(e)]
    reasons_by_id: dict[str, list[str]] = {}

    def add_flag(chunk_id: str, reason: str) -> None:
        bucket = reasons_by_id.setdefault(chunk_id, [])
        if reason not in bucket:
            bucket.append(reason)

    formatted_levels: list[str] = []
    for e in direct_candidates:
        lvl, cond_flag = _format_level(e)
        if lvl:
            formatted_levels.append(lvl)
        if cond_flag:
            add_flag(e.chunk_id, cond_flag)
    max_level = min(formatted_levels, key=severity) if formatted_levels else None

    # 4. Sources faibles (rang >= 4) et preuves indirectes : gardées, mais signalées.
    for e in kept:
        if e.authority_rank >= 4:
            add_flag(e.chunk_id, "source non officielle (rang 4) : à recouper")
        if _indirect(e):
            add_flag(e.chunk_id, "preuve indirecte : interaction de classe voisine")
        if _topical(e):
            add_flag(e.chunk_id, "RCP d'une forme topique : ne pas transposer à la forme orale")

    # 5. Désaccords entre registres sur une même DCI (ex. MIPH vs export DZ / Pharm'Net).
    conflicts, conflict_flags = _detect_registry_conflicts(kept)
    for cid, reason in conflict_flags:
        add_flag(cid, reason)

    flagged = [(cid, " ; ".join(reasons)) for cid, reasons in reasons_by_id.items()]

    # 6. Absence != absence de risque : rappel explicite si aucune interaction directe.
    absence_notes: list[str] = []
    if intent in INTERACTION_INTENTS:
        has_interaction_source = any(
            e.source_id == "S_ANSM_THESAURUS"
            or (e.source_id == "S_ANPP_RCP" and e.metadata.get("section") == "4.5")
            for e in kept
        )
        levels_present = [e for e in kept if e.metadata.get("niveau")]
        if not kept or not has_interaction_source:
            absence_notes.append(
                "Aucune donnée d'interaction trouvée dans les sources consultées : "
                "l'absence d'entrée ne signifie jamais que l'association est sans risque."
            )
        elif not direct_candidates and levels_present and all(_indirect(e) for e in levels_present):
            absence_notes.append(
                "Seules des interactions de classes voisines sont disponibles : "
                "l'absence d'entrée directe ne signifie pas absence de risque."
            )
    elif not kept:
        absence_notes.append("Aucun passage pertinent trouvé dans les sources disponibles.")

    return RuleReport(
        kept=kept,
        flagged=flagged,
        max_level=max_level,
        absence_notes=absence_notes,
        conflicts=conflicts,
        refusal=None,
    )


@lru_cache(maxsize=1)
def _sources() -> dict:
    if not SOURCES_YAML.exists():
        return {}
    return yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8")) or {}


def source_info(source_id: str, metadata: dict | None = None) -> dict:
    """Retourne les métadonnées de la source ; la date propre au passage (RCP ANPP) prime."""
    info = dict(_sources().get(source_id) or KNOWN_SOURCES.get(source_id, {}))
    own = ((metadata or {}).get("collected_at") or "")[:10]
    info["collected_at"] = own or str(info.get("collected_at") or UNKNOWN)
    info["edition"] = str(info.get("edition") or UNKNOWN)
    return info


assert [severity(x) for x in LEVELS] == [0, 1, 2, 3]
