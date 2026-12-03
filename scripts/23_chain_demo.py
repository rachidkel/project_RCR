

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pharmeazor.chains import run_chain  # noqa: E402
from pharmeazor.enrich import corpus_from_disk, load_default_graph  # noqa: E402
from pharmeazor.query import analyze_query  # noqa: E402

MISSION_QUESTION = (
    "Pour un patient hypertendu âgé qui prend déjà de l'Amlodipine, est-il possible "
    "de lui associer de l'Ibuprofène pour traiter des douleurs articulaires ? "
    "Quel est le niveau d'interaction documenté, quelles sont les précautions ou "
    "contre-indications spécifiques, quelle est la posologie maximale recommandée, "
    "et que disent les sources officielles à ce sujet ?"
)

POLY_QUESTION = (
    "Un patient fictif prend du ramipril, de l'hydrochlorothiazide, de l'ibuprofène "
    "et de l'amoxicilline + acide clavulanique. Quelles interactions faut-il vérifier ?"
)


class LocalCorpus:
  

    def __init__(self) -> None:
        self.records = corpus_from_disk()
        self.by_id = {record["chunk_id"]: record for record in self.records}


def load_retriever():
   

    index_ids = ROOT / "db" / "index" / "bm25_chunk_ids.json"
    if not index_ids.exists():
        print("[info] index BM25 non construit : lecture directe du corpus.")
        return LocalCorpus()
    try:
        from pharmeazor.retrieval import Retriever

        return Retriever(load_dense=False)
    except Exception as exc:  # dépendance lourde indisponible...
        print(f"[info] Retriever indisponible ({exc}) : lecture directe du corpus.")
        return LocalCorpus()


def short(text: str, length: int = 260) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= length else text[: length - 1] + "…"


def show_entities(step) -> None:
    print(f"  Entités distinctes : {step.outputs['distinct_drugs']} "
          f"| paires attendues : {step.outputs['pairs_expected']}")
    for entity in step.outputs["entities"]:
        origin = f" (issu de {entity['combination']})" if entity.get("combination") else ""
        print(f"    - {entity['term']} → DCI {entity['dci'] or '(classe)'}{origin}")
        print(f"      classes : {', '.join(entity['classes']) or '(aucune)'}")
        print(f"      dans le graphe : {'oui' if entity['in_graph'] else 'non'}"
              f" | interactions connues : {entity['known_interactions']}")
        if entity["registry_chunk_ids"]:
            print(f"      fiches : {', '.join(entity['registry_chunk_ids'])}")


def show_pairs(step) -> None:
    print(f"  Paires vérifiées : {step.outputs['checked']} "
          f"| directes : {step.outputs['direct_pairs']} "
          f"| de classe : {step.outputs['class_pairs']} "
          f"| indirectes : {step.outputs['related_pairs']} "
          f"| absentes : {step.outputs['absence_pairs']}")
    if step.outputs.get("skipped_same_product"):
        print(f"  Paires internes au même produit combiné (non opposées) : "
              f"{step.outputs['skipped_same_product']}")
    for pair in step.outputs["pairs"]:
        print(f"    - {pair['pair']} → {pair['scope']}")
        for entry in pair["entries"]:
            print(f"        retenu : {entry['label']} [{entry['level'] or 'sans niveau'}] "
                  f"({entry['scope']})")
            print(f"        preuves : {', '.join(entry['chunk_ids']) or '(aucune)'}")
        for entry in pair["ignored_entries"]:
            print(f"        écarté : {entry['label']} [{entry['level']}] "
                  f"({entry['scope']}) — une entrée directe existe")
        if pair["missing"]:
            print(f"        DCI absente du graphe : {', '.join(pair['missing'])}")
        if pair["no_passage"]:
            print("        interaction dans le graphe mais aucun passage citable")
        if not pair["entries"] and not pair["missing"] and not pair["no_passage"]:
            print("        aucune entrée spécifique pour cette paire")


