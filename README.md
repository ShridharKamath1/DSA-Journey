# DSA-Journey

A structured, secure, and maintainable record of my accepted Data Structures & Algorithms (DSA) solutions across **LeetCode**, **GeeksforGeeks**, **CodeChef**, and **HackerRank**, backed by a modular Python automation system.

## Supported Platforms

| Platform | Integration Status | How Solutions Are Added |
| --- | --- | --- |
| **LeetCode** | Semi-automated + Local Import | Optional GraphQL sync (`recentAcSubmissionList` + `submissionDetails`) using your own session cookies; falls back to CLI / inbox / JSON import. |
| **GeeksforGeeks** | Local Import | No official public submission-export API exists. Use CLI import, JSON batch import, or `automation/inbox/GeeksforGeeks/`. |
| **CodeChef** | Local Import | Official v1 API is discontinued/restricted and pages sit behind Cloudflare/Turnstile. Use CLI import, JSON batch import, or `automation/inbox/CodeChef/`. |
| **HackerRank** | Local Import + Export JSON | Official API is enterprise-only. Import via CLI, inbox folder, or HackerRank Account Data Export JSON. Optional cookie-auth sync exists but is **disabled by default**. |

> No platform APIs are fabricated, and no CAPTCHAs, Cloudflare challenges, or authentication controls are bypassed.

## Repository Structure

```text
DSA-Journey/
├── LeetCode/
│   ├── Python/
│   └── Java/
├── GeeksforGeeks/
│   ├── Python/
│   └── Java/
├── CodeChef/
│   ├── Python/
│   └── Java/
├── HackerRank/
│   ├── Python/
│   └── Java/
├── automation/
│   ├── cli.py                 # Unified CLI (`status`, `stats`, `import`, `inbox`, `sync`, `push`)
│   ├── config.py              # Platforms, languages, paths, environment settings
│   ├── models.py              # Submission model & code normalization/hashing
│   ├── logger.py              # Secret-redacting logger
│   ├── storage.py             # Filenames, metadata headers, no-overwrite guard
│   ├── deduplicator.py        # Duplicate detection & atomic JSON index
│   ├── git_sync.py            # Repo-guarded Git staging, commits, and pushes
│   ├── readme_generator.py    # Marker-based statistics updater
│   ├── watch_folder.py        # Drop-in inbox folder processor
│   ├── pipeline.py            # End-to-end processing pipeline
│   ├── platforms/             # Modular adapter per platform
│   ├── state/                 # Non-sensitive metadata index (`submissions_index.json`)
│   ├── inbox/                 # Local drop-in folder (ignored by Git)
│   ├── tests/                 # Isolated unittest suite
│   ├── .env.example           # Environment variable template (no secrets)
│   ├── requirements.txt       # Minimal Python dependencies
│   └── SETUP.md               # Detailed setup, PAT security, and maintenance guide
├── .gitignore
└── README.md
```

## Supported Programming Languages

- **Python** (`.py`)
- **Java** (`.java`)

Additional languages (C++, JavaScript, Go, etc.) can be added with a single entry in `automation/config.py`. See [automation/SETUP.md](automation/SETUP.md) for instructions.

## Automation Workflow

```text
Accepted Solution
  (LeetCode GraphQL / Local CLI / JSON Export / Inbox Drop-in)
        │
        ▼
  Verdict Validation (Accepted only)
        │
        ▼
  Duplicate Check (submission_id + slug/language/SHA-256 hash)
        │
        ▼
  Safe File Write (<Platform>/<Language>/<descriptive-name>.<ext>)
    • Adds structured metadata header comment
    • Refuses to overwrite existing files without confirmation
        │
        ▼
  Atomic Index Update (automation/state/submissions_index.json)
        │
        ▼
  README Statistics Update (between DSA-STATS markers)
        │
        ▼
  Repo-Guarded Git Commit & Optional Push
    • Verifies remote is ShridharKamath1/DSA-Journey
    • Stages only explicit new/updated files
    • Never logs tokens or cookies
```

## Statistics

<!-- DSA-STATS:START -->
**Total Accepted Solutions:** `0`

### Platform Breakdown

| Platform | Solutions | Primary Sync Method |
| --- | :---: | --- |
| LeetCode | 0 | GraphQL Sync (optional session cookie) + Local Import |
| GeeksforGeeks | 0 | Local Import (CLI / JSON / Inbox) |
| CodeChef | 0 | Local Import (CLI / JSON / Inbox) |
| HackerRank | 0 | Local Import / Account Export JSON (optional cookie sync disabled by default) |

### Language Breakdown

| Language | Solutions |
| --- | :---: |
| Python | 0 |
| Java | 0 |

### Recent Solutions

_No solutions recorded yet. Start solving and importing accepted solutions!_
<!-- DSA-STATS:END -->

## Setup & Usage

1. **Install dependencies** (Python 3.10+):
   ```powershell
   pip install -r automation/requirements.txt
   ```
2. **Inspect system status and platform capabilities**:
   ```powershell
   python -m automation.cli status
   ```
3. **Import an accepted solution (preview first with `--dry-run`)**:
   ```powershell
   python -m automation.cli import --platform geeksforgeeks --title "Missing in Array" --file path\to\solution.py --difficulty Easy --url "https://www.geeksforgeeks.org/problems/missing-number-in-array1416/1" --dry-run
   ```
4. **Process drop-in files from `automation/inbox/`**:
   ```powershell
   python -m automation.cli inbox --dry-run
   python -m automation.cli inbox
   ```
5. **Sync recent accepted LeetCode submissions** (requires `LEETCODE_USERNAME` and `LEETCODE_SESSION` in your local environment):
   ```powershell
   python -m automation.cli sync --platform leetcode --dry-run
   python -m automation.cli sync --platform leetcode
   ```

For **GitHub fine-grained PAT permissions**, **Windows environment variable setup**, **contribution graph verification**, **adding new languages**, and **troubleshooting**, see [automation/SETUP.md](automation/SETUP.md).
