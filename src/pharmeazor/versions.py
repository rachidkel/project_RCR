"""Versions des documents sources (semaine 5, W6).

``config/manifest.json`` fige, pour chaque fichier brut du corpus, son SHA-256,
sa date de collecte, son édition et son URL. ``check_versions`` compare ce
manifeste aux fichiers présents sur le disque. Une réponse qui cite un
document dont le fichier a changé depuis la collecte reçoit un drapeau ; le
prompt n'est pas modifié (gel des appels).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from .config import ROOT

MANIFEST_PATH = ROOT / "config" / "manifest.json"
SOURCES_YAML = ROOT / "config" / "sources.yaml"

# Fichiers bruts du corpus (hors logs et manifests de collecte).
WATCHED = (
    "data/raw/anpp/pdfs",
    "data/raw/ansm_thesaurus",
    "data/raw/nomenclature",
    "data/raw/ema",
    "data/raw/dwa",
    "data/raw/pharmnet",
)

_SKIP_SUFFIXES = {".log", ".tmp"}
_SKIP_NAMES = {"collect.log"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _source_meta() -> dict:
    if not SOURCES_YAML.exists():
        return {}
    return yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8")) or {}


def _anpp_index() -> dict[str, dict]:
    """filename -> {url, collected_at, sha256} depuis le manifeste de collecte ANPP."""
    path = ROOT / "data" / "raw" / "anpp" / "manifest.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for entry in data.get("entrees", []):
        collected = (entry.get("collecte_le") or "")[:10]
        for document in entry.get("documents", []):
            name = Path(str(document.get("fichier") or "")).name
            if not name:
                continue
            out[name] = {
                "url": document.get("url") or data.get("base") or "",
                "collected_at": collected,
                "sha256": document.get("sha256") or "",
            }
    return out


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def iter_watched_files(root: Path = ROOT) -> list[Path]:
    files = []
    for folder in WATCHED:
        directory = root / folder
        if not directory.exists():
            continue
        for path in sorted(directory.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() in _SKIP_SUFFIXES or path.name in _SKIP_NAMES:
                continue
            if "manifest" in path.name.lower():
                continue
            files.append(path)
    return files


def build_manifest(root: Path = ROOT) -> dict:
    """Construit le manifeste à partir des fichiers bruts et de ``sources.yaml``."""
    meta = _source_meta()
    anpp = _anpp_index()
    folder_source = {
        "anpp": "S_ANPP_RCP",
        "ansm_thesaurus": "S_ANSM_THESAURUS",
        "nomenclature": "S_MIPH_NOMENCLATURE",
        "ema": "S_EMA",
        "dwa": "S_DWA",
        "pharmnet": "S_PHARMNET",
    }
    documents = []
    for path in iter_watched_files(root):
        parts = path.relative_to(root / "data" / "raw").parts
        source_id = folder_source.get(parts[0], "")
        info = meta.get(source_id, {})
        extra = anpp.get(path.name, {}) if source_id == "S_ANPP_RCP" else {}
        if path.name == "algerian_drug_nomenclature.csv":
            source_id = "S_DZ_NOMENCLATURE"
            info = meta.get(source_id, {})
        collected = extra.get("collected_at") or (info.get("collected_at") or "")[:10]
        documents.append({
            "id": f"{source_id}:{path.name}" if source_id else path.name,
            "path": _rel(path),
            "source_id": source_id,
            "sha256": sha256_file(path),
            "collected_at": collected,
            "edition": extra.get("edition") or info.get("edition") or "",
            "url": extra.get("url") or info.get("url") or "",
        })
    documents.sort(key=lambda item: item["path"])
    return {"documents": documents}


def check_versions(root: Path = ROOT, manifest_path: Path = MANIFEST_PATH) -> dict:
    """Compare le manifeste aux fichiers sur disque : ok / changed / removed / new."""
    data = load_manifest(manifest_path)
    listed = {item["path"]: item for item in data.get("documents", [])}
    on_disk = {}
    for path in iter_watched_files(root):
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            continue
        on_disk[rel] = sha256_file(path)

    ok, changed, removed, new = [], [], [], []
    for rel, item in listed.items():
        if rel not in on_disk:
            removed.append(item)
        elif on_disk[rel] != item.get("sha256"):
            changed.append({**item, "sha256_disk": on_disk[rel]})
        else:
            ok.append(item)
    for rel, digest in on_disk.items():
        if rel not in listed:
            new.append({"path": rel, "sha256": digest})
    return {"ok": ok, "changed": changed, "removed": removed, "new": new}


def _document_for_passage(passage, documents: list[dict]) -> dict | None:
    meta = getattr(passage, "metadata", None) or {}
    if isinstance(passage, dict):
        meta = passage.get("metadata") or {}
    sha = (meta.get("sha256") or "").strip()
    if sha:
        for item in documents:
            if item.get("sha256") == sha:
                return item
    url = (meta.get("url") or "").strip()
    if url:
        for item in documents:
            if item.get("url") == url:
                return item
    chunk_id = getattr(passage, "chunk_id", None)
    if chunk_id is None and isinstance(passage, dict):
        chunk_id = passage.get("chunk_id")
    chunk_id = str(chunk_id or "")
    if chunk_id.startswith("anpp:"):
        uuid = chunk_id.split(":")[1] if ":" in chunk_id else ""
        for item in documents:
            if uuid and uuid in item.get("path", ""):
                return item
    source_id = getattr(passage, "source_id", None)
    if source_id is None and isinstance(passage, dict):
        source_id = passage.get("source_id")
    matches = [item for item in documents if item.get("source_id") == source_id]
    if len(matches) == 1:
        return matches[0]
    return None


def notes_for_passages(passages, root: Path = ROOT,
                       manifest_path: Path = MANIFEST_PATH) -> list[str]:
    """Drapeaux pour les passages dont le fichier brut a changé depuis la collecte."""
    if not Path(manifest_path).exists() or not passages:
        return []
    documents = load_manifest(manifest_path).get("documents", [])
    notes, seen = [], set()
    for passage in passages:
        item = _document_for_passage(passage, documents)
        if item is None or item["id"] in seen:
            continue
        path = root / item["path"]
        if not path.is_file():
            continue
        if sha256_file(path) == item.get("sha256"):
            continue
        seen.add(item["id"])
        date = item.get("collected_at") or "?"
        notes.append(
            f"Document modifié depuis la collecte ({date}) : {item['path']} "
            f"(édition {item.get('edition') or '?'})."
        )
    return notes
