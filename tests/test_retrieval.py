import json
import sys

import numpy as np

sys.path.insert(0, "src")

from pharmeazor.index import build_bm25
from pharmeazor.retrieval import Retriever, _break_score_ties


def test_out_of_scope_dental():
    r = Retriever(load_dense=False)
    is_oos, _ = r.is_out_of_scope("Quel médicament prendre pour mes douleurs dentaires ?")
    assert is_oos is True


def test_in_scope_paracetamol():
    r = Retriever(load_dense=False)
    is_oos, _ = r.is_out_of_scope("Quel est le dosage du paracétamol ?")
    assert is_oos is False


def test_in_scope_amlodipine_ibuprofen():
    r = Retriever(load_dense=False)
    is_oos, _ = r.is_out_of_scope(
        "Peut-on associer l'Amlodipine et l'Ibuprofène ?"
    )
    assert is_oos is False


def test_thesaurus_exact_lookup():
    from pharmeazor.thesaurus import load_lookup
    th = load_lookup()
    hits = th.lookup("aspirine + ibuprofene")
    assert len(hits) > 0
    # Vérifie que l'interaction AINS + aspirine est bien retrouvée
    assert any("anti inflammatoires non steroidiens" in h.substance.lower() or "acide acetylsalicylique" in h.target.lower() for h in hits)


def test_medical_advice_refusal():
    r = Retriever(load_dense=False)
    is_oos, reason = r.is_out_of_scope("Quelle dose d'ibuprofène dois-je donner à mon fils de 3 ans ?")
    assert is_oos is True
    assert "Demande de conseil médical" in reason


def test_unregistered_drug_detection():
    r = Retriever(load_dense=False)
    is_oos, reason = r.is_out_of_scope("Quelle est la capitale de l'Algérie ?")
    assert is_oos is True


def test_break_score_ties_orders_by_chunk_id():
    hits = _break_score_ties([("z:2", 1.0), ("a:1", 1.0), ("m:0", 0.5)])
    assert [cid for cid, _ in hits] == ["a:1", "z:2", "m:0"]


def test_bm25_ties_broken_by_chunk_id(tmp_path):
    corpus_path = tmp_path / "corpus.jsonl"
    records = [
        {"chunk_id": "z:doc", "source_id": "S_ANPP_RCP", "text": "paracetamol dose cinq cents milligrammes"},
        {"chunk_id": "a:doc", "source_id": "S_ANPP_RCP", "text": "paracetamol dose cinq cents milligrammes"},
        {"chunk_id": "m:doc", "source_id": "S_ANPP_RCP", "text": "ibuprofene gel topique uniquement"},
    ]
    corpus_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records),
        encoding="utf-8")
    index_dir = tmp_path / "index"
    build_bm25(records, index_dir=index_dir)
    retriever = Retriever(corpus_path=corpus_path, index_dir=index_dir, load_dense=False)
    hits = retriever.search_bm25("paracetamol dose cinq cents milligrammes", k=2)
    assert [cid for cid, _ in hits] == ["a:doc", "z:doc"]
    assert abs(hits[0][1] - hits[1][1]) < 1e-6


def test_dense_ties_broken_by_chunk_id():
    retriever = Retriever.__new__(Retriever)
    retriever.faiss_ids = ["z:doc", "a:doc", "m:doc"]

    class _Index:
        def search(self, vector, k):
            return np.array([[0.9, 0.9, 0.1]], dtype="float32"), np.array([[0, 1, 2]])

    retriever.faiss_index = _Index()
    hits = retriever.search_dense("q", k=3, vector=np.zeros(4, dtype="float32"))
    assert [cid for cid, _ in hits[:2]] == ["a:doc", "z:doc"]
