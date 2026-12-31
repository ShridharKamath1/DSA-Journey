"""HackerRank integration module (local importer + data export parser + opt-in cookie sync).

Honesty notes:
- HackerRank's official API ("HackerRank for Work") is enterprise-only and does
  not expose personal practice submissions.
- Primary recommended methods:
  1. Local CLI import or `automation/inbox/HackerRank/` drop-in folder.
  2. Importing HackerRank's official Account Data Export JSON (via `import-json`).
- An optional cookie-authenticated fetcher for the undocumented internal endpoint
  `/rest/contests/master/submissions` is included but DISABLED by default
  (`HACKERRANK_ENABLE_SESSION_SYNC=false`). It will never bypass protections.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List

import requests

from automation.config import get_runtime_settings, resolve_language
from automation.models import Submission, is_accepted_verdict
from automation.platforms.base import (
    PlatformAdapter,
    PlatformAuthError,
    PlatformBlockedError,
    PlatformCapabilities,
    PlatformError,
    PlatformNotSupportedError,
    build_default_headers,
    looks_like_cloudflare_challenge,
)


SUBMISSIONS_URL = "https://www.hackerrank.com/rest/contests/master/submissions"


class HackerRankAdapter(PlatformAdapter):
    """Adapter for HackerRank supporting local import, export JSON, and opt-in session sync."""

    platform_key = "hackerrank"

    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            platform=self.platform_key,
            display_name="HackerRank",
            sync_mode="local_import_with_optional_auth",
            supports_remote_sync=True,
            requires_auth_for_code=True,
            notes=(
                "Official API is enterprise-only. Recommended: local import, inbox folder, "
                "or official Account Data Export JSON. Optional cookie-auth sync via "
                "`/rest/contests/master/submissions` is disabled by default "
                "(set HACKERRANK_ENABLE_SESSION_SYNC=true and HACKERRANK_SESSION to opt in)."
            ),
        )

    def import_from_json(self, json_path: Path) -> List[Submission]:
        """Support both standard DSA-Journey JSON and HackerRank export/REST JSON shapes."""
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        # HackerRank internal/export payloads often wrap entries under "models".
        if isinstance(raw, dict) and isinstance(raw.get("models"), list):
            return self._parse_models(raw["models"], source_method="hackerrank_export_json")
        return super().import_from_json(json_path)

    def _parse_models(self, models: List[Dict[str, Any]], source_method: str) -> List[Submission]:
        submissions: List[Submission] = []
        for entry in models:
            if not isinstance(entry, dict):
                continue
            status = str(entry.get("status") or entry.get("verdict") or "")
            if not is_accepted_verdict(status):
                continue
            code = entry.get("code")
            if not code:
                continue
            lang_raw = str(entry.get("language") or "")
            try:
                lang_spec = resolve_language(lang_raw)
            except ValueError:
                continue
            challenge = entry.get("challenge") or {}
            slug = str(challenge.get("slug") or entry.get("slug") or "").strip() or None
            title = str(
                challenge.get("name") or entry.get("name") or entry.get("title") or slug or "Challenge"
            ).strip()
            difficulty = challenge.get("difficulty_name") or entry.get("difficulty")
            url = f"https://www.hackerrank.com/challenges/{slug}/problem" if slug else None
            submissions.append(
                Submission(
                    platform=self.platform_key,
                    title=title,
                    language=lang_spec.key,
                    code=str(code),
                    verdict="Accepted",
                    problem_slug=slug,
                    problem_url=url,
                    difficulty=str(difficulty) if difficulty else None,
                    submission_id=str(entry["id"]) if entry.get("id") is not None else None,
                    solved_at=str(entry.get("created_at") or entry.get("solved_at") or "") or None,
                    source_method=source_method,
                )
            )
        return submissions

    def fetch_accepted_submissions(
        self,
        limit: int = 20,
        rate_limit_seconds: float = 1.5,
        timeout: int = 20,
    ) -> List[Submission]:
        """Fetch accepted submissions only if user explicitly opts in."""
        settings = get_runtime_settings()
        if not settings["hackerrank_enable_session_sync"]:
            raise PlatformNotSupportedError(
                "HackerRank remote session sync is disabled by default because HackerRank "
                "has no official personal submission API. Use local import / Account Data Export "
                "JSON, or explicitly opt in with HACKERRANK_ENABLE_SESSION_SYNC=true and "
                "HACKERRANK_SESSION in your local environment."
            )

        session_cookie = (os.getenv("HACKERRANK_SESSION") or "").strip()
        if not session_cookie:
            raise PlatformAuthError(
                "Missing HACKERRANK_SESSION cookie for opt-in HackerRank sync."
            )

        safe_limit = max(1, min(int(limit), 50))
        headers = build_default_headers("https://www.hackerrank.com/")
        cookies = {"_hackerrank_session": session_cookie}

        try:
            response = requests.get(
                SUBMISSIONS_URL,
                params={"offset": 0, "limit": safe_limit},
                headers=headers,
                cookies=cookies,
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise PlatformError(f"Network error contacting HackerRank: {exc}") from exc

        if looks_like_cloudflare_challenge(response.status_code, response.text):
            raise PlatformBlockedError(
                f"HackerRank blocked automated request (HTTP {response.status_code}). "
                "Use local import or Account Data Export JSON instead."
            )
        if response.status_code in {401, 403}:
            raise PlatformAuthError(
                f"HackerRank authentication failed (HTTP {response.status_code}). "
                "Refresh HACKERRANK_SESSION or use local import."
            )
        if response.status_code != 200:
            raise PlatformError(f"HackerRank returned unexpected HTTP {response.status_code}.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise PlatformError("HackerRank returned non-JSON response.") from exc

        models = payload.get("models") if isinstance(payload, dict) else None
        if not isinstance(models, list):
            return []

        return self._parse_models(models, source_method="hackerrank_session_api")
