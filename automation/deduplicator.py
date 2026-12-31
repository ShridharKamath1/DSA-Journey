"""Duplicate detection and metadata index management."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from automation.config import INDEX_FILE
from automation.models import Submission


@dataclass(frozen=True)
class DuplicateCheckResult:
    """Result of checking a submission against existing records."""

    is_duplicate: bool
    reason: Optional[str] = None
    existing_record: Optional[Dict[str, Any]] = None


class SubmissionIndex:
    """Persistent JSON index of accepted solutions (contains zero secrets)."""

    SCHEMA_VERSION = 1

    def __init__(self, index_path: Path = INDEX_FILE) -> None:
        self.index_path = Path(index_path)
        self.data: Dict[str, Any] = {
            "schema_version": self.SCHEMA_VERSION,
            "submissions": [],
        }
        self.load()

    def load(self) -> None:
        """Load index from disk; initialize empty if missing."""
        if not self.index_path.exists():
            self.data = {
                "schema_version": self.SCHEMA_VERSION,
                "submissions": [],
            }
            return
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Corrupted submission index at {self.index_path}: {exc}"
            ) from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("submissions"), list):
            raise ValueError(f"Invalid index schema in {self.index_path}")
        self.data = raw

    def save(self) -> None:
        """Atomically persist the index JSON to disk."""
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.data, indent=2, sort_keys=False, ensure_ascii=False) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.index_path.parent),
            prefix=".index_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
            os.replace(tmp_name, self.index_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    @property
    def submissions(self) -> List[Dict[str, Any]]:
        return self.data["submissions"]

    def check_duplicate(self, submission: Submission) -> DuplicateCheckResult:
        """Check whether an identical submission is already recorded."""
        code_hash = submission.code_hash
        for record in self.submissions:
            if record.get("platform") != submission.platform:
                continue

            # 1. Exact platform submission ID match.
            if (
                submission.submission_id
                and record.get("submission_id")
                and str(record["submission_id"]) == str(submission.submission_id)
            ):
                return DuplicateCheckResult(
                    is_duplicate=True,
                    reason=f"submission_id '{submission.submission_id}' already indexed",
                    existing_record=record,
                )

            # 2. Same problem + same language + identical normalized source code.
            if (
                record.get("problem_slug") == submission.problem_slug
                and record.get("language") == submission.language
                and record.get("code_hash") == code_hash
            ):
                return DuplicateCheckResult(
                    is_duplicate=True,
                    reason=(
                        f"identical {submission.language} solution already saved at "
                        f"{record.get('file_path')}"
                    ),
                    existing_record=record,
                )

        return DuplicateCheckResult(is_duplicate=False)

    def add_record(self, record: Dict[str, Any], replace_path: Optional[str] = None) -> None:
        """Add a new record or replace an existing record at the same path."""
        normalized_replace = replace_path.replace("\\", "/") if replace_path else None
        if normalized_replace:
            self.data["submissions"] = [
                r
                for r in self.submissions
                if str(r.get("file_path", "")).replace("\\", "/") != normalized_replace
            ]
        self.data["submissions"].append(record)

    def get_stats(self) -> Dict[str, Any]:
        """Compute repository-wide counts by platform, language, and difficulty."""
        by_platform: Dict[str, int] = {}
        by_language: Dict[str, int] = {}
        by_difficulty: Dict[str, int] = {}

        for record in self.submissions:
            p = str(record.get("platform", "unknown"))
            lang = str(record.get("language", "unknown"))
            diff = str(record.get("difficulty") or "Unspecified")
            by_platform[p] = by_platform.get(p, 0) + 1
            by_language[lang] = by_language.get(lang, 0) + 1
            by_difficulty[diff] = by_difficulty.get(diff, 0) + 1

        recent = sorted(
            self.submissions,
            key=lambda r: str(r.get("solved_at") or ""),
            reverse=True,
        )[:10]

        return {
            "total": len(self.submissions),
            "by_platform": by_platform,
            "by_language": by_language,
            "by_difficulty": by_difficulty,
            "recent": recent,
        }
