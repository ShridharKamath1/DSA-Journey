"""Automatic README statistics section updater."""

from __future__ import annotations

from pathlib import Path

from automation.config import LANGUAGES, PLATFORMS, README_FILE
from automation.deduplicator import SubmissionIndex


STATS_START = "<!-- DSA-STATS:START -->"
STATS_END = "<!-- DSA-STATS:END -->"


def render_stats_markdown(index: SubmissionIndex) -> str:
    """Render the statistics tables and recent activity list as Markdown."""
    stats = index.get_stats()
    total = stats["total"]
    by_platform = stats["by_platform"]
    by_language = stats["by_language"]
    by_difficulty = stats["by_difficulty"]
    recent = stats["recent"]

    lines = [
        STATS_START,
        f"**Total Accepted Solutions:** `{total}`",
        "",
        "### Platform Breakdown",
        "",
        "| Platform | Solutions | Primary Sync Method |",
        "| --- | :---: | --- |",
        f"| LeetCode | {by_platform.get('leetcode', 0)} | GraphQL Sync (optional session cookie) + Local Import |",
        f"| GeeksforGeeks | {by_platform.get('geeksforgeeks', 0)} | Local Import (CLI / JSON / Inbox) |",
        f"| CodeChef | {by_platform.get('codechef', 0)} | Local Import (CLI / JSON / Inbox) |",
        f"| HackerRank | {by_platform.get('hackerrank', 0)} | Local Import / Account Export JSON (optional cookie sync disabled by default) |",
        "",
        "### Language Breakdown",
        "",
        "| Language | Solutions |",
        "| --- | :---: |",
    ]

    for lang_key, spec in LANGUAGES.items():
        lines.append(f"| {spec.display_name} | {by_language.get(lang_key, 0)} |")

    if by_difficulty:
        lines.extend(
            [
                "",
                "### Difficulty Breakdown",
                "",
                "| Difficulty | Solutions |",
                "| --- | :---: |",
            ]
        )
        ordered = ["Easy", "Medium", "Hard", "School", "Basic", "Unspecified"]
        seen = set()
        for label in ordered:
            if label in by_difficulty:
                lines.append(f"| {label} | {by_difficulty[label]} |")
                seen.add(label)
        for label, count in sorted(by_difficulty.items()):
            if label not in seen:
                lines.append(f"| {label} | {count} |")

    lines.extend(["", "### Recent Solutions", ""])
    if not recent:
        lines.append("_No solutions recorded yet. Start solving and importing accepted solutions!_")
    else:
        lines.append("| Date | Platform | Problem | Language | Difficulty | File |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for record in recent:
            date_str = str(record.get("solved_at") or "")[:10] or "—"
            platform_label = PLATFORMS.get(str(record.get("platform")), str(record.get("platform")))
            title = str(record.get("title") or "Untitled").replace("|", "\\|")
            url = record.get("problem_url")
            title_cell = f"[{title}]({url})" if url else title
            lang_key = str(record.get("language") or "")
            lang_label = LANGUAGES[lang_key].display_name if lang_key in LANGUAGES else lang_key
            diff_label = str(record.get("difficulty") or "—")
            file_path = str(record.get("file_path") or "").replace("\\", "/")
            file_cell = f"[View]({file_path})" if file_path else "—"
            lines.append(
                f"| {date_str} | {platform_label} | {title_cell} | {lang_label} | {diff_label} | {file_cell} |"
            )

    lines.append(STATS_END)
    return "\n".join(lines)


def update_readme_stats(
    index: SubmissionIndex,
    readme_path: Path = README_FILE,
) -> bool:
    """Update only the marker-bounded stats block in README.md.

    Returns True if README.md was changed, False otherwise.
    """
    if not readme_path.exists():
        return False

    content = readme_path.read_text(encoding="utf-8")
    if STATS_START not in content or STATS_END not in content:
        return False

    start_idx = content.index(STATS_START)
    end_idx = content.index(STATS_END) + len(STATS_END)
    new_block = render_stats_markdown(index)
    updated = content[:start_idx] + new_block + content[end_idx:]

    if updated == content:
        return False

    readme_path.write_text(updated, encoding="utf-8", newline="\n")
    return True
