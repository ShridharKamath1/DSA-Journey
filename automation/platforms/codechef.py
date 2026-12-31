"""CodeChef integration module (local importer).

Honesty notes:
- CodeChef's official v1 API is discontinued/restricted for general personal use.
- Profile submission histories and `viewsolution` pages sit behind login walls
  and Cloudflare/Turnstile protections, which this tool will not bypass.
- Use CLI import, JSON batch import, or the `automation/inbox/CodeChef/`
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


class CodeChefAdapter(PlatformAdapter):
    """Reliable local importer adapter for CodeChef."""

    platform_key = "codechef"

    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            platform=self.platform_key,
            display_name="CodeChef",
            sync_mode="local_import",
            supports_remote_sync=False,
            requires_auth_for_code=True,
            notes=(
                "CodeChef's official API is restricted/discontinued and submission pages "
                "are protected by Cloudflare/Turnstile. Use `import`, `import-json`, or "
                "drop accepted solutions into `automation/inbox/CodeChef/`."
            ),
        )

    def fetch_accepted_submissions(
        self,
        limit: int = 20,
        rate_limit_seconds: float = 1.5,
        timeout: int = 20,
    ) -> List[Submission]:
        raise PlatformNotSupportedError(
            "CodeChef automated submission scraping is intentionally disabled (no open "
            "official API; pages are protected by Cloudflare/Turnstile). "
            "Use `python -m automation.cli import --platform codechef ...`, "
            "`import-json`, or drop files into `automation/inbox/CodeChef/`."
        )
