"""Logging utilities with automatic redaction of tokens and session cookies."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Iterable, List, Optional

from automation.config import LOG_FILE, LOGS_DIR, SECRET_ENV_VARS


# Regex patterns for credentials that must never appear in logs.
_SECRET_PATTERNS: List[re.Pattern[str]] = [
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"gho_[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer|token|basic)\s+)[^\s,;\"']+"),
    re.compile(r"(?i)(cookie\s*[:=]\s*)[^\r\n]+"),
    re.compile(
        r"(?i)((?:LEETCODE_SESSION|csrftoken|HACKERRANK_SESSION|_hackerrank_session|GFG_SESSION|CODECHEF_SESSION|GITHUB_TOKEN)\s*[=:]\s*)[^\s;,'\"]+"
    ),
]


def redact_secrets(text: str, extra_secrets: Optional[Iterable[str]] = None) -> str:
    """Replace known secret values and credential patterns with [REDACTED]."""
    if not text:
        return text

    sanitized = str(text)

    # First scrub exact runtime env secret values (ignoring trivially short strings).
    secret_values = list(extra_secrets or ())
    for env_name in SECRET_ENV_VARS:
        val = os.getenv(env_name)
        if val and len(val) >= 6:
            secret_values.append(val)

    for secret in secret_values:
        if secret and len(secret) >= 6 and secret in sanitized:
            sanitized = sanitized.replace(secret, "[REDACTED]")

    # Then scrub pattern-based credentials.
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 1:
            sanitized = pattern.sub(r"\1[REDACTED]", sanitized)
        else:
            sanitized = pattern.sub("[REDACTED]", sanitized)

    return sanitized


class SecretRedactingFilter(logging.Filter):
    """Logging filter that redacts secrets before records reach any handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_secrets(rendered)
        record.args = ()
        if record.exc_info and record.exc_text:
            record.exc_text = redact_secrets(record.exc_text)
        return True


def setup_logger(
    name: str = "dsa_journey",
    log_file: Optional[Path] = None,
    level: int = logging.INFO,
) -> logging.Logger:
    """Configure and return a secret-safe logger writing to console and log file."""
    logger = logging.getLogger(name)
    logger.setLevel(level)

    if logger.handlers:
        return logger

    redactor = SecretRedactingFilter()
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redactor)
    logger.addHandler(stream_handler)

    target_log = log_file or LOG_FILE
    try:
        (target_log.parent if log_file else LOGS_DIR).mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(target_log, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(redactor)
        logger.addHandler(file_handler)
    except OSError:
        # Keep console logging operational if log directory is read-only.
        pass

    logger.propagate = False
    return logger
