"""Démonstration intégrée Semaine 5 (W6) — 100 % hors ligne, sans clé.

1. Un refus hors périmètre (0 appel).
2. Une phrase retirée par le contrôleur (règle : aucun passage cité).
3. Un désaccord avec les deux valeurs datées.
4. Un appel d'outil (lookup_interaction).
5. La trace de Q3 (amlodipine + ibuprofène), depuis le cache.
6. Les appels par usage (call_stats).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pharmeazor import answer as A
from pharmeazor.conflicts import field_conflicts
from pharmeazor.llm import CacheMiss, LLMClient, LLMResult
from pharmeazor.retrieval import Retriever
from pharmeazor.trace import build_trace


class _DemoLLM:
    """Double déterministe : une réponse JSON, éventuellement un tour d'outil."""

    def __init__(self, payload: dict, tool_calls=None):
        self._payload = payload
        self._tool_calls = tool_calls
        self._n = 0

    def complete(self, messages, *, purpose: str, **kwargs) -> LLMResult:
        self._n += 1
        if self._tool_calls and self._n == 1:
            return LLMResult("", True, 0, 0, False, self._tool_calls)
        text = json.dumps(self._payload, ensure_ascii=False)
        if purpose == "verify":
            text = json.dumps({
                "phrases": [{"i": 1, "etayee": True, "passage": 1, "raison": "présent dans le passage"}]
            }, ensure_ascii=False)
        return LLMResult(text, True, 0, 0, False)

    def call_stats(self) -> dict:
        return {"api_calls_total": 0, "this_session": {"calls": 0, "cached": self._n}}


def _banner(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def main() -> None:
    retriever = Retriever(load_dense=False)

    _banner("1. REFUS (hors périmètre, 0 appel)")
    refusal = A.answer(
        "Quel médicament prendre pour mes douleurs dentaires ?",
        retriever=retriever, llm=_DemoLLM({}), method="bm25")
    print(f"status={refusal.status}")
    print(refusal.short[:200])

    _banner("2. PHRASE RETIRÉE PAR LE CONTRÔLEUR")
    payload = {
        "peut_conclure": True,
        "reponse_courte": [{"texte": "Précaution d'emploi entre AINS et IEC.", "citations": [1]}],
        "explication": [{"texte": "Cette phrase n'est soutenue par aucun passage.", "citations": []}],
        "confiance": "élevée", "limites": [],
    }
    removed = A.answer(
        "Peut-on associer l'ibuprofène et le ramipril ?",
        retriever=retriever, llm=_DemoLLM(payload), method="bm25")
    print(f"status={removed.status} | confiance={removed.confidence}")
    print(f"phrases retirées : {removed.verification.get('removed')}")
    for flag in removed.flags:
        if "retirée" in flag:
            print(f"  - {flag}")

    _banner("3. DÉSACCORD (les deux valeurs, avec dates)")
    rows = [row for row in field_conflicts() if row.true_disagreement]
    example = next((row for row in rows if row.field == "statut"), rows[0] if rows else None)
    if example is None:
        print("Aucun désaccord automatique dans les registres.")
    else:
        print(f"produit={example.product} | champ={example.field}")
        print(example.display())

    _banner("4. APPEL D'OUTIL (lookup_interaction)")
    tools_ans = A.answer(
        "Peut-on associer la fluoxétine et le tramadol ?",
        retriever=retriever, llm=_DemoLLM({
            "peut_conclure": True,
            "reponse_courte": [{"texte": "Association déconseillée.", "citations": [1]}],
            "explication": [{"texte": "Le Thésaurus documente cette association.", "citations": [1]}],
            "confiance": "élevée", "limites": [],
        }, tool_calls=[{
            "id": "call_demo", "type": "function",
            "function": {"name": "lookup_interaction",
                         "arguments": json.dumps({"dci_a": "fluoxétine", "dci_b": "tramadol"})},
        }]),
        method="bm25", use_tools=True)
    print(f"status={tools_ans.status} | route={tools_ans.trace.get('route')}")
    for call in tools_ans.trace.get("tools") or []:
        print(f"  outil={call.get('name')} args={call.get('args')}")
    print(f"short={tools_ans.short[:180]}")

    _banner("5. TRACE Q3 (amlodipine + ibuprofène), cache hors ligne")
    llm = LLMClient(offline=True)
    question = (
        "Pour un patient hypertendu âgé qui prend déjà de l'Amlodipine, est-il possible de lui "
        "associer de l'Ibuprofène pour traiter des douleurs articulaires ? Quel est le niveau "
        "d'interaction documenté, quelles sont les précautions ou contre-indications spécifiques, "
        "quelle est la posologie maximale recommandée, et que disent les sources officielles à ce sujet ?"
    )
    try:
        q3 = A.answer(question, retriever=retriever, llm=llm, method="bm25")
        tr = build_trace(q3, llm=llm, retriever=retriever)
        print(f"status={q3.status} | route={tr.get('route')}")
        print(f"chaîne : {[step.get('name') for step in tr.get('chain') or []]}")
        print(f"passages : {len(tr.get('passages') or [])} | conflits : {len(tr.get('conflicts') or [])}")
        print(f"vérification : rate={ (tr.get('verification') or {}).get('rate') } "
              f"retirées={len((tr.get('verification') or {}).get('removed') or [])}")
        print(f"llm : {tr.get('llm')}")
        print("\n" + A.render(q3))
    except CacheMiss:
        print("cache_miss : Q3 n'est pas dans le cache de cette machine. "
              "Relancer après le remplissage (scripts/26_eval_answers.py --online).")
        sys.exit(1)

    _banner("6. APPELS PAR USAGE (call_stats)")
    stats = llm.call_stats()
    print(f"total API (cache committed) : {stats['api_calls_total']}")
    print(f"par usage : {stats.get('by_purpose')}")
    print(f"session (cette démo) : {stats.get('this_session')}")


if __name__ == "__main__":
    main()
