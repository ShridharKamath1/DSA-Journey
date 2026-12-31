"""LeetCode integration module (GraphQL sync with optional session cookie + JSON import).

Important honesty notes:
- LeetCode does not offer an official public OAuth submission-export API.
- The public `recentAcSubmissionList` GraphQL query returns at most 20 recent
  accepted submissions WITHOUT source code.
- Fetching full accepted source code, runtime, memory, and difficulty requires
  the user's own authenticated session cookies (`LEETCODE_SESSION`, and
  optionally `LEETCODE_CSRFTOKEN`) stored locally in environment variables.
- If LeetCode returns HTTP 401/403 or a Cloudflare challenge, this module
  fails gracefully without attempting to bypass protections.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests

from automation.config import resolve_language
from automation.models import Submission, is_accepted_verdict
from automation.platforms.base import (
    PlatformAdapter,
    PlatformAuthError,
    PlatformBlockedError,
    PlatformCapabilities,
    PlatformError,
    build_default_headers,
    looks_like_cloudflare_challenge,
)


GRAPHQL_ENDPOINT = "https://leetcode.com/graphql"

RECENT_AC_QUERY = """
query recentAcSubmissions($username: String!, $limit: Int!) {
  recentAcSubmissionList(username: $username, limit: $limit) {
    id
    title
    titleSlug
    timestamp
  }
}
"""

SUBMISSION_DETAILS_QUERY = """
query submissionDetails($submissionId: Int!) {
  submissionDetails(submissionId: $submissionId) {
    code
    timestamp
    statusCode
    runtimeDisplay
    memoryDisplay
    lang {
      name
      verboseName
    }
    question {
      questionFrontendId
      questionId
      title
      titleSlug
      difficulty
      topicTags {
        name
      }
    }
  }
}
"""


def _epoch_to_iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    try:
        ts = int(value)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class LeetCodeAdapter(PlatformAdapter):
    """Adapter for LeetCode GraphQL API with local import fallback."""

    platform_key = "leetcode"

    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            platform=self.platform_key,
            display_name="LeetCode",
            sync_mode="api_optional_auth",
            supports_remote_sync=True,
            requires_auth_for_code=True,
            notes=(
                "Uses LeetCode GraphQL (`recentAcSubmissionList` + `submissionDetails`). "
                "Requires LEETCODE_USERNAME and LEETCODE_SESSION (plus optional LEETCODE_CSRFTOKEN) "
                "to retrieve accepted source code. Capped at the 20 most recent accepted submissions "
                "per sync. Falls back to local/inbox/JSON import."
            ),
        )

    def _graphql_post(
        self,
        session: requests.Session,
        query: str,
        variables: Dict[str, Any],
        timeout: int,
    ) -> Dict[str, Any]:
        try:
            response = session.post(
                GRAPHQL_ENDPOINT,
                json={"query": query, "variables": variables},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise PlatformError(f"Network error contacting LeetCode GraphQL: {exc}") from exc

        if looks_like_cloudflare_challenge(response.status_code, response.text):
            raise PlatformBlockedError(
                f"LeetCode returned HTTP {response.status_code} (possible Cloudflare/WAF challenge). "
                "Use local/inbox import instead or refresh your session later."
            )
        if response.status_code in {401, 403}:
            raise PlatformAuthError(
                f"LeetCode authentication failed (HTTP {response.status_code}). "
                "Verify or refresh your LEETCODE_SESSION / LEETCODE_CSRFTOKEN cookies."
            )
        if response.status_code == 429:
            raise PlatformBlockedError(
                "LeetCode rate-limited the request (HTTP 429). Wait before retrying."
            )
        if response.status_code != 200:
            raise PlatformError(f"LeetCode returned unexpected HTTP {response.status_code}.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise PlatformError("LeetCode returned non-JSON response.") from exc

        if payload.get("errors"):
            first_msg = str(payload["errors"][0].get("message") or "Unknown GraphQL error")
            lowered = first_msg.lower()
            if "login" in lowered or "auth" in lowered or "permission" in lowered:
                raise PlatformAuthError(f"LeetCode session rejected: {first_msg}")
            raise PlatformError(f"LeetCode GraphQL error: {first_msg}")

        data = payload.get("data")
        if not isinstance(data, dict):
            raise PlatformError("LeetCode GraphQL response missing 'data' field.")
        return data

    def fetch_recent_metadata(
        self,
        username: str,
        limit: int = 20,
        timeout: int = 20,
    ) -> List[Dict[str, Any]]:
        """Fetch recent accepted submission metadata (NO source code; public endpoint)."""
        safe_limit = max(1, min(int(limit), 20))
        with requests.Session() as session:
            session.headers.update(build_default_headers("https://leetcode.com/"))
            data = self._graphql_post(
                session=session,
                query=RECENT_AC_QUERY,
                variables={"username": username, "limit": safe_limit},
                timeout=timeout,
            )
        items = data.get("recentAcSubmissionList")
        return items if isinstance(items, list) else []

    def fetch_accepted_submissions(
        self,
        limit: int = 20,
        rate_limit_seconds: float = 1.5,
        timeout: int = 20,
    ) -> List[Submission]:
        """Fetch full accepted submissions using user-provided session cookies."""
        username = (os.getenv("LEETCODE_USERNAME") or "").strip()
        session_cookie = (os.getenv("LEETCODE_SESSION") or "").strip()
        csrf_token = (os.getenv("LEETCODE_CSRFTOKEN") or "").strip()

        if not username:
            raise PlatformAuthError(
                "Missing LEETCODE_USERNAME environment variable. "
                "Set it in Windows Environment Variables or untracked automation/.env."
            )
        if not session_cookie:
            raise PlatformAuthError(
                "Missing LEETCODE_SESSION cookie. LeetCode's public endpoint does not include "
                "source code. Provide LEETCODE_SESSION locally or use 'import' / inbox mode."
            )

        safe_limit = max(1, min(int(limit), 20))
        cookies: Dict[str, str] = {"LEETCODE_SESSION": session_cookie}
        headers = build_default_headers("https://leetcode.com/")
        if csrf_token:
            cookies["csrftoken"] = csrf_token
            headers["x-csrftoken"] = csrf_token

        submissions: List[Submission] = []
        with requests.Session() as session:
            session.headers.update(headers)
            session.cookies.update(cookies)

            meta_data = self._graphql_post(
                session=session,
                query=RECENT_AC_QUERY,
                variables={"username": username, "limit": safe_limit},
                timeout=timeout,
            )
            recent_list = meta_data.get("recentAcSubmissionList") or []
            if not isinstance(recent_list, list):
                return []

            for idx, entry in enumerate(recent_list):
                if idx > 0:
                    self._sleep_rate_limit(rate_limit_seconds)
                raw_id = entry.get("id")
                try:
                    submission_id_int = int(raw_id)
                except (TypeError, ValueError):
                    continue

                detail_data = self._graphql_post(
                    session=session,
                    query=SUBMISSION_DETAILS_QUERY,
                    variables={"submissionId": submission_id_int},
                    timeout=timeout,
                )
                details = detail_data.get("submissionDetails")
                if not isinstance(details, dict):
                    raise PlatformAuthError(
                        "LeetCode returned empty submissionDetails. Your LEETCODE_SESSION "
                        "cookie may be expired or may not belong to the specified username."
                    )

                code = details.get("code")
                if not code:
                    continue

                lang_info = details.get("lang") or {}
                lang_raw = str(lang_info.get("name") or lang_info.get("verboseName") or "")
                try:
                    lang_spec = resolve_language(lang_raw)
                except ValueError:
                    # Skip unsupported languages cleanly instead of aborting the batch.
                    continue

                question = details.get("question") or {}
                slug = str(question.get("titleSlug") or entry.get("titleSlug") or "").strip()
                title = str(question.get("title") or entry.get("title") or slug).strip()
                problem_id = question.get("questionFrontendId") or question.get("questionId")
                difficulty = question.get("difficulty")
                topics = [
                    str(tag.get("name"))
                    for tag in (question.get("topicTags") or [])
                    if isinstance(tag, dict) and tag.get("name")
                ]
                status_code = details.get("statusCode")
                verdict = "Accepted" if status_code in (None, 10) else str(status_code)
                if not is_accepted_verdict(verdict):
                    continue

                submissions.append(
                    Submission(
                        platform=self.platform_key,
                        title=title,
                        language=lang_spec.key,
                        code=str(code),
                        verdict="Accepted",
                        problem_slug=slug or None,
                        problem_id=str(problem_id) if problem_id is not None else None,
                        problem_url=(
                            f"https://leetcode.com/problems/{slug}/" if slug else None
                        ),
                        difficulty=str(difficulty) if difficulty else None,
                        submission_id=str(submission_id_int),
                        solved_at=_epoch_to_iso(details.get("timestamp") or entry.get("timestamp")),
                        runtime=str(details.get("runtimeDisplay"))
                        if details.get("runtimeDisplay")
                        else None,
                        memory=str(details.get("memoryDisplay"))
                        if details.get("memoryDisplay")
                        else None,
                        topics=topics,
                        source_method="leetcode_graphql",
                    )
                )

        return submissions
