"""Vérification phrase par phrase des réponses (semaine 5).

Trois étages :
1. des règles sûres, sans appel au modèle (phrase sans citation, niveau absent des passages cités) ;
2. un juge : le même modèle, un seul appel par réponse, qui dit pour chaque phrase restante si
   les passages qu'elle cite la soutiennent ;
3. une relecture humaine (hors code) qui sert de référence pour mesurer le juge.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pharmeazor.textnorm import norm

LEVELS = ["contre-indication", "association déconseillée", "précaution d'emploi",
          "à prendre en compte"]

_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ«(\[])")
_CITE = re.compile(r"\[(\d+(?:\s*[-–,;]\s*\d+)*)\]")
_INDIRECT_FLAG = re.compile(r"\[(\d+)\] preuve indirecte")
MIN_WORDS = 3

JUDGE_SYSTEM = (
    "Tu vérifies une réponse phrase par phrase. Pour chaque phrase, dis si elle est ÉTAYÉE par "
    "les passages qu'elle cite : tout ce qu'elle affirme doit pouvoir se lire dans ces passages, "
    "sans généralisation ni ajout. Chaque passage commence par une étiquette (source, rang, produit) : "
    "attribuer l'information à la source de l'étiquette est étayé. Une phrase qui dit qu'une "
    "information est absente des passages est étayée si c'est vrai. Un niveau d'interaction lu dans une PREUVE INDIRECTE (classe voisine) "
    "et présenté comme le niveau de l'association demandée n'est pas étayé ; de même, une phrase "
    "qui applique au médicament ou au patient de la question ce qu'une PREUVE INDIRECTE dit d'une "
    "autre classe, sans dire que c'est une classe voisine, n'est pas étayée. "
    "Réponds uniquement en JSON : "
    "{\"phrases\": [{\"i\": 1, \"etayee\": true, \"passage\": 2, \"raison\": \"...\"}]}.")


@dataclass
class SentenceCheck:
    text: str
    cited: list[int]
    supported: bool | None            # True / False / None = pas encore tranché
    method: str = "rule"              # "rule" | "judge" | "human"
    reason: str = ""
    hint: str = ""                    # indice transmis au juge


@dataclass
class Verification:
    sentences: list[SentenceCheck] = field(default_factory=list)
    calls: int = 0

    @property
    def rate(self) -> float | None:
        """Part des phrases étayées parmi celles qui ont été tranchées."""
        judged = [s for s in self.sentences if s.supported is not None]
        return sum(s.supported for s in judged) / len(judged) if judged else None

    @property
    def removed(self) -> list[str]:
        return [s.text for s in self.sentences if s.supported is False]


# ------------------------------------------------------------------ découpage
def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(text or "") if s.strip()]


def cited_numbers(sentence: str) -> list[int]:
    """[1] -> [1] ; [1]-[3] et [1-3] -> [1, 2, 3] ; [2, 4] -> [2, 4]."""
    text = re.sub(r"\]\s*[-–]\s*\[", "-", sentence or "")
    out: list[int] = []
    for group in _CITE.findall(text):
        for part in re.split(r"\s*[,;]\s*", group):
            if re.search(r"[-–]", part):
                a, b = (int(x) for x in re.split(r"\s*[-–]\s*", part))
                out += [n for n in range(a, b + 1) if n not in out]
            elif int(part) not in out:
                out.append(int(part))
    return out


def indirect_numbers(flags: list[str]) -> set[int]:
    """Passages marqués « preuve indirecte » par les règles (flags « [n] preuve indirecte… »)."""
    return {int(m.group(1)) for f in flags for m in [_INDIRECT_FLAG.match(f or "")] if m}


# ------------------------------------------------------------------ règles sûres
def rule_check(text: str, cited: list[int], passages: dict[int, str],
               indirect: set[int] = frozenset()) -> SentenceCheck:
    """Tranche seulement ce qui est sûr ; le reste (None) va au juge."""
    cited = [n for n in cited if n in passages]
    words = [w for w in norm(_CITE.sub(" ", text)).split() if len(w) > 2]
    if len(words) < MIN_WORDS:
        return SentenceCheck(text, cited, None, "rule", "trop courte pour être vérifiée")
    if not cited:
        return SentenceCheck(text, cited, False, "rule", "aucun passage cité")
    said = [lv for lv in LEVELS if norm(lv) in norm(text)]
    for level in said:
        holders = [n for n in cited if norm(level) in norm(passages[n])]
        if not holders:
            return SentenceCheck(text, cited, False, "rule",
                                 f"niveau « {level} » absent des passages cités")
        if all(n in indirect for n in holders):
            return SentenceCheck(text, cited, None, "rule", "",
                                 hint=f"le niveau « {level} » ne figure que dans une preuve indirecte")
    return SentenceCheck(text, cited, None, "rule")


# ------------------------------------------------------------------ juge
def judge_messages(checks: list[SentenceCheck], passages: dict[int, str],
                   indirect: set[int] = frozenset()) -> list[dict]:
    used = sorted({n for c in checks for n in c.cited})
    blocks = [f"[{n}]{' PREUVE INDIRECTE' if n in indirect else ''}\n{passages[n]}" for n in used]
    lines = []
    for i, c in enumerate(checks, 1):
        line = f"{i}. {_CITE.sub('', c.text).strip()} (cite : {', '.join(map(str, c.cited))})"
        if c.hint:
            line += f" — attention : {c.hint}"
        lines.append(line)
    return [{"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": "Passages :\n\n" + "\n\n".join(blocks)
             + "\n\nPhrases :\n" + "\n".join(lines)}]


def apply_judgement(text: str, checks: list[SentenceCheck]) -> int:
    """Reporte les verdicts du juge sur les phrases ; renvoie le nombre de phrases tranchées."""
    try:
        start, end = text.index("{"), text.rindex("}") + 1
        verdicts = {int(v["i"]): v for v in json.loads(text[start:end]).get("phrases", [])}
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return 0
    done = 0
    for i, c in enumerate(checks, 1):
        v = verdicts.get(i)
        if v is None or not isinstance(v.get("etayee"), bool):
            continue
        c.supported, c.method = v["etayee"], "judge"
        c.reason = str(v.get("raison", "")).strip()
        done += 1
    return done


def verify(sentences: list[tuple[str, list[int]]], passages: dict[int, str],
           indirect: set[int] = frozenset(), llm=None, max_tokens: int = 1500,
           reasoning_effort: str | None = "low") -> Verification:
    """sentences = [(texte, numéros cités)]. Sans llm, seules les règles sûres tranchent."""
    checks = [rule_check(t, c, passages, indirect) for t, c in sentences]
    result = Verification(checks)
    todo = [c for c in checks if c.supported is None and c.cited]
    if llm is None or not todo:
        return result
    from pharmeazor.llm import CacheMiss, LLMError
    messages = judge_messages(todo, passages, indirect)
    try:
        try:
            res = llm.complete(messages, purpose="verify", max_tokens=max_tokens, json_mode=True,
                               reasoning_effort=reasoning_effort)
        except CacheMiss:
            raise
        except LLMError as err:                 # le mode JSON est parfois refusé (400)
            if "400" not in str(err):
                raise
            res = llm.complete(messages, purpose="verify", max_tokens=max_tokens,
                               reasoning_effort=reasoning_effort)
    except CacheMiss:
        raise                                   # hors ligne : l'évaluation doit le compter
    except LLMError as err:
        for c in todo:
            c.reason = f"juge indisponible : {err.__class__.__name__}"
        return result
    result.calls = 0 if res.cached else 1
    if not apply_judgement(res.text, todo):
        for c in todo:
            c.reason = "verdict du juge illisible"
    return result
