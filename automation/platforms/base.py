"""Base class and shared helpers for coding platform adapters."""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from automation.models import Submission, is_accepted_verdict


class PlatformError(RuntimeError):
    """Base error for platform integration failures."""


class PlatformAuthError(PlatformError):
    """Raised when required authentication cookies/credentials are missing or expired."""


class PlatformBlockedError(PlatformError):
    """Raised when a platform blocks automated requests (e.g., HTTP 403 / Cloudflare)."""


class PlatformNotSupportedError(PlatformError):
    """Raised when automatic remote sync is not legitimately supported for a platform."""


@dataclass(frozen=True)
class PlatformCapabilities:
    """Documents honest integration capabilities for a platform."""

    platform: str
    display_name: str
    sync_mode: str  # "api_optional_auth", "local_import", "local_import_with_optional_auth"
    supports_remote_sync: bool
    requires_auth_for_code: bool
    notes: str


def looks_like_cloudflare_challenge(status_code: int, body_text: str) -> bool:
    """Detect common Cloudflare/WAF challenge pages without attempting to bypass them."""
    if status_code not in {403, 429, 503}:
        return False
    lowered = body_text[:4000].lower()
    markers = (
        "just a moment",
        "cf-chl-",
        "cloudflare",
        "turnstile",
        "attention required",
        "verify you are human",
    )
    return any(marker in lowered for marker in markers)


class PlatformAdapter(ABC):
    """Abstract base adapter implemented by each coding platform module."""

    platform_key: str

    @abstractmethod
    def capabilities(self) -> PlatformCapabilities:
        """Describe what integration methods this platform genuinely supports."""

    @abstractmethod
    def fetch_accepted_submissions(
        self,
        limit: int = 20,
        rate_limit_seconds: float = 1.5,
        timeout: int = 20,
    ) -> List[Submission]:
        """Fetch accepted submissions remotely if supported and configured."""

    def import_from_json(self, json_path: Path) -> List[Submission]:
        """Import accepted submissions from a structured JSON export file.

        Expected JSON format: either a list of submission objects or an object
        with a 'submissions' list.
        """
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        items: List[Dict[str, Any]]
        if isinstance(raw, list):
            items = raw
        elif isinstance(raw, dict) and isinstance(raw.get("submissions"), list):
            items = raw["submissions"]
        else:
            raise ValueError(
                f"Expected JSON list or object with 'submissions' list in {json_path}."
            )

        submissions: List[Submission] = []
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                raise ValueError(f"Entry #{idx} in {json_path} must be a JSON object.")
            verdict = str(item.get("verdict") or item.get("status") or "Accepted")
            if not is_accepted_verdict(verdict):
                continue
            item_platform = str(item.get("platform") or self.platform_key)
            submissions.append(
                Submission(
                    platform=item_platform,
                    title=str(item["title"]),
                    language=str(item["language"]),
                    code=str(item["code"]),
                    verdict=verdict,
                    problem_slug=item.get("problem_slug"),
                    problem_id=item.get("problem_id"),
                    problem_url=item.get("problem_url") or item.get("url"),
                    difficulty=item.get("difficulty"),
                    submission_id=item.get("submission_id"),
                    solved_at=item.get("solved_at") or item.get("timestamp"),
                    runtime=item.get("runtime"),
                    memory=item.get("memory"),
                    topics=list(item.get("topics") or []),
                    notes=item.get("notes"),
                    source_method=str(item.get("source_method") or f"{self.platform_key}_json_import"),
                )
            )
        return submissions

    def _sleep_rate_limit(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


def build_default_headers(referer: str) -> Dict[str, str]:
    """Return polite browser-like headers for legitimate authenticated requests."""
    return {
        "Content-Type": "application/json",
        "Referer": referer,
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
    }
