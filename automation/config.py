"""Central configuration for DSA-Journey automation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional fallback
    load_dotenv = None


AUTOMATION_DIR = Path(__file__).resolve().parent
REPO_ROOT = AUTOMATION_DIR.parent
EXPECTED_REPO_SLUG = "ShridharKamath1/DSA-Journey"
EXPECTED_REPO_URL = "https://github.com/ShridharKamath1/DSA-Journey"

STATE_DIR = AUTOMATION_DIR / "state"
INDEX_FILE = STATE_DIR / "submissions_index.json"
LOGS_DIR = AUTOMATION_DIR / "logs"
LOG_FILE = LOGS_DIR / "dsa_journey.log"
INBOX_DIR = AUTOMATION_DIR / "inbox"
README_FILE = REPO_ROOT / "README.md"

# Load untracked local automation/.env if present (never overrides explicit env vars).
LOCAL_ENV_FILE = AUTOMATION_DIR / ".env"
if load_dotenv is not None and LOCAL_ENV_FILE.exists():
    load_dotenv(dotenv_path=LOCAL_ENV_FILE, override=False)


@dataclass(frozen=True)
class LanguageSpec:
    """Configuration for a supported programming language."""

    key: str
    folder: str
    display_name: str
    extension: str
    comment_prefix: str
    aliases: Tuple[str, ...] = ()


# Add future languages (e.g., cpp, javascript, go) by adding an entry here.
LANGUAGES: Dict[str, LanguageSpec] = {
    "python": LanguageSpec(
        key="python",
        folder="Python",
        display_name="Python",
        extension=".py",
        comment_prefix="# ",
        aliases=("py", "python3", "python 3", "pyth3", "pypy", "pypy3"),
    ),
    "java": LanguageSpec(
        key="java",
        folder="Java",
        display_name="Java",
        extension=".java",
        comment_prefix="// ",
        aliases=("java8", "java11", "java15", "java17", "java21"),
    ),
}

# Canonical platform identifiers -> folder names.
PLATFORMS: Dict[str, str] = {
    "leetcode": "LeetCode",
    "geeksforgeeks": "GeeksforGeeks",
    "codechef": "CodeChef",
    "hackerrank": "HackerRank",
}

PLATFORM_ALIASES: Dict[str, str] = {
    "lc": "leetcode",
    "leet": "leetcode",
    "gfg": "geeksforgeeks",
    "geeks": "geeksforgeeks",
    "cc": "codechef",
    "hr": "hackerrank",
}

# Secret environment variable names that must always be redacted from logs.
SECRET_ENV_VARS: Tuple[str, ...] = (
    "GITHUB_TOKEN",
    "LEETCODE_SESSION",
    "LEETCODE_CSRFTOKEN",
    "HACKERRANK_SESSION",
    "GFG_SESSION",
    "CODECHEF_SESSION",
)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def get_runtime_settings() -> Dict[str, object]:
    """Read current runtime settings from environment variables."""
    return {
        "auto_push": _env_bool("DSA_AUTO_PUSH", False),
        "auto_update_readme": _env_bool("DSA_AUTO_UPDATE_README", True),
        "request_timeout": _env_int("DSA_REQUEST_TIMEOUT", 20),
        "rate_limit_seconds": max(0.0, _env_float("DSA_RATE_LIMIT_SECONDS", 1.5)),
        "hackerrank_enable_session_sync": _env_bool(
            "HACKERRANK_ENABLE_SESSION_SYNC", False
        ),
    }


def normalize_platform(name: str) -> str:
    """Resolve platform name or alias to its canonical key."""
    cleaned = name.strip().lower().replace(" ", "").replace("-", "").replace("_", "")
    if cleaned in PLATFORMS:
        return cleaned
    if cleaned in PLATFORM_ALIASES:
        return PLATFORM_ALIASES[cleaned]
    supported = ", ".join(PLATFORMS.values())
    raise ValueError(f"Unsupported platform '{name}'. Supported: {supported}")


def resolve_language(name_or_ext: str) -> LanguageSpec:
    """Resolve a language name, alias, or file extension to its LanguageSpec."""
    cleaned = name_or_ext.strip().lower()
    if cleaned in LANGUAGES:
        return LANGUAGES[cleaned]
    for spec in LANGUAGES.values():
        if cleaned == spec.folder.lower() or cleaned == spec.display_name.lower():
            return spec
        if cleaned == spec.extension.lower() or cleaned == spec.extension.lstrip(".").lower():
            return spec
        if cleaned in spec.aliases:
            return spec
    supported = ", ".join(spec.display_name for spec in LANGUAGES.values())
    raise ValueError(f"Unsupported language '{name_or_ext}'. Supported: {supported}")


def get_extension_map() -> Dict[str, LanguageSpec]:
    """Return mapping of lowercase file extensions (including dot) to LanguageSpec."""
    return {spec.extension.lower(): spec for spec in LANGUAGES.values()}
