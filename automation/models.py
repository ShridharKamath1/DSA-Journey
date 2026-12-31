"""Data models and normalization helpers for accepted coding submissions."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from automation.config import normalize_platform, resolve_language


ACCEPTED_VERDICTS = {
    "accepted",
    "ac",
    "correct",
    "correct answer",
    "passed",
    "solved",
    "100",
    "success",
}


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(text: str) -> str:
    """Convert a problem title or identifier into a clean kebab-case slug."""
    cleaned = text.strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    return cleaned or "problem"


def normalize_code(code: str) -> str:
    """Normalize line endings and trailing whitespace for duplicate hashing."""
    normalized = code.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in normalized.split("\n")]
    # Strip leading/trailing blank lines while preserving internal formatting.
    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def compute_code_hash(code: str) -> str:
    """Compute SHA-256 hash of normalized source code."""
    return hashlib.sha256(normalize_code(code).encode("utf-8")).hexdigest()


def is_accepted_verdict(verdict: Optional[str]) -> bool:
    """Return True if a verdict string represents an accepted solution."""
    if not verdict:
        return False
    cleaned = verdict.strip().lower()
    if cleaned in ACCEPTED_VERDICTS:
        return True
    return cleaned.startswith("accepted") or cleaned.startswith("correct answer")


@dataclass
class Submission:
    """Represents a single accepted coding submission across any platform."""

    platform: str
    title: str
    language: str
    code: str
    verdict: str = "Accepted"
    problem_slug: Optional[str] = None
    problem_id: Optional[str] = None
    problem_url: Optional[str] = None
    difficulty: Optional[str] = None
    submission_id: Optional[str] = None
    solved_at: Optional[str] = None
    runtime: Optional[str] = None
    memory: Optional[str] = None
    source_method: str = "local_import"
    topics: list[str] = field(default_factory=list)
    notes: Optional[str] = None

    def __post_init__(self) -> None:
        self.platform = normalize_platform(self.platform)
        lang_spec = resolve_language(self.language)
        self.language = lang_spec.key
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("Submission title cannot be empty.")
        if not self.code or not self.code.strip():
            raise ValueError("Submission source code cannot be empty.")
        self.problem_slug = slugify(self.problem_slug or self.title)
        if self.problem_id is not None:
            self.problem_id = str(self.problem_id).strip() or None
        if self.submission_id is not None:
            self.submission_id = str(self.submission_id).strip() or None
        if self.difficulty is not None:
            diff = self.difficulty.strip()
            self.difficulty = diff.title() if diff else None
        if self.solved_at is None or not str(self.solved_at).strip():
            self.solved_at = utc_now_iso()
        else:
            self.solved_at = str(self.solved_at).strip()
        self.code = self.code.replace("\r\n", "\n").replace("\r", "\n")

    @property
    def is_accepted(self) -> bool:
        return is_accepted_verdict(self.verdict)

    @property
    def code_hash(self) -> str:
        return compute_code_hash(self.code)

    def to_index_record(self, relative_path: str) -> Dict[str, Any]:
        """Serialize non-sensitive submission metadata for the local JSON index."""
        return {
            "platform": self.platform,
            "problem_id": self.problem_id,
            "problem_slug": self.problem_slug,
            "title": self.title,
            "problem_url": self.problem_url,
            "difficulty": self.difficulty,
            "language": self.language,
            "verdict": "Accepted" if self.is_accepted else self.verdict,
            "submission_id": self.submission_id,
            "solved_at": self.solved_at,
            "runtime": self.runtime,
            "memory": self.memory,
            "source_method": self.source_method,
            "topics": list(self.topics),
            "code_hash": self.code_hash,
            "file_path": relative_path.replace("\\", "/"),
        }
