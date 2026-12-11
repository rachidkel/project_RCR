"""W6 — Compare les documents bruts à ``config/manifest.json``.

Usage :
    python scripts/25_check_versions.py           # liste new / changed / removed
    python scripts/25_check_versions.py --write   # régénère le manifeste

Code de sortie 1 s'il y a un fichier changé, nouveau ou retiré (sauf --write).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pharmeazor.versions import (  # noqa: E402
    MANIFEST_PATH, build_manifest, check_versions)


def main() -> int:
    parser = argparse.ArgumentParser(description="Contrôle des versions des documents sources.")
    parser.add_argument("--write", action="store_true",
                        help="réécrit config/manifest.json à partir des fichiers actuels")
    args = parser.parse_args()

    if args.write:
        data = build_manifest()
        MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
        print(f"{len(data['documents'])} document(s) écrits dans {MANIFEST_PATH.relative_to(ROOT)}")
        return 0

    if not MANIFEST_PATH.exists():
        print(f"Manifeste absent : {MANIFEST_PATH}", file=sys.stderr)
        return 1

    report = check_versions()
    print(f"inchangés : {len(report['ok'])}")
    for label in ("changed", "removed", "new"):
        rows = report[label]
        print(f"{label} : {len(rows)}")
        for item in rows:
            extra = f"  ({item['sha256_disk'][:12]}…)" if "sha256_disk" in item else ""
            print(f"  - {item.get('path', item)}{extra}")

    if report["changed"] or report["removed"] or report["new"]:
        return 1
    print("OK : les fichiers bruts correspondent au manifeste.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
