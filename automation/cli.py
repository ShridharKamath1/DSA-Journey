"""Unified command-line interface for DSA-Journey automation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from automation.config import (
    EXPECTED_REPO_SLUG,
    INBOX_DIR,
    INDEX_FILE,
    LANGUAGES,
    PLATFORMS,
    README_FILE,
    REPO_ROOT,
    get_runtime_settings,
    normalize_platform,
)
from automation.deduplicator import SubmissionIndex
from automation.git_sync import GitSafetyError, push_current_branch, verify_repository
from automation.logger import setup_logger
from automation.models import Submission
from automation.pipeline import process_submissions
from automation.platforms import get_adapter, list_adapters
from automation.platforms.base import PlatformError, PlatformNotSupportedError
from automation.readme_generator import update_readme_stats
from automation.watch_folder import load_inbox_submissions


def _prompt_overwrite(path: Path) -> bool:
    if not sys.stdin.isatty():
        return False
    reply = input(f"File '{path.name}' already exists. Overwrite it? [y/N]: ").strip().lower()
    return reply in {"y", "yes"}


def _add_common_write_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without writing or committing.")
    parser.add_argument("--no-commit", action="store_true", help="Save files locally without running git commit.")
    parser.add_argument("--push", action="store_true", help="Push commit to origin after committing (overrides DSA_AUTO_PUSH).")
    parser.add_argument("--no-push", action="store_true", help="Do not push even if DSA_AUTO_PUSH=true.")
    parser.add_argument("--overwrite", action="store_true", help="Explicitly confirm overwriting an existing solution file.")
    parser.add_argument("--save-variant", action="store_true", help="Save a different approach as <name>-v2.<ext> instead of skipping.")
    parser.add_argument("--no-readme", action="store_true", help="Skip updating README.md statistics.")


def _resolve_push_flag(args: argparse.Namespace, default_auto_push: bool) -> bool:
    if args.no_push:
        return False
    if args.push:
        return True
    return default_auto_push


def _cmd_status(args: argparse.Namespace) -> int:
    print(f"Repository Root : {REPO_ROOT}")
    print(f"Expected Remote : {EXPECTED_REPO_SLUG}")
    try:
        verify_repository(repo_root=REPO_ROOT, expected_slug=EXPECTED_REPO_SLUG)
        print("Git Repo Guard  : OK (verified DSA-Journey)")
    except GitSafetyError as exc:
        print(f"Git Repo Guard  : WARNING - {exc}")

    settings = get_runtime_settings()
    print(f"Auto Push       : {settings['auto_push']}")
    print(f"Auto README     : {settings['auto_update_readme']}")
    print(f"Languages       : {', '.join(spec.display_name for spec in LANGUAGES.values())}")
    print("\nPlatform Capabilities:")
    for adapter in list_adapters().values():
        caps = adapter.capabilities()
        print(f"  - {caps.display_name}: [{caps.sync_mode}] {caps.notes}")
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    index = SubmissionIndex(index_path=INDEX_FILE)
    stats = index.get_stats()
    print(f"Total Accepted Solutions: {stats['total']}")
    print("\nBy Platform:")
    for key, label in PLATFORMS.items():
        print(f"  {label:<15}: {stats['by_platform'].get(key, 0)}")
    print("\nBy Language:")
    for key, spec in LANGUAGES.items():
        print(f"  {spec.display_name:<15}: {stats['by_language'].get(key, 0)}")
    if stats["by_difficulty"]:
        print("\nBy Difficulty:")
        for diff, count in sorted(stats["by_difficulty"].items()):
            print(f"  {diff:<15}: {count}")
    return 0


def _cmd_readme(args: argparse.Namespace) -> int:
    index = SubmissionIndex(index_path=INDEX_FILE)
    changed = update_readme_stats(index=index, readme_path=README_FILE)
    print("README.md updated." if changed else "README.md is already up to date.")
    return 0


def _cmd_import(args: argparse.Namespace) -> int:
    logger = setup_logger()
    settings = get_runtime_settings()
    code_path = Path(args.file)
    if not code_path.exists():
        logger.error("Source file not found: %s", code_path)
        return 1
    code = code_path.read_text(encoding="utf-8")
    language = args.language or code_path.suffix
    topics = [t.strip() for t in (args.topics or "").split(",") if t.strip()]

    submission = Submission(
        platform=args.platform,
        title=args.title,
        language=language,
        code=code,
        verdict=args.verdict,
        problem_id=args.problem_id,
        problem_slug=args.slug,
        problem_url=args.url,
        difficulty=args.difficulty,
        submission_id=args.submission_id,
        solved_at=args.solved_at,
        runtime=args.runtime,
        memory=args.memory,
        topics=topics,
        notes=args.notes,
        source_method="local_import",
    )

    batch = process_submissions(
        [submission],
        update_readme=bool(settings["auto_update_readme"]) and not args.no_readme,
        commit=not args.no_commit,
        auto_push=_resolve_push_flag(args, bool(settings["auto_push"])),
        dry_run=args.dry_run,
        overwrite=args.overwrite,
        save_variant=args.save_variant,
        confirm_overwrite=_prompt_overwrite if not args.overwrite and not args.save_variant else None,
        logger=logger,
    )
    if batch.git_result and batch.git_result.error:
        return 1
    return 0


def _cmd_import_json(args: argparse.Namespace) -> int:
    logger = setup_logger()
    settings = get_runtime_settings()
    json_path = Path(args.json_file)
    if not json_path.exists():
        logger.error("JSON file not found: %s", json_path)
        return 1

    adapter = get_adapter(args.platform)
    try:
        submissions = adapter.import_from_json(json_path)
    except (ValueError, KeyError, OSError) as exc:
        logger.error("Failed to parse JSON import file: %s", exc)
        return 1

    if not submissions:
        logger.info("No accepted submissions found in %s.", json_path)
        return 0

    batch = process_submissions(
        submissions,
        update_readme=bool(settings["auto_update_readme"]) and not args.no_readme,
        commit=not args.no_commit,
        auto_push=_resolve_push_flag(args, bool(settings["auto_push"])),
        dry_run=args.dry_run,
        overwrite=args.overwrite,
        save_variant=args.save_variant,
        logger=logger,
    )
    logger.info(
        "Summary: saved=%d, duplicates=%d, existing=%d, dry_run=%d",
        len(batch.saved_files),
        batch.skipped_duplicates,
        batch.skipped_existing,
        batch.dry_run_count,
    )
    if batch.git_result and batch.git_result.error:
        return 1
    return 0


def _cmd_inbox(args: argparse.Namespace) -> int:
    logger = setup_logger()
    settings = get_runtime_settings()
    entries = load_inbox_submissions(inbox_dir=INBOX_DIR, platform_filter=args.platform)
    if not entries:
        logger.info("No solution files found in %s.", INBOX_DIR)
        return 0

    submissions = [sub for sub, _ in entries]
    batch = process_submissions(
        submissions,
        update_readme=bool(settings["auto_update_readme"]) and not args.no_readme,
        commit=not args.no_commit,
        auto_push=_resolve_push_flag(args, bool(settings["auto_push"])),
        dry_run=args.dry_run,
        overwrite=args.overwrite,
        save_variant=args.save_variant,
        logger=logger,
    )

    if args.clean_inbox and not args.dry_run and batch.saved_files:
        saved_names = {p.name for p in batch.saved_files}
        for sub, src_files in entries:
            # Only remove inbox files that were actually processed without errors.
            if not batch.git_result or not batch.git_result.error:
                for src in src_files:
                    try:
                        src.unlink(missing_ok=True)
                    except OSError:
                        pass
        logger.info("Cleaned processed files from inbox (%d saved).", len(saved_names))

    if batch.git_result and batch.git_result.error:
        return 1
    return 0


def _cmd_sync(args: argparse.Namespace) -> int:
    logger = setup_logger()
    settings = get_runtime_settings()
    target_keys: List[str]
    if args.platform.lower() == "all":
        target_keys = list(PLATFORMS.keys())
    else:
        target_keys = [normalize_platform(args.platform)]

    collected: List[Submission] = []
    had_fatal_error = False

    for key in target_keys:
        adapter = get_adapter(key)
        caps = adapter.capabilities()
        if args.platform.lower() == "all" and not caps.supports_remote_sync:
            logger.info("Skipping %s (local import only).", caps.display_name)
            continue
        try:
            fetched = adapter.fetch_accepted_submissions(
                limit=args.limit,
                rate_limit_seconds=float(settings["rate_limit_seconds"]),
                timeout=int(settings["request_timeout"]),
            )
            logger.info("Fetched %d accepted submission(s) from %s.", len(fetched), caps.display_name)
            collected.extend(fetched)
        except PlatformNotSupportedError as exc:
            if args.platform.lower() == "all":
                logger.info("Skipping %s: %s", caps.display_name, exc)
            else:
                logger.warning("%s", exc)
                had_fatal_error = True
        except PlatformError as exc:
            logger.error("%s sync failed: %s", caps.display_name, exc)
            had_fatal_error = True

    if collected:
        batch = process_submissions(
            collected,
            update_readme=bool(settings["auto_update_readme"]) and not args.no_readme,
            commit=not args.no_commit,
            auto_push=_resolve_push_flag(args, bool(settings["auto_push"])),
            dry_run=args.dry_run,
            overwrite=args.overwrite,
            save_variant=args.save_variant,
            logger=logger,
        )
        if batch.git_result and batch.git_result.error:
            return 1

    return 1 if had_fatal_error else 0


def _cmd_push(args: argparse.Namespace) -> int:
    logger = setup_logger()
    ok, msg = push_current_branch(repo_root=REPO_ROOT, expected_slug=EXPECTED_REPO_SLUG)
    if ok:
        logger.info(msg)
        return 0
    logger.error("Push failed: %s", msg)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dsa-journey",
        description="Secure automated coding-practice-to-GitHub synchronization tool.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Inspect repository guard, settings, and platform capabilities.")
    p_status.set_defaults(func=_cmd_status)

    p_stats = sub.add_parser("stats", help="Display accepted solution statistics.")
    p_stats.set_defaults(func=_cmd_stats)

    p_readme = sub.add_parser("readme", help="Regenerate README.md statistics section.")
    p_readme.set_defaults(func=_cmd_readme)

    p_import = sub.add_parser("import", help="Import a single accepted solution file.")
    p_import.add_argument("--platform", required=True, help="leetcode | geeksforgeeks | codechef | hackerrank")
    p_import.add_argument("--title", required=True, help="Problem title (e.g., 'Two Sum').")
    p_import.add_argument("--file", required=True, help="Path to solution source file.")
    p_import.add_argument("--language", help="Language override (defaults to file extension).")
    p_import.add_argument("--problem-id", help="Optional problem number or code (e.g., '1' or 'FLOW001').")
    p_import.add_argument("--slug", help="Optional URL slug override.")
    p_import.add_argument("--url", help="Problem URL.")
    p_import.add_argument("--difficulty", help="Difficulty (e.g., Easy, Medium, Hard).")
    p_import.add_argument("--verdict", default="Accepted", help="Verdict (only Accepted solutions are saved).")
    p_import.add_argument("--submission-id", help="Optional platform submission ID.")
    p_import.add_argument("--solved-at", help="Optional ISO-8601 solved timestamp.")
    p_import.add_argument("--runtime", help="Optional runtime note (e.g., '42 ms').")
    p_import.add_argument("--memory", help="Optional memory note (e.g., '16.5 MB').")
    p_import.add_argument("--topics", help="Comma-separated topic tags.")
    p_import.add_argument("--notes", help="Optional approach notes.")
    _add_common_write_flags(p_import)
    p_import.set_defaults(func=_cmd_import)

    p_json = sub.add_parser("import-json", help="Import accepted solutions from a JSON export file.")
    p_json.add_argument("--platform", required=True, help="Platform key or alias.")
    p_json.add_argument("json_file", help="Path to JSON file.")
    _add_common_write_flags(p_json)
    p_json.set_defaults(func=_cmd_import_json)

    p_inbox = sub.add_parser("inbox", help="Process dropped solution files from automation/inbox/.")
    p_inbox.add_argument("--platform", help="Optional single platform filter.")
    p_inbox.add_argument("--clean-inbox", action="store_true", help="Delete processed files from inbox after saving.")
    _add_common_write_flags(p_inbox)
    p_inbox.set_defaults(func=_cmd_inbox)

    p_sync = sub.add_parser("sync", help="Fetch accepted solutions remotely (where supported & configured).")
    p_sync.add_argument("--platform", default="all", help="Platform key or 'all'.")
    p_sync.add_argument("--limit", type=int, default=20, help="Maximum recent submissions to inspect.")
    _add_common_write_flags(p_sync)
    p_sync.set_defaults(func=_cmd_sync)

    p_push = sub.add_parser("push", help="Retry pushing existing local commits to origin.")
    p_push.set_defaults(func=_cmd_push)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, GitSafetyError) as exc:
        logger = setup_logger()
        logger.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        print("\nAborted by user.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