def show_levels(step) -> None:
    for level in step.outputs["levels"]:
        print(f"    - {level['pair']} : {level['level'] or 'aucun niveau'} "
              f"({level['scope']})")
        if level.get("via"):
            print(f"        via la classe : {', '.join(level['via'])}")
        if level.get("related_class_level"):
            print(f"        niveau de la preuve indirecte (non retenu) : "
                  f"{level['related_class_level']}")
    print(f"  Niveau maximal : {step.outputs['max_level'] or 'aucun'} "
          f"({step.outputs['max_level_scope'] or '—'})")
    if step.outputs["class_evidence_note"]:
        print(f"  ⚠ {step.outputs['class_evidence_note']}")


def show_absences(step) -> None:
    print(f"  Paires sans entrée directe ou de classe : {step.outputs['count']}")
    for absence in step.outputs["absences"]:
        print(f"    - {absence['pair']}")
        print(f"      {short(absence['message'], 400)}")
        if absence["missing"]:
            print(f"      DCI absente du graphe : {', '.join(absence['missing'])}")
        if absence["graph_message"]:
            print(f"      graphe : {absence['graph_message']}")
        for related in absence["related_entries"]:
            print(f"      preuve indirecte : {related['label']} via {related['via']}")
            print(f"      {related['note']}")
            print(f"      citations : {', '.join(related['evidence_ids']) or '(aucune)'}")


def show_equivalents(step) -> None:
    for entity in step.outputs["equivalents"]:
        print(f"    - {entity['entity']} : {len(entity['presentations'])} présentation(s)")
        for group in entity["presentations"][:5]:
            brands = ", ".join(group["marques"][:8])
            suffix = "…" if len(group["marques"]) > 8 else ""
            print(f"        {group['forme']} {group['dosage']} "
                  f"({group['nombre']}) : {brands}{suffix}")
        if not entity["presentations"]:
            print("        aucune présentation active trouvée pour cette DCI")
        print(f"        {entity['note']}")


def show_rcp(step) -> None:
    for entity in step.outputs["entities"]:
        print(f"    - {entity['entity']}")
        found = False
        for section, chunks in entity["sections"].items():
            for chunk in chunks:
                found = True
                print(f"        {section} — {chunk['product'] or '(produit inconnu)'}")
                print(f"        {chunk['chunk_id']}")
                print(f"        {short(chunk['excerpt'])}")
                if chunk.get("limitation"):
                    print(f"        ⚠ {chunk['limitation']}")
        if not found:
            print(f"        {entity['note']}")


def show_evidence(result) -> None:
    print("\n  PREUVES CITABLES")
    for evidence in result.evidence:
        print(f"    [{evidence.chunk_id}] {evidence.source_id} "
              f"(autorité {evidence.authority_rank})")
        print(f"      pourquoi : {', '.join(evidence.why)}")
        print(f"      extrait : {short(evidence.text, 220)}")


def run_one(question: str, retriever, graph) -> None:
    print("\n" + "=" * 100)
    print("QUESTION :", question)
    print("=" * 100)
    analysis = analyze_query(question)
    print(f"Analyse L2 : intention={analysis.intent} | hors périmètre={analysis.out_of_scope}")
    result = run_chain(question, analysis, retriever, graph)

    for step in result.steps:
        print(f"\n--- ÉTAPE : {step.name} "
              f"({len(step.evidence_ids)} preuve(s)) ---")
        if step.name == "scope":
            print(" ", step.outputs["note"])
        elif step.name == "entities":
            show_entities(step)
        elif step.name == "pairs":
            show_pairs(step)
        elif step.name == "levels":
            show_levels(step)
        elif step.name == "absences":
            show_absences(step)
        elif step.name == "equivalents":
            show_equivalents(step)
        elif step.name == "rcp":
            show_rcp(step)

    show_evidence(result)
    print("\nRÉSUMÉ")
    print(f"  Niveau maximal : {result.max_level or 'aucun'}")
    print(f"  Absences / limites : {len(result.absences)}")
    print(f"  Preuves citables : {len(result.evidence)}")
    print("  Rappel : une absence d'entrée ne vaut jamais absence de risque.")


def main() -> int:
    retriever = load_retriever()
    graph = load_default_graph()
    run_one(MISSION_QUESTION, retriever, graph)
    run_one(POLY_QUESTION, retriever, graph)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())