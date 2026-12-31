"""Safe Git staging, committing, and pushing restricted exclusively to DSA-Journey."""

from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence
from urllib.parse import urlparse

from automation.config import EXPECTED_REPO_SLUG, REPO_ROOT
from automation.logger import redact_secrets


class GitSafetyError(RuntimeError):
    """Raised when Git operations violate repository safety invariants."""


@dataclass(frozen=True)
class GitSyncResult:
    """Outcome of a Git commit/push operation."""

    committed: bool
    pushed: bool
    commit_hash: Optional[str] = None
    message: str = ""
    error: Optional[str] = None


def _normalize_github_slug(remote_url: str) -> Optional[str]:
    """Extract 'owner/repo' from HTTPS or SSH GitHub remote URLs."""
    raw = remote_url.strip()
    if raw.startswith("git@github.com:"):
        path = raw.split("git@github.com:", 1)[1]
    else:
        parsed = urlparse(raw)
        if parsed.hostname and parsed.hostname.lower() != "github.com":
            return None
        path = parsed.path
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    parts = [p for p in path.split("/") if p]
    if len(parts) == 2:
        return f"{parts[0]}/{parts[1]}"
    return None


def _run_git(
    args: Sequence[str],
    repo_root: Path,
    env: Optional[dict[str, str]] = None,
    timeout: int = 60,
) -> subprocess.CompletedProcess[str]:
    """Run a git subprocess inside repo_root and return completed process."""
    cmd = ["git", "-C", str(repo_root), *args]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
    )


def verify_repository(
    repo_root: Path = REPO_ROOT,
    expected_slug: Optional[str] = EXPECTED_REPO_SLUG,
) -> None:
    """Verify repo_root is the expected Git repository (prevents touching other repos)."""
    root_check = _run_git(["rev-parse", "--show-toplevel"], repo_root=repo_root)
    if root_check.returncode != 0:
        raise GitSafetyError(
            f"'{repo_root}' is not a valid Git repository: {redact_secrets(root_check.stderr.strip())}"
        )

    actual_top = Path(root_check.stdout.strip()).resolve()
    expected_top = repo_root.resolve()
    if actual_top != expected_top:
        raise GitSafetyError(
            f"Git top-level '{actual_top}' does not match expected '{expected_top}'."
        )

    if expected_slug:
        remote_check = _run_git(["remote", "get-url", "origin"], repo_root=repo_root)
        if remote_check.returncode != 0:
            raise GitSafetyError("Missing 'origin' remote; refusing to commit/push.")
        slug = _normalize_github_slug(remote_check.stdout.strip())
        if not slug or slug.lower() != expected_slug.lower():
            raise GitSafetyError(
                f"Remote 'origin' resolves to '{slug or remote_check.stdout.strip()}', "
                f"expected '{expected_slug}'. Refusing to modify another repository."
            )


def get_current_branch(repo_root: Path = REPO_ROOT) -> str:
    """Return the active Git branch name."""
    res = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], repo_root=repo_root)
    if res.returncode != 0:
        raise GitSafetyError(f"Could not determine current branch: {redact_secrets(res.stderr)}")
    return res.stdout.strip()


def _create_askpass_script() -> Path:
    """Create a temporary GIT_ASKPASS helper that reads GITHUB_TOKEN from env.

    The token is NEVER written into the script, command-line args, or .git/config.
    """
    fd, path_str = tempfile.mkstemp(prefix="dsa_askpass_", suffix=".bat")
    script_path = Path(path_str)
    # Windows batch reads %~1 prompt and echoes env var without writing the secret to disk.
    body = (
        "@echo off\r\n"
        "echo %~1 | findstr /I \"username\" >nul\r\n"
        "if %ERRORLEVEL%==0 (\r\n"
        "  echo x-access-token\r\n"
        ") else (\r\n"
        "  echo %GITHUB_TOKEN%\r\n"
        ")\r\n"
    )
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        handle.write(body)
    return script_path


