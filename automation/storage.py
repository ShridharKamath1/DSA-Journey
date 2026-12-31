"""File naming, metadata headers, and safe no-overwrite solution storage."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from automation.config import PLATFORMS, REPO_ROOT, resolve_language
from automation.models import Submission, slugify


@dataclass(frozen=True)
class SaveResult:
    """Outcome of attempting to persist a submission file."""

    saved: bool
    status: str  # "created", "overwritten", "skipped_duplicate", "skipped_exists", "dry_run"
    file_path: Optional[Path] = None
    relative_path: Optional[str] = None
    message: str = ""


def build_filename(submission: Submission) -> str:
    """Build a consistent, descriptive filename for a submission."""
    lang_spec = resolve_language(submission.language)
    slug = slugify(submission.problem_slug or submission.title)
    if submission.problem_id and re.fullmatch(r"\d+", submission.problem_id):
        stem = f"{int(submission.problem_id):04d}-{slug}"
    elif submission.problem_id:
        id_slug = slugify(submission.problem_id)
        stem = id_slug if slug.startswith(id_slug) else f"{id_slug}-{slug}"
    else:
        stem = slug
    # Keep filenames safe and reasonably bounded on Windows.
    stem = stem[:100].rstrip("-")
    return f"{stem}{lang_spec.extension}"


def build_target_path(submission: Submission, repo_root: Path = REPO_ROOT) -> Path:
    """Compute the destination path under <Platform>/<Language>/<filename>."""
    platform_folder = PLATFORMS[submission.platform]
    lang_spec = resolve_language(submission.language)
    return repo_root / platform_folder / lang_spec.folder / build_filename(submission)


def _next_variant_path(target_path: Path) -> Path:
    """Find the next free <stem>-vN<ext> filename when saving an alternate approach."""
    stem = target_path.stem
    suffix = target_path.suffix
    version = 2
    while True:
        candidate = target_path.with_name(f"{stem}-v{version}{suffix}")
        if not candidate.exists():
            return candidate
        version += 1


def format_metadata_header(submission: Submission) -> str:
    """Generate a clean language-appropriate metadata header comment."""
    lang_spec = resolve_language(submission.language)
    prefix = lang_spec.comment_prefix
    border = prefix.rstrip() + " " + ("=" * 60)

    lines = [
        border,
        f"{prefix}Platform    : {PLATFORMS[submission.platform]}",
        f"{prefix}Problem     : {submission.title}"
        + (f" (#{submission.problem_id})" if submission.problem_id else ""),
    ]
    if submission.problem_url:
        lines.append(f"{prefix}URL         : {submission.problem_url}")
    if submission.difficulty:
        lines.append(f"{prefix}Difficulty  : {submission.difficulty}")
    lines.append(f"{prefix}Language    : {lang_spec.display_name}")
    lines.append(f"{prefix}Verdict     : Accepted")
    if submission.submission_id:
        lines.append(f"{prefix}Submission  : {submission.submission_id}")
    if submission.solved_at:
        lines.append(f"{prefix}Solved At   : {submission.solved_at}")
    if submission.runtime:
        lines.append(f"{prefix}Runtime     : {submission.runtime}")
    if submission.memory:
        lines.append(f"{prefix}Memory      : {submission.memory}")
    if submission.topics:
        lines.append(f"{prefix}Topics      : {', '.join(submission.topics)}")
    lines.append(f"{prefix}Source      : {submission.source_method}")
    lines.append(border)
    if submission.notes:
        lines.append(f"{prefix}Notes: {submission.notes.strip()}")
    return "\n".join(lines) + "\n\n"


def render_solution_file(submission: Submission) -> str:
    """Combine metadata header and submitted source code into final file content."""
    header = format_metadata_header(submission)
    body = submission.code.replace("\r\n", "\n").replace("\r", "\n")
    if not body.endswith("\n"):
        body += "\n"
    return header + body


def _atomic_write_text(path: Path, content: str) -> None:
    """Write text atomically using a temporary file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".sol_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def save_submission_file(
    submission: Submission,
    repo_root: Path = REPO_ROOT,
    overwrite: bool = False,
    save_variant: bool = False,
    dry_run: bool = False,
    confirm_overwrite: Optional[Callable[[Path], bool]] = None,
) -> SaveResult:
    """Persist a submission to disk safely without accidental overwrites."""
    target_path = build_target_path(submission, repo_root=repo_root)
    rel_path = target_path.relative_to(repo_root).as_posix()

    # Safety check: ensure target stays strictly inside repo_root.
    resolved_root = repo_root.resolve()
    resolved_target = target_path.resolve(strict=False)
    if resolved_root not in resolved_target.parents:
        raise ValueError(f"Refusing to write outside repository root: {target_path}")

    status = "created"
    if target_path.exists():
        if overwrite:
            status = "overwritten"
        elif confirm_overwrite is not None and confirm_overwrite(target_path):
            status = "overwritten"
        elif save_variant:
            target_path = _next_variant_path(target_path)
            rel_path = target_path.relative_to(repo_root).as_posix()
            status = "created"
        else:
            return SaveResult(
                saved=False,
                status="skipped_exists",
                file_path=target_path,
                relative_path=rel_path,
                message=(
                    f"Existing file found at '{rel_path}'. Skipping to avoid overwrite "
                    "(use --overwrite to confirm replacement or --save-variant for a new version)."
                ),
            )

    if dry_run:
        return SaveResult(
            saved=False,
            status="dry_run",
            file_path=target_path,
            relative_path=rel_path,
            message=f"[DRY RUN] Would save solution to '{rel_path}'.",
        )

    rendered = render_solution_file(submission)
    _atomic_write_text(target_path, rendered)
    return SaveResult(
        saved=True,
        status=status,
        file_path=target_path,
        relative_path=rel_path,
        message=f"Saved solution to '{rel_path}' ({status}).",
    )
