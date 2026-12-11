"""W6 : manifeste des documents et départage des fichiers changés."""
import json

from pharmeazor.answer import Evidence
from pharmeazor.versions import (
    build_manifest, check_versions, notes_for_passages, sha256_file)


def _write_tree(tmp_path, content=b"rcp-v1"):
    pdf_dir = tmp_path / "data" / "raw" / "anpp" / "pdfs"
    pdf_dir.mkdir(parents=True)
    pdf = pdf_dir / "abc.pdf"
    pdf.write_bytes(content)
    manifest = {
        "documents": [{
            "id": "S_ANPP_RCP:abc.pdf",
            "path": "data/raw/anpp/pdfs/abc.pdf",
            "source_id": "S_ANPP_RCP",
            "sha256": sha256_file(pdf),
            "collected_at": "2026-11-21",
            "edition": "RCP en vigueur à la date de collecte",
            "url": "https://rcp.anpp.dz/abc.pdf",
        }]
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return pdf, path, manifest


def test_check_versions_detects_changed_rcp(tmp_path):
    pdf, manifest_path, _ = _write_tree(tmp_path)
    report = check_versions(root=tmp_path, manifest_path=manifest_path)
    assert report["changed"] == [] and report["removed"] == [] and report["new"] == []

    pdf.write_bytes(b"rcp-modified")
    report = check_versions(root=tmp_path, manifest_path=manifest_path)
    assert len(report["changed"]) == 1
    assert report["changed"][0]["path"].endswith("abc.pdf")


def test_check_versions_detects_new_and_removed(tmp_path):
    pdf, manifest_path, _ = _write_tree(tmp_path)
    pdf.unlink()
    (tmp_path / "data" / "raw" / "anpp" / "pdfs" / "nouveau.pdf").write_bytes(b"x")
    report = check_versions(root=tmp_path, manifest_path=manifest_path)
    assert len(report["removed"]) == 1
    assert any(item["path"].endswith("nouveau.pdf") for item in report["new"])


def test_notes_for_passages_flag_changed_document(tmp_path):
    pdf, manifest_path, _ = _write_tree(tmp_path)
    ev = Evidence(
        chunk_id="anpp:abc:4.2", source_id="S_ANPP_RCP", authority_rank=1,
        text="Posologie.", metadata={"sha256": sha256_file(pdf),
                                     "url": "https://rcp.anpp.dz/abc.pdf"},
        source_name="ANPP")
    assert notes_for_passages([ev], root=tmp_path, manifest_path=manifest_path) == []
    pdf.write_bytes(b"rcp-modified")
    notes = notes_for_passages([ev], root=tmp_path, manifest_path=manifest_path)
    assert len(notes) == 1
    assert "modifié depuis la collecte" in notes[0]


def test_build_manifest_lists_anpp_pdfs():
    data = build_manifest()
    paths = [item["path"] for item in data["documents"]]
    assert any(p.startswith("data/raw/anpp/pdfs/") and p.endswith(".pdf") for p in paths)
    assert all(item["sha256"] for item in data["documents"])