def stage_commit_and_push(
    files_to_stage: Sequence[Path],
    commit_message: str,
    repo_root: Path = REPO_ROOT,
    expected_slug: Optional[str] = EXPECTED_REPO_SLUG,
    auto_push: bool = False,
    dry_run: bool = False,
) -> GitSyncResult:
    """Explicitly stage given files, commit cleanly, and optionally push to origin."""
    if not files_to_stage:
        return GitSyncResult(
            committed=False,
            pushed=False,
            message="No files to commit.",
        )

    verify_repository(repo_root=repo_root, expected_slug=expected_slug)

    # Resolve all paths relative to repo_root and verify none escape the repo.
    resolved_root = repo_root.resolve()
    rel_paths: List[str] = []
    for path in files_to_stage:
        full_path = Path(path).resolve(strict=False)
        if resolved_root not in full_path.parents and full_path != resolved_root:
            raise GitSafetyError(f"Refusing to stage path outside repo: {path}")
        if full_path.exists():
            rel_paths.append(full_path.relative_to(resolved_root).as_posix())

    if not rel_paths:
        return GitSyncResult(
            committed=False,
            pushed=False,
            message="No existing files to stage.",
        )

    if dry_run:
        return GitSyncResult(
            committed=False,
            pushed=False,
            message=(
                f"[DRY RUN] Would stage {rel_paths}, commit '{commit_message}'"
                + (", and push to origin." if auto_push else " (push disabled).")
            ),
        )

    # Stage ONLY the explicitly listed files (never blind `git add -A`).
    add_res = _run_git(["add", "--", *rel_paths], repo_root=repo_root)
    if add_res.returncode != 0:
        err = redact_secrets(add_res.stderr.strip() or add_res.stdout.strip())
        return GitSyncResult(
            committed=False,
            pushed=False,
            message="Failed to stage files.",
            error=err,
        )

    # Check if anything is actually staged to avoid empty commits.
    diff_res = _run_git(["diff", "--cached", "--quiet", "--", *rel_paths], repo_root=repo_root)
    if diff_res.returncode == 0:
        return GitSyncResult(
            committed=False,
            pushed=False,
            message="No staged changes detected; skipping unnecessary commit.",
        )

    commit_res = _run_git(["commit", "-m", commit_message], repo_root=repo_root)
    if commit_res.returncode != 0:
        err = redact_secrets(commit_res.stderr.strip() or commit_res.stdout.strip())
        return GitSyncResult(
            committed=False,
            pushed=False,
            message="Git commit failed.",
            error=err,
        )

    hash_res = _run_git(["rev-parse", "--short", "HEAD"], repo_root=repo_root)
    commit_hash = hash_res.stdout.strip() if hash_res.returncode == 0 else None

    if not auto_push:
        return GitSyncResult(
            committed=True,
            pushed=False,
            commit_hash=commit_hash,
            message=(
                f"Committed {commit_hash or ''} locally. "
                "Auto-push is disabled (run with --push or set DSA_AUTO_PUSH=true after verifying Git auth)."
            ).strip(),
        )

    push_ok, push_msg = push_current_branch(repo_root=repo_root, expected_slug=expected_slug)
    if not push_ok:
        return GitSyncResult(
            committed=True,
            pushed=False,
            commit_hash=commit_hash,
            message=(
                f"Committed {commit_hash or ''} locally, but push failed. "
                "Your local commit is safe; retry with 'python -m automation.cli push'."
            ).strip(),
            error=push_msg,
        )

    return GitSyncResult(
        committed=True,
        pushed=True,
        commit_hash=commit_hash,
        message=f"Committed {commit_hash or ''} and pushed to origin successfully.",
    )


def push_current_branch(
    repo_root: Path = REPO_ROOT,
    expected_slug: Optional[str] = EXPECTED_REPO_SLUG,
) -> tuple[bool, str]:
    """Push current branch to origin using Credential Manager or ephemeral GIT_ASKPASS."""
    verify_repository(repo_root=repo_root, expected_slug=expected_slug)
    branch = get_current_branch(repo_root=repo_root)

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    askpass_script: Optional[Path] = None

    try:
        if env.get("GITHUB_TOKEN") and os.name == "nt":
            askpass_script = _create_askpass_script()
            env["GIT_ASKPASS"] = str(askpass_script)
            env["SSH_ASKPASS"] = str(askpass_script)

        push_res = _run_git(["push", "origin", branch], repo_root=repo_root, env=env, timeout=60)
        if push_res.returncode == 0:
            return True, f"Pushed branch '{branch}' to origin."
        err = redact_secrets(push_res.stderr.strip() or push_res.stdout.strip())
        return False, err or "Unknown git push error."
    except subprocess.TimeoutExpired:
        return False, "Git push timed out after 60 seconds."
    finally:
        if askpass_script is not None:
            try:
                askpass_script.unlink(missing_ok=True)
            except OSError:
                pass
