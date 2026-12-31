"""Inbox drop-in folder processor for manual or exported coding solutions.

Expected inbox structure (ignored by Git):
    automation/inbox/
      LeetCode/
        two-sum.py
        two-sum.meta.json     (optional metadata sidecar)
      GeeksforGeeks/
        missing-in-array.java
      CodeChef/
        FLOW001.py
      HackerRank/
        solve-me-first.py

You may also drop a `<name>.json` batch file directly inside a platform folder.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from automation.config import INBOX_DIR, PLATFORMS, get_extension_map, normalize_platform
from automation.models import Submission


def _title_from_stem(stem: str) -> str:
    """Convert a filename stem like '0001-two-sum' into 'Two Sum'."""
    cleaned = re.sub(r"^\d+[-_]+", "", stem)
    cleaned = cleaned.replace("_", " ").replace("-", " ").strip()
    return cleaned.title() if cleaned else stem


def _parse_sidecar(sidecar_path: Path) -> Dict[str, object]:
    if not sidecar_path.exists():
        return {}
    data = json.loads(sidecar_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Sidecar metadata must be a JSON object: {sidecar_path}")
    return data


def _extract_problem_id_from_stem(stem: str) -> Optional[str]:
    match = re.match(r"^(\d+)[-_]+.+", stem)
    return str(int(match.group(1))) if match else None


def load_inbox_submissions(
    inbox_dir: Path = INBOX_DIR,
    platform_filter: Optional[str] = None,
) -> List[Tuple[Submission, List[Path]]]:
    """Scan inbox subdirectories and return (Submission, source_files) tuples.

    Does not delete or move any files; caller decides after successful save.
    """
    if not inbox_dir.exists():
        return []

    ext_map = get_extension_map()
    target_platform = normalize_platform(platform_filter) if platform_filter else None
    results: List[Tuple[Submission, List[Path]]] = []

    for platform_key, folder_name in PLATFORMS.items():
        if target_platform and platform_key != target_platform:
            continue
        plat_dir = inbox_dir / folder_name
        if not plat_dir.exists() or not plat_dir.is_dir():
            continue

        for entry in sorted(plat_dir.iterdir()):
            if not entry.is_file():
                continue
            if entry.name.startswith(".") or entry.name.endswith(".meta.json"):
                continue

            ext = entry.suffix.lower()
            if ext not in ext_map:
                continue

            lang_spec = ext_map[ext]
            code = entry.read_text(encoding="utf-8")
            sidecar_path = entry.with_name(f"{entry.stem}.meta.json")
            meta = _parse_sidecar(sidecar_path)
            source_files = [entry] + ([sidecar_path] if sidecar_path.exists() else [])

            submission = Submission(
                platform=platform_key,
                title=str(meta.get("title") or _title_from_stem(entry.stem)),
                language=str(meta.get("language") or lang_spec.key),
                code=code,
                verdict=str(meta.get("verdict") or "Accepted"),
                problem_slug=str(meta["problem_slug"]) if meta.get("problem_slug") else None,
                problem_id=(
                    str(meta["problem_id"])
                    if meta.get("problem_id") is not None
                    else _extract_problem_id_from_stem(entry.stem)
                ),
                problem_url=str(meta["problem_url"]) if meta.get("problem_url") else None,
                difficulty=str(meta["difficulty"]) if meta.get("difficulty") else None,
                submission_id=(
                    str(meta["submission_id"]) if meta.get("submission_id") is not None else None
                ),
                solved_at=str(meta["solved_at"]) if meta.get("solved_at") else None,
                runtime=str(meta["runtime"]) if meta.get("runtime") else None,
                memory=str(meta["memory"]) if meta.get("memory") else None,
                topics=[str(t) for t in meta.get("topics", [])]
                if isinstance(meta.get("topics"), list)
                else [],
                notes=str(meta["notes"]) if meta.get("notes") else None,
                source_method="inbox_import",
            )
            results.append((submission, source_files))

    return results
