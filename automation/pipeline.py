"""End-to-end processing pipeline for accepted coding submissions."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from automation.config import (
    EXPECTED_REPO_SLUG,
    INDEX_FILE,
    LANGUAGES,
    PLATFORMS,
    README_FILE,
    REPO_ROOT,
)
from automation.deduplicator import SubmissionIndex
from automation.git_sync import GitSyncResult, stage_commit_and_push
from automation.models import Submission
from automation.readme_generator import update_readme_stats
from automation.storage import SaveResult, save_submission_file


@dataclass
class BatchResult:
    """Summary of processing one or more submissions."""

    saved_files: List[Path] = field(default_factory=list)
    skipped_duplicates: int = 0
    skipped_existing: int = 0
    skipped_non_accepted: int = 0
    dry_run_count: int = 0
    readme_updated: bool = False
    git_result: Optional[GitSyncResult] = None
    messages: List[str] = field(default_factory=list)


def build_commit_message(submissions: Sequence[Submission]) -> str:
    """Create a clean, descriptive conventional commit message."""
    if len(submissions) == 1:
        sub = submissions[0]
        lang = LANGUAGES[sub.language].display_name
        diff = f" ({sub.difficulty})" if sub.difficulty else ""
        return f"feat({sub.platform}): add {sub.title} [{lang}]{diff}"
    platforms = sorted({PLATFORMS[s.platform] for s in submissions})
    if len(platforms) == 1:
        key = submissions[0].platform
        return f"feat({key}): add {len(submissions)} accepted solutions"
    return f"feat(dsa): add {len(submissions)} accepted solutions ({', '.join(platforms)})"


def process_submissions(
    submissions: Sequence[Submission],
    repo_root: Path = REPO_ROOT,
    index_path: Path = INDEX_FILE,
    readme_path: Path = README_FILE,
    expected_repo_slug: Optional[str] = EXPECTED_REPO_SLUG,
    update_readme: bool = True,
    commit: bool = True,
    auto_push: bool = False,
    dry_run: bool = False,
    overwrite: bool = False,
    save_variant: bool = False,
    confirm_overwrite: Optional[Callable[[Path], bool]] = None,
    logger: Optional[logging.Logger] = None,
) -> BatchResult:
    """Validate, deduplicate, save, index, update README, and optionally commit/push."""
    log = logger or logging.getLogger("dsa_journey")
    index = SubmissionIndex(index_path=index_path)
    result = BatchResult()
    accepted_saved: List[Submission] = []

    for sub in submissions:
        if not sub.is_accepted:
            result.skipped_non_accepted += 1
            msg = f"Skipped non-accepted submission: {sub.platform}/{sub.title} ({sub.verdict})"
            result.messages.append(msg)
            log.info(msg)
            continue

        dup = index.check_duplicate(sub)
        if dup.is_duplicate and not overwrite:
            result.skipped_duplicates += 1
            msg = f"Skipped duplicate: {sub.platform}/{sub.title} — {dup.reason}"
            result.messages.append(msg)
            log.info(msg)
            continue

        save_res: SaveResult = save_submission_file(
            submission=sub,
            repo_root=repo_root,
            overwrite=overwrite,
            save_variant=save_variant,
            dry_run=dry_run,
            confirm_overwrite=confirm_overwrite,
        )
        result.messages.append(save_res.message)
        log.info(save_res.message)

        if save_res.status == "dry_run":
            result.dry_run_count += 1
            continue
        if save_res.status == "skipped_exists":
            result.skipped_existing += 1
            continue
        if not save_res.saved or save_res.file_path is None or save_res.relative_path is None:
            continue

        record = sub.to_index_record(save_res.relative_path)
        replace_path = save_res.relative_path if save_res.status == "overwritten" else None
        index.add_record(record, replace_path=replace_path)
        result.saved_files.append(save_res.file_path)
        accepted_saved.append(sub)

    if not accepted_saved:
        if dry_run and result.dry_run_count > 0:
            result.messages.append(
                f"[DRY RUN] {result.dry_run_count} solution(s) passed validation and would be saved."
            )
        return result

    # Persist index atomically before updating README / committing.
    index.save()
    files_to_stage: List[Path] = list(result.saved_files)
    if index_path.exists():
        files_to_stage.append(index_path)

    if update_readme and readme_path.exists():
        changed = update_readme_stats(index=index, readme_path=readme_path)
        result.readme_updated = changed
        if changed:
            files_to_stage.append(readme_path)
            log.info("Updated statistics section in README.md.")

    if commit:
        commit_msg = build_commit_message(accepted_saved)
        git_res = stage_commit_and_push(
            files_to_stage=files_to_stage,
            commit_message=commit_msg,
            repo_root=repo_root,
            expected_slug=expected_repo_slug,
            auto_push=auto_push,
            dry_run=dry_run,
        )
        result.git_result = git_res
        result.messages.append(git_res.message)
        if git_res.error:
            log.error("%s Details: %s", git_res.message, git_res.error)
        else:
            log.info(git_res.message)

    return result
