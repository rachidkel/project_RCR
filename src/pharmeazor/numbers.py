"""W4 : contrôle déterministe des chiffres et extraction dosage / forme.

Principe : le modèle rédige, les règles décident. Toute quantité écrite dans la réponse
(``500 mg``, ``3 g/j``, ``≥ 1 g``, ``2 heures``...) doit figurer dans un passage cité ;
sinon elle est bloquée et ``answer()`` la remplace par « [chiffre bloqué] ».

Exemple d'utilisation ::

    from pharmeazor.numbers import check_numbers, extract_dosage_form

    passage = "PARACETAMOL 500MG COMPRIME. Ne pas dépasser 3 g par jour, espacer de 4 heures."
    check_numbers("Jusqu'à 4 g/j.", [passage]).blocked[0].raw      # '4 g/j'
    check_numbers("Dosage : 500 mg [1].", [passage]).ok            # True
    extract_dosage_form("amoxicilline 500 mg comprimé pelliculé")
    # {'dosage': '500MG', 'forme': 'COMPRIME PELLICULE'}

Le nom du module masque la bibliothèque standard ``numbers`` seulement si le dossier
``src/pharmeazor`` lui-même est dans ``sys.path`` ; ce n'est jamais le cas (import relatif
``from pharmeazor import numbers`` ou ``from . import numbers``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from pharmeazor.answer import strip_references
from pharmeazor.textnorm import norm

# ------------------------------------------------------------------ unités reconnues
# Ordre important : les unités les plus longues d'abord (mg avant m, heures avant h...).
_UNIT_WORDS = (
    r"mg|µg|μg|mcg|ug|kg|g|ml|mL|l|UI|mmol|mEq|%|"
    r"heures?|h|minutes?|min|jours?|j|semaines?|mois|ans?|"
    r"comprimés?|comprimes?|gélules?|gelules?|gouttes?|sachets?|ampoules?|"
    r"suppositoires?|prises?|fois|cp"
)
_PER_WORDS = r"jour|j|kg|heure|h|ml|prise|semaine|mois|24\s*h"

_NUM = r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"

_QUANTITY = re.compile(
    r"(?<![\w,.])(?<![A-Za-zÀ-ÿ]-)"                       # pas dans CYP3A4, B12, bêta-1...
    r"(?P<op>(?:[<>≤≥]=?|=>|=<)\s*)?"
    rf"(?P<value>{_NUM})"
    rf"(?:\s*(?P<unit>(?:{_UNIT_WORDS}))(?![\w])"
    rf"(?:(?:\s*/\s*(?P<per>(?:{_PER_WORDS}))(?![\w]))"
    rf"|(?:\s+par\s+(?P<par>(?:{_PER_WORDS}))(?![\w])))?)?"
    r"(?![\w])(?![.,]\d)",
    re.IGNORECASE)

# Ce qui ressemble à un chiffre mais n'est pas une quantité médicale.
_NOT_QUANTITY = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),                               # 2026-11-21
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"),                         # 21/11/2026
    re.compile(r"(?:rubriques?|sections?|chapitres?|points?|§|n°|no\.?)\s*\d+(?:\.\d+)*",
               re.IGNORECASE),                                          # rubrique 4.2
    re.compile(r"(?m)^\s*\d+[.)]\s"),                                   # « 1. » liste numérotée
]

_CANON_UNIT = {
    "µg": "µg", "μg": "µg", "mcg": "µg", "ug": "µg",
    "heure": "h", "heures": "h", "h": "h",
    "minute": "min", "minutes": "min", "min": "min",
    "jour": "j", "jours": "j", "j": "j",
    "semaine": "semaine", "semaines": "semaine", "mois": "mois", "an": "an", "ans": "an",
    "comprimé": "comprimé", "comprimés": "comprimé", "comprime": "comprimé",
    "comprimes": "comprimé", "cp": "comprimé",
    "gélule": "gélule", "gélules": "gélule", "gelule": "gélule", "gelules": "gélule",
    "goutte": "goutte", "gouttes": "goutte", "sachet": "sachet", "sachets": "sachet",
    "ampoule": "ampoule", "ampoules": "ampoule", "suppositoire": "suppositoire",
    "suppositoires": "suppositoire", "prise": "prise", "prises": "prise", "ml": "ml",
}


@dataclass
class Quantity:
    raw: str            # tel qu'écrit dans le texte : c'est ce que answer.py masque
    value: float
    unit: str           # unité telle qu'écrite, « par jour » compris (``mg/j``, ``g/jour``)
    start: int
    end: int
    full: str = ""      # raw + « par jour » éventuel, pour la comparaison mot pour mot

    def __post_init__(self):
        self.full = self.full or self.raw

    @property
    def key(self) -> tuple[float, str]:
        """Forme canonique comparable : (valeur, unité), sans casse ni espaces."""
        return (self.value, _canon_unit(self.unit))


@dataclass
class NumberCheck:
    ok: bool
    blocked: list[Quantity] = field(default_factory=list)


# ------------------------------------------------------------------ extraction
def _canon_unit(unit: str) -> str:
    """``mg`` / ``MG`` -> ``mg`` ; ``g par jour`` / ``g/j`` -> ``g/j`` ; ``heures`` -> ``h``."""
    unit = re.sub(r"\s+", " ", (unit or "").strip().lower())
    unit = re.sub(r"\s*/\s*|\s+par\s+", "/", unit)
    base, _, per = unit.partition("/")
    base = _CANON_UNIT.get(base, base)
    per = re.sub(r"\s+", "", per)
    per = {"24h": "j", "jour": "j", "heure": "h"}.get(per, per)
    return f"{base}/{per}" if per else base


def _to_float(text: str) -> float:
    return float(re.sub(r"[ \u00a0\u202f]", "", text).replace(",", "."))


def _blank_non_quantities(text: str) -> str:
    """Remplace dates, numéros de rubrique et puces par des espaces de même longueur
    (les positions restent valables)."""
    for pat in _NOT_QUANTITY:
        text = pat.sub(lambda m: " " * len(m.group(0)), text)
    return text


def extract_quantities(text: str) -> list[Quantity]:
    """Toutes les quantités du texte : nombre seul ou nombre + unité (+ « par jour », « /kg »).

    ``raw`` est le texte exact trouvé, opérateur compris (``≥ 1 g``, ``3 g/j``) ; il est
    ensuite masqué tel quel dans la réponse. « 3 g par jour » donne ``raw = "3 g"`` mais
    ``unit = "g/jour"`` : on ne masque que la quantité, la comparaison tient compte du « par jour ». Les années (1900-2100) isolées, les dates,
    les numéros de rubrique (``rubrique 4.2``) et les puces ``1.`` ne sont pas des quantités.
    """
    text = text or ""
    cleaned = _blank_non_quantities(text)
    out: list[Quantity] = []
    for m in _QUANTITY.finditer(cleaned):
        unit = (m.group("unit") or "")
        per = m.group("per") or m.group("par")
        if per:
            unit = f"{unit}/{per}"
        value = _to_float(m.group("value"))
        if not unit and not m.group("op") and 1900 <= value <= 2100 and float(value).is_integer():
            continue                                     # année isolée (édition, date)
        # « 3 g par jour » : seule la quantité (« 3 g ») est masquée, « par jour » reste lisible.
        end = m.end("unit") if m.group("par") else m.end()
        out.append(Quantity(text[m.start():end].strip(), value, unit, m.start(), end,
                            text[m.start():m.end()].strip()))
    return out


# ------------------------------------------------------------------ contrôle
def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower().replace(",", ".")


def check_numbers(answer_text: str, cited_passages: list[str]) -> NumberCheck:
    """Chaque quantité de la réponse doit figurer dans un passage cité, sinon elle est bloquée.

    Une quantité est acceptée si, dans les passages :
      1. elle apparaît mot pour mot, à la casse, aux espaces et à la virgule/point décimal
         près (``500 mg`` = ``500MG``, ``0,5 g`` = ``0.5 g``) ; ou
      2. une quantité de même valeur et de même unité canonique y figure
         (``3 g/j`` = ``3 g par jour``, ``4 heures`` = ``4 h``) ; ou
      3. c'est un nombre sans unité dont la valeur figure quelque part dans les passages.

    Une conversion (``0,5 g`` pour ``500MG``) reste bloquée : le modèle ne doit pas calculer.
    Limite connue : le sens d'un opérateur (``≥`` contre ``≤``) n'est pas vérifié.
    ``cited_passages`` : texte complet des passages cités, pas seulement les 300 premiers
    caractères. Les renvois ``[1]``, ``passages 3 et 4`` ne sont pas des chiffres médicaux.
    """
    passages = list(cited_passages or [])
    haystack = _squash(" ".join(passages))
    passage_quantities = [q for p in passages for q in extract_quantities(p)]
    keys = {q.key for q in passage_quantities}
    values = {q.value for q in passage_quantities}

    blocked: list[Quantity] = []
    seen: set[str] = set()
    for q in extract_quantities(strip_references(answer_text)):
        if q.raw in seen:
            continue
        verbatim = _squash(q.full) in haystack
        if q.unit:
            accepted = verbatim or q.key in keys
        else:
            accepted = verbatim or q.value in values
        if not accepted:
            seen.add(q.raw)
            blocked.append(q)
    return NumberCheck(not blocked, blocked)


# ------------------------------------------------------------------ dosage et forme
_DOSAGE = re.compile(
    rf"(?<![\w,.])(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>mg|µg|μg|mcg|ug|g|ml|UI|%)"
    rf"(?:\s*/\s*(?P<per_value>\d+(?:[.,]\d+)?)?\s*(?P<per>ml|kg|l|g|dose|flacon)(?![\w]))?"
    r"(?![\w])",
    re.IGNORECASE)

# Ordre : expressions longues avant les courtes. Valeurs = libellés de la colonne FORME
# de data/processed/nomenclature/nomenclature_active.csv.
_FORMES = [
    ("comprime pellicule secable", "COMPRIME PELLICULE SECABLE"),
    ("comprime pellicule a liberation prolongee", "COMPRIME PELLICULE A LIBERATION PROLONGEE"),
    ("comprime a liberation prolongee", "COMPRIME A LIBERATION PROLONGEE"),
    ("comprime orodispersible", "COMPRIME ORODISPERSIBLE"),
    ("comprime effervescent", "COMPRIME EFFERVESSANT"),
    ("comprime dispersible", "COMPRIME DISPERSIBLE"),
    ("comprime a croquer", "COMPRIME A CROQUER"),
    ("comprime a sucer", "COMPRIME A SUCER"),
    ("comprime pellicule", "COMPRIME PELLICULE"),
    ("comprime secable", "COMPRIME SECABLE"),
    ("comprime enrobe", "COMPRIME ENROBE"),
    ("comprime", "COMPRIME"),
    ("gelule", "GELULE"),
    ("capsule molle", "CAPSULE MOLLE"),
    ("solution buvable en gouttes", "SOLUTION BUVABLE EN GOUTTES"),
    ("gouttes buvables", "SOLUTION BUVABLE EN GOUTTES"),
    ("solution buvable", "SOLUTION BUVABLE"),
    ("suspension buvable", "SUSPENSION BUVABLE"),
    ("solution injectable", "SOLUTION INJECTABLE"),
    ("collyre", "COLLYRE EN SOLUTION"),
    ("sirop", "SIROP"),
    ("suppositoire", "SUPPOSITOIRE"),
    ("creme", "CREME DERMIQUE"),
    ("pommade", "POMMADE DERMIQUE"),
    ("gel", "GEL DERMIQUE"),
    ("sachet", "POUDRE POUR SOLUTION BUVABLE EN SACHET DOSE"),
    ("ovule", "OVULE"),
]
_FORME_PLURALS = re.compile(r"\b(comprimes|gelules|sirops|suppositoires|collyres|sachets|"
                            r"ovules|cremes|pommades|gels|capsules)\b")


def extract_dosage_form(question: str) -> dict:
    """Dosage et forme demandés dans une question, au format des registres.

    ``"amoxicilline 500 mg comprimé pelliculé"`` -> ``{"dosage": "500MG",
    "forme": "COMPRIME PELLICULE"}``. Dosage : valeur (virgule décimale conservée) + unité
    en majuscules, sans espace (``5MG/5ML``, ``1G``, ``0,5MG/ML``) ; µg s'écrit ``UG``.
    Forme : libellé de la colonne ``FORME`` de la nomenclature. Clé absente si rien n'est
    trouvé ; ``{}`` si la question ne contient ni dosage ni forme. Le premier dosage de la
    question est retenu ; ``enrich.py`` n'est pas modifié (empreinte H01-H10).
    """
    out: dict = {}
    m = _DOSAGE.search(question or "")
    if m:
        unit = m.group("unit").upper().replace("µ", "U").replace("μ", "U").replace("MCG", "UG")
        dosage = f"{m.group('value')}{unit}"
        if m.group("per"):
            dosage += f"/{m.group('per_value') or ''}{m.group('per').upper()}"
        out["dosage"] = dosage
    qn = _FORME_PLURALS.sub(lambda x: x.group(0).rstrip("s")
                            if x.group(0) != "capsules" else "capsule", norm(question or ""))
    for needle, label in _FORMES:
        if re.search(rf"\b{re.escape(needle)}\b", qn):
            out["forme"] = label
            break
    return out
