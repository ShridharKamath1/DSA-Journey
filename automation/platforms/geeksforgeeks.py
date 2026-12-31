"""GeeksforGeeks integration module (local importer).

Honesty notes:
- GeeksforGeeks does NOT provide an official public API for exporting a user's
  accepted submissions or source code.
- Undocumented internal endpoints are subject to WAF/Cloudflare changes and are
  intentionally not automated here.
- Use CLI import, JSON batch import, or the `automation/inbox/GeeksforGeeks/`
  drop-in folder for reliable archival.
"""

from __future__ import annotations

from typing import List

from automation.models import Submission
from automation.platforms.base import (
    PlatformAdapter,
    PlatformCapabilities,
    PlatformNotSupportedError,
)


class GeeksforGeeksAdapter(PlatformAdapter):
    """Reliable local importer adapter for GeeksforGeeks."""

    platform_key = "geeksforgeeks"

    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            platform=self.platform_key,
            display_name="GeeksforGeeks",
            sync_mode="local_import",
            supports_remote_sync=False,
            requires_auth_for_code=True,
            notes=(
                "No official public submission-export API exists on GeeksforGeeks. "
                "Use `import`, `import-json`, or drop accepted solutions into "
                "`automation/inbox/GeeksforGeeks/`."
            ),
        )

    def fetch_accepted_submissions(
        self,
        limit: int = 20,
        rate_limit_seconds: float = 1.5,
        timeout: int = 20,
    ) -> List[Submission]:
        raise PlatformNotSupportedError(
            "GeeksforGeeks does not provide an official submission-export API. "
            "Use `python -m automation.cli import --platform geeksforgeeks ...`, "
            "`import-json`, or drop files into `automation/inbox/GeeksforGeeks/`."
        )
