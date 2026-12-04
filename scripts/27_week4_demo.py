"""Démonstration intégrée Semaine 4 (W6) — 100 % hors ligne.

Vérifie les deux objectifs de la Semaine 4 :
1. Règles explicites combinées au raisonnement du LLM (autorité, sévérité,
   RCP topique, contrôle verbatim des chiffres, refus hors périmètre).
2. Chaînes multi-étapes sur le graphe (W2) : Q3 mission, ordonnance à 4
   médicaments et interaction directe.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pharmeazor import answer as A
from pharmeazor.chains import run_chain
from pharmeazor.llm import LLMResult
from pharmeazor.numbers import check_numbers
from pharmeazor.query import analyze_query
from pharmeazor.retrieval import Retriever
from pharmeazor.rules import apply_rules, source_info


class _DemoLLM:
    """Double déterministe sans appel réseau pour démontrer les garde-fous."""

    def __init__(self, payload: dict):
        self._payload = payload

    def complete(self, messages, *, purpose: str, **kwargs) -> LLMResult:
        return LLMResult(
            text=json.dumps(self._payload, ensure_ascii=False),
            cached=True,
            tokens_in=0,
            tokens_out=0,
            truncated=False,
        )

    def call_stats(self) -> dict:
        return {"api_calls_total": 0, "this_session": {"calls": 0, "cached": 1}}


def main() -> None:
    retriever = Retriever(load_dense=False)

    print("=" * 78)
    print("1. CHAÎNES MULTI-ÉTAPES SUR LE GRAPHE (W2)")
    print("=" * 78)
    for label, q in [
        ("Mission Q3 (Amlodipine + Ibuprofène)", "Peut-on associer l'Amlodipine et l'Ibuprofène ?"),
        ("Ordonnance fictive (4 médicaments)", "Vérifier cette ordonnance : ramipril, hydrochlorothiazide, ibuprofène et amoxicilline + acide clavulanique"),
        ("Interaction directe (Fluoxétine + Tramadol)", "Peut-on associer la fluoxétine et le tramadol ?"),
    ]:
        analysis = analyze_query(q)
        chain = run_chain(q, analysis, retriever, None)
        print(f"\n[{label}]")
        print(f"  out_of_scope={analysis.out_of_scope} | étapes={[s.name for s in chain.steps]}")
        print(f"  max_level={chain.max_level} | absences={len(chain.absences)} | preuves={len(chain.evidence)}")
        report = apply_rules(chain.evidence, analysis)
        print(f"  règles W3 -> max_level={report.max_level} | alertes={len(report.flagged)}")
        for _, reason in report.flagged[:2]:
            print(f"    - alerte : {reason}")

    print("\n" + "=" * 78)
    print("2. RÈGLES EXPLICITES + CONTRÔLE DES CHIFFRES + REFUS (W1 + W3 + W4)")
    print("=" * 78)

    # Refus hors périmètre (0 appel LLM)
    refusal = A.answer("Quel médicament prendre pour mes douleurs dentaires ?", retriever=retriever, llm=_DemoLLM({}), method="bm25")
    print(f"\n[Refus hors périmètre] status={refusal.status} | short={refusal.short[:90]}...")

    # Chiffre inventé bloqué par W4 check_numbers
    passage = "PARACETAMOL 500MG COMPRIME. Ne pas dépasser 3 g par jour, espacer de 4 heures."
    chk_bad = check_numbers("Prendre 500 mg sans dépasser 4 g/j [1].", [passage])
    chk_ok = check_numbers("Prendre 500 mg sans dépasser 3 g par jour, espacer de 4 heures [1].", [passage])
    print(f"\n[Contrôle des chiffres W4]")
    print(f"  Réponse fidèle  -> ok={chk_ok.ok}, bloqués={[q.raw for q in chk_ok.blocked]}")
    print(f"  Chiffre inventé -> ok={chk_bad.ok}, bloqués={[q.raw for q in chk_bad.blocked]}")

    # Date de source via config/sources.yaml (W3)
    print(f"\n[Métadonnées de sources W3]")
    for sid in ("S_ANPP_RCP", "S_ANSM_THESAURUS", "S_PHARMNET"):
        info = source_info(sid)
        print(f"  {sid}: édition={info['edition']} | collecte={info['collected_at']}")


if __name__ == "__main__":
    main()
