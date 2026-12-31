"""Unit and integration tests for DSA-Journey automation (runs in isolated temp dirs)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from automation.deduplicator import SubmissionIndex
from automation.git_sync import GitSafetyError, verify_repository
from automation.logger import redact_secrets
from automation.models import Submission, compute_code_hash, is_accepted_verdict
from automation.pipeline import process_submissions
from automation.platforms import get_adapter
from automation.platforms.base import (
    PlatformAuthError,
    PlatformBlockedError,
    PlatformNotSupportedError,
)
from automation.readme_generator import STATS_END, STATS_START, update_readme_stats
from automation.storage import build_filename, format_metadata_header, save_submission_file
from automation.watch_folder import load_inbox_submissions


def _init_temp_git_repo(repo_dir: Path, remote_url: str = "https://github.com/ShridharKamath1/DSA-Journey.git") -> None:
    subprocess.run(["git", "init", str(repo_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test User"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "remote", "add", "origin", remote_url], check=True, capture_output=True)


class TestModelsAndNaming(unittest.TestCase):
    def test_verdict_detection(self) -> None:
        self.assertTrue(is_accepted_verdict("Accepted"))
        self.assertTrue(is_accepted_verdict("AC"))
        self.assertTrue(is_accepted_verdict("Correct Answer"))
        self.assertFalse(is_accepted_verdict("Wrong Answer"))
        self.assertFalse(is_accepted_verdict("Time Limit Exceeded"))

    def test_filename_generation(self) -> None:
        lc = Submission(
            platform="leetcode",
            problem_id="1",
            title="Two Sum",
            language="python3",
            code="class Solution:\n    pass\n",
        )
        self.assertEqual(build_filename(lc), "0001-two-sum.py")

        cc = Submission(
            platform="codechef",
            problem_id="FLOW001",
            title="Add Two Numbers",
            language="java",
            code="class Codechef {}\n",
        )
        self.assertEqual(build_filename(cc), "flow001-add-two-numbers.java")

    def test_code_hash_ignores_crlf_and_trailing_spaces(self) -> None:
        a = "def f():   \r\n    return 1  \r\n"
        b = "def f():\n    return 1\n"
        self.assertEqual(compute_code_hash(a), compute_code_hash(b))

    def test_metadata_header_comment_prefix(self) -> None:
        java_sub = Submission(
            platform="hackerrank",
            title="Solve Me First",
            language="java",
            difficulty="Easy",
            problem_url="https://www.hackerrank.com/challenges/solve-me-first/problem",
            code="class Solution {}\n",
        )
        header = format_metadata_header(java_sub)
        self.assertIn("// Platform    : HackerRank", header)
        self.assertIn("// Difficulty  : Easy", header)


class TestSecretRedaction(unittest.TestCase):
    def test_redacts_tokens_and_cookies(self) -> None:
        with patch.dict(os.environ, {"LEETCODE_SESSION": "super_secret_session_value_123"}):
            raw = (
                "Authorization: Bearer github_pat_1234567890abcdefghijklmnop "
                "Cookie: LEETCODE_SESSION=super_secret_session_value_123; csrftoken=abc987"
            )
            redacted = redact_secrets(raw)
            self.assertNotIn("github_pat_1234567890", redacted)
            self.assertNotIn("super_secret_session_value_123", redacted)
            self.assertIn("[REDACTED]", redacted)


class TestPipelineStorageAndGitSafety(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        _init_temp_git_repo(self.repo)
        self.index_path = self.repo / "automation" / "state" / "submissions_index.json"
        self.readme_path = self.repo / "README.md"
        self.readme_path.write_text(
            f"# DSA-Journey\n\n{STATS_START}\nold\n{STATS_END}\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_end_to_end_save_index_readme_and_commit(self) -> None:
        sub = Submission(
            platform="leetcode",
            problem_id="1",
            title="Two Sum",
            language="python",
            difficulty="Easy",
            submission_id="999001",
            problem_url="https://leetcode.com/problems/two-sum/",
            code="class Solution:\n    def twoSum(self, nums, target):\n        return [0, 1]\n",
            solved_at="2026-12-31T10:00:00Z",
        )
        batch = process_submissions(
            [sub],
            repo_root=self.repo,
            index_path=self.index_path,
            readme_path=self.readme_path,
            expected_repo_slug="ShridharKamath1/DSA-Journey",
            commit=True,
            auto_push=False,
        )
        self.assertEqual(len(batch.saved_files), 1)
        expected_file = self.repo / "LeetCode" / "Python" / "0001-two-sum.py"
        self.assertTrue(expected_file.exists())
        self.assertTrue(batch.readme_updated)
        self.assertIn("Two Sum", self.readme_path.read_text(encoding="utf-8"))
        self.assertIsNotNone(batch.git_result)
        self.assertTrue(batch.git_result.committed)
        self.assertFalse(batch.git_result.pushed)

        # Duplicate detection: re-running same submission skips without new commit.
        dup_batch = process_submissions(
            [sub],
            repo_root=self.repo,
            index_path=self.index_path,
            readme_path=self.readme_path,
            expected_repo_slug="ShridharKamath1/DSA-Journey",
            commit=True,
            auto_push=False,
        )
        self.assertEqual(len(dup_batch.saved_files), 0)
        self.assertEqual(dup_batch.skipped_duplicates, 1)

    def test_no_overwrite_and_variant_saving(self) -> None:
        sub1 = Submission(
            platform="geeksforgeeks",
            title="Missing in Array",
            language="python",
            code="def missing(arr):\n    return 1\n",
        )
        sub2 = Submission(
            platform="geeksforgeeks",
            title="Missing in Array",
            language="python",
            code="def missing(arr):\n    n = len(arr) + 1\n    return n * (n + 1) // 2 - sum(arr)\n",
        )
        process_submissions(
            [sub1],
            repo_root=self.repo,
            index_path=self.index_path,
            readme_path=self.readme_path,
            commit=False,
        )
        # Without overwrite or save_variant -> skipped_existing.
        blocked = process_submissions(
            [sub2],
            repo_root=self.repo,
            index_path=self.index_path,
            readme_path=self.readme_path,
            commit=False,
        )
        self.assertEqual(blocked.skipped_existing, 1)
        self.assertEqual(len(blocked.saved_files), 0)

        # With save_variant -> saved as -v2.py.
        variant = process_submissions(
            [sub2],
            repo_root=self.repo,
            index_path=self.index_path,
            readme_path=self.readme_path,
            commit=False,
            save_variant=True,
        )
        self.assertEqual(len(variant.saved_files), 1)
        self.assertTrue(variant.saved_files[0].name.endswith("-v2.py"))

    def test_non_accepted_submission_is_skipped(self) -> None:
        wa = Submission(
            platform="codechef",
            title="Test Problem",
            language="java",
            verdict="Wrong Answer",
            code="class Main {}\n",
        )
        res = process_submissions(
            [wa],
            repo_root=self.repo,
            index_path=self.index_path,
            readme_path=self.readme_path,
            commit=False,
        )
        self.assertEqual(res.skipped_non_accepted, 1)
        self.assertEqual(len(res.saved_files), 0)

    def test_dry_run_writes_nothing(self) -> None:
        sub = Submission(
            platform="hackerrank",
            title="Solve Me First",
            language="python",
            code="def solveMeFirst(a, b):\n    return a + b\n",
        )
        res = process_submissions(
            [sub],
            repo_root=self.repo,
            index_path=self.index_path,
            readme_path=self.readme_path,
            dry_run=True,
        )
        self.assertEqual(res.dry_run_count, 1)
        self.assertFalse((self.repo / "HackerRank" / "Python" / "solve-me-first.py").exists())
        self.assertFalse(self.index_path.exists())

    def test_repo_guard_rejects_wrong_remote(self) -> None:
        other_repo = self.repo / "other"
        other_repo.mkdir()
        _init_temp_git_repo(other_repo, remote_url="https://github.com/ShridharKamath1/NOVA_V2.git")
        with self.assertRaises(GitSafetyError):
            verify_repository(repo_root=other_repo, expected_slug="ShridharKamath1/DSA-Journey")

    def test_push_failure_preserves_local_commit(self) -> None:
        # No reachable remote URL -> commit succeeds, push fails cleanly.
        sub = Submission(
            platform="codechef",
            problem_id="FLOW001",
            title="Add Two Numbers",
            language="python",
            code="print(1 + 2)\n",
        )
        with patch("automation.git_sync.push_current_branch", return_value=(False, "Authentication failed")):
            batch = process_submissions(
                [sub],
                repo_root=self.repo,
                index_path=self.index_path,
                readme_path=self.readme_path,
                expected_repo_slug="ShridharKamath1/DSA-Journey",
                commit=True,
                auto_push=True,
            )
        self.assertIsNotNone(batch.git_result)
        self.assertTrue(batch.git_result.committed)
        self.assertFalse(batch.git_result.pushed)
        self.assertIn("Authentication failed", batch.git_result.error or "")

    def test_inbox_loader_with_sidecar(self) -> None:
        inbox = self.repo / "inbox" / "LeetCode"
        inbox.mkdir(parents=True)
        (inbox / "0009-palindrome-number.py").write_text("class Solution:\n    pass\n", encoding="utf-8")
        (inbox / "0009-palindrome-number.meta.json").write_text(
            json.dumps({"title": "Palindrome Number", "difficulty": "Easy"}),
            encoding="utf-8",
        )
        items = load_inbox_submissions(inbox_dir=self.repo / "inbox")
        self.assertEqual(len(items), 1)
        sub, src_files = items[0]
        self.assertEqual(sub.platform, "leetcode")
        self.assertEqual(sub.problem_id, "9")
        self.assertEqual(sub.difficulty, "Easy")
        self.assertEqual(len(src_files), 2)


class TestPlatformAdapters(unittest.TestCase):
    def test_gfg_and_codechef_report_honest_local_only(self) -> None:
        with self.assertRaises(PlatformNotSupportedError):
            get_adapter("geeksforgeeks").fetch_accepted_submissions()
        with self.assertRaises(PlatformNotSupportedError):
            get_adapter("codechef").fetch_accepted_submissions()

    def test_hackerrank_remote_disabled_by_default_and_parses_export(self) -> None:
        adapter = get_adapter("hackerrank")
        with patch.dict(os.environ, {"HACKERRANK_ENABLE_SESSION_SYNC": "false"}):
            with self.assertRaises(PlatformNotSupportedError):
                adapter.fetch_accepted_submissions()

        with tempfile.TemporaryDirectory() as tmp:
            export_path = Path(tmp) / "hr_export.json"
            export_path.write_text(
                json.dumps(
                    {
                        "models": [
                            {
                                "id": 12345,
                                "status": "Accepted",
                                "language": "python3",
                                "code": "print('hi')\n",
                                "created_at": "2026-12-30T12:00:00Z",
                                "challenge": {
                                    "name": "Say Hello World",
                                    "slug": "py-hello-world",
                                    "difficulty_name": "Easy",
                                },
                            },
                            {
                                "id": 12346,
                                "status": "Wrong Answer",
                                "language": "python3",
                                "code": "print('bad')\n",
                                "challenge": {"name": "Skip Me", "slug": "skip-me"},
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            subs = adapter.import_from_json(export_path)
            self.assertEqual(len(subs), 1)
            self.assertEqual(subs[0].title, "Say Hello World")
            self.assertEqual(subs[0].submission_id, "12345")

    def test_leetcode_missing_cookie_and_cloudflare_detection(self) -> None:
        adapter = get_adapter("leetcode")
        with patch.dict(os.environ, {"LEETCODE_USERNAME": "alice", "LEETCODE_SESSION": ""}):
            with self.assertRaises(PlatformAuthError):
                adapter.fetch_accepted_submissions()

        fake_resp = MagicMock()
        fake_resp.status_code = 403
        fake_resp.text = "<html><title>Just a moment...</title>Cloudflare</html>"
        with patch.dict(
            os.environ,
            {"LEETCODE_USERNAME": "alice", "LEETCODE_SESSION": "dummy_cookie_value"},
        ):
            with patch("automation.platforms.leetcode.requests.Session.post", return_value=fake_resp):
                with self.assertRaises(PlatformBlockedError):
                    adapter.fetch_accepted_submissions()

    def test_leetcode_graphql_success_parses_submission(self) -> None:
        adapter = get_adapter("leetcode")
        meta_resp = MagicMock()
        meta_resp.status_code = 200
        meta_resp.json.return_value = {
            "data": {
                "recentAcSubmissionList": [
                    {"id": "555111", "title": "Two Sum", "titleSlug": "two-sum", "timestamp": "1735600000"}
                ]
            }
        }
        detail_resp = MagicMock()
        detail_resp.status_code = 200
        detail_resp.json.return_value = {
            "data": {
                "submissionDetails": {
                    "code": "class Solution:\n    def twoSum(self, nums, target):\n        return [0, 1]\n",
                    "timestamp": 1735600000,
                    "statusCode": 10,
                    "runtimeDisplay": "38 ms",
                    "memoryDisplay": "17.4 MB",
                    "lang": {"name": "python3", "verboseName": "Python3"},
                    "question": {
                        "questionFrontendId": "1",
                        "title": "Two Sum",
                        "titleSlug": "two-sum",
                        "difficulty": "Easy",
                        "topicTags": [{"name": "Array"}, {"name": "Hash Table"}],
                    },
                }
            }
        }
        with patch.dict(
            os.environ,
            {"LEETCODE_USERNAME": "alice", "LEETCODE_SESSION": "dummy_cookie_value"},
        ):
            with patch(
                "automation.platforms.leetcode.requests.Session.post",
                side_effect=[meta_resp, detail_resp],
            ):
                subs = adapter.fetch_accepted_submissions(limit=1, rate_limit_seconds=0)
        self.assertEqual(len(subs), 1)
        self.assertEqual(subs[0].problem_id, "1")
        self.assertEqual(subs[0].language, "python")
        self.assertEqual(subs[0].difficulty, "Easy")
        self.assertEqual(subs[0].runtime, "38 ms")
        self.assertEqual(subs[0].topics, ["Array", "Hash Table"])


if __name__ == "__main__":
    unittest.main()
