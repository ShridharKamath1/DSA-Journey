"""Platform adapter registry."""

from __future__ import annotations

from typing import Dict

from automation.config import normalize_platform
from automation.platforms.base import PlatformAdapter
from automation.platforms.codechef import CodeChefAdapter
from automation.platforms.geeksforgeeks import GeeksforGeeksAdapter
from automation.platforms.hackerrank import HackerRankAdapter
from automation.platforms.leetcode import LeetCodeAdapter


_ADAPTERS: Dict[str, PlatformAdapter] = {
    "leetcode": LeetCodeAdapter(),
    "geeksforgeeks": GeeksforGeeksAdapter(),
    "codechef": CodeChefAdapter(),
    "hackerrank": HackerRankAdapter(),
}


def get_adapter(platform: str) -> PlatformAdapter:
    """Return the integration adapter for a platform name or alias."""
    key = normalize_platform(platform)
    return _ADAPTERS[key]


def list_adapters() -> Dict[str, PlatformAdapter]:
    """Return all registered platform adapters."""
    return dict(_ADAPTERS)
