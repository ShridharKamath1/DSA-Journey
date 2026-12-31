# DSA-Journey Automation — Setup, Security & Maintenance Guide

This guide covers safe credential setup, daily workflow, platform limitations, adding future languages, and troubleshooting.

---

## 1. Prerequisites

- Python **3.10+** (verified on Python 3.11.9)
- Git (verified on Git 2.56.1)
- Local clone at `D:\Coding-Practice\DSA-Journey` pointing to `https://github.com/ShridharKamath1/DSA-Journey.git`

Install dependencies:

```powershell
cd D:\Coding-Practice\DSA-Journey
pip install -r automation/requirements.txt
```

Verify repository safety guard and settings:

```powershell
python -m automation.cli status
```

---

## 2. GitHub Authentication & Security (Least Privilege)

### Option A (Recommended): Windows Git Credential Manager
Use Git's built-in credential manager so no personal access token sits in plain environment variables or files.

### Option B: Fine-Grained Personal Access Token (Repository-Scoped)
If you prefer a Personal Access Token, create a **Fine-grained PAT** on GitHub (**Settings → Developer settings → Personal access tokens → Fine-grained tokens**) with:

- **Repository access:** *Only select repositories* → select **only `ShridharKamath1/DSA-Journey`**
- **Repository permissions:**
  - **Metadata:** `Read-only` (required baseline permission by GitHub)
  - **Contents:** `Read and write` (required to push commits and update solution files / `README.md`)
- **Do NOT grant:** Administration, Workflows, Secrets, Issues, Pull Requests, Organization permissions, or access to any other repository.

Store it safely in your **Windows User Environment Variable** (never in source code, Git config, or remote URLs):

```powershell
[Environment]::SetEnvironmentVariable("GITHUB_TOKEN", "github_pat_YOUR_TOKEN_HERE", "User")
```

When pushing, `automation/git_sync.py` passes the token via a temporary `GIT_ASKPASS` script that reads `%GITHUB_TOKEN%` at runtime and deletes the helper script immediately after the push completes. The token is **never** written to disk, command-line arguments, `.git/config`, or logs.

### Enabling Auto-Push
By default, `DSA_AUTO_PUSH` is `false` so every commit stays local until you explicitly approve pushing:

- One-time push: `python -m automation.cli push`
- Single command with push: add `--push` (e.g., `python -m automation.cli inbox --push`)
- Always push after commit: set `DSA_AUTO_PUSH=true` in your Windows User Environment Variables or untracked `automation/.env`.

### Contribution Graph Eligibility
GitHub counts commits toward your contribution graph when:
1. Your Git commit email matches a verified email on your GitHub account.
   Current local global config: `ShridharKamath1 <shridharkamath05@gmail.com>`.
2. Commits are made on the repository's default branch (`main`).

---

## 3. Platform-Specific Integration & Limitations

| Platform | Automated Remote Sync? | Details & Recommended Workflow |
| --- | --- | --- |
| **LeetCode** | **Optional (Cookie Auth)** | Public GraphQL `recentAcSubmissionList` returns at most the last 20 AC submissions **without source code**. To fetch source code, runtime, memory, and difficulty, set `LEETCODE_USERNAME`, `LEETCODE_SESSION`, and optionally `LEETCODE_CSRFTOKEN` locally. Cookies expire periodically and Cloudflare may block scripted requests (403/429). If blocked, use local/inbox/JSON import. |
| **GeeksforGeeks** | **No** | No official public API exists for exporting personal submissions. Use `import`, `import-json`, or `automation/inbox/GeeksforGeeks/`. |
| **CodeChef** | **No** | Official v1 API is discontinued/restricted; submission pages are protected by login walls and Cloudflare/Turnstile. Use `import`, `import-json`, or `automation/inbox/CodeChef/`. |
| **HackerRank** | **Local + Export JSON (Opt-in Cookie Sync Disabled)** | Official API is enterprise-only (*HackerRank for Work*). Use `import`, `import-json` (supports HackerRank Account Data Export JSON `{"models": [...]}`), or `automation/inbox/HackerRank/`. Opt-in session sync exists (`HACKERRANK_ENABLE_SESSION_SYNC=true` + `HACKERRANK_SESSION`) but is disabled by default because the `/rest/contests/master/submissions` endpoint is undocumented and brittle. |

### Setting LeetCode Cookies Securely (Optional)
1. Log into LeetCode in your browser.
2. Open DevTools (`F12`) → **Application** → **Cookies** → `https://leetcode.com`.
3. Copy `LEETCODE_SESSION` and `csrftoken`.
4. Store them in Windows User Environment Variables (or an untracked `automation/.env` file):
   ```powershell
   [Environment]::SetEnvironmentVariable("LEETCODE_USERNAME", "your_username", "User")
   [Environment]::SetEnvironmentVariable("LEETCODE_SESSION", "your_session_value", "User")
   [Environment]::SetEnvironmentVariable("LEETCODE_CSRFTOKEN", "your_csrf_value", "User")
   ```
5. Open a new PowerShell window and run:
   ```powershell
   python -m automation.cli sync --platform leetcode --dry-run
   ```

> Never share, paste into Git, or commit session cookies. `automation/logger.py` automatically redacts cookie/token values from console output and `automation/logs/dsa_journey.log`.

---

## 4. Common Usage Commands

### Import a Single Solution
```powershell
python -m automation.cli import `
  --platform codechef `
  --title "Add Two Numbers" `
  --problem-id "FLOW001" `
  --difficulty "Beginner" `
  --url "https://www.codechef.com/problems/FLOW001" `
  --file "C:\path\to\FLOW001.py"
```

### Batch Import from JSON
```powershell
python -m automation.cli import-json --platform hackerrank path\to\export.json --dry-run
python -m automation.cli import-json --platform hackerrank path\to\export.json
```

### Drop-In Inbox Processing
1. Put accepted files into `automation/inbox/<Platform>/` (with optional `<name>.meta.json` sidecar).
2. Preview and process:
   ```powershell
   python -m automation.cli inbox --dry-run
   python -m automation.cli inbox --clean-inbox
   ```

### Handling Existing Files (No-Overwrite Protection)
- **Identical code (duplicate):** Automatically skipped.
- **Different code for same problem & language:** Skipped by default so your existing solution is never overwritten.
  - Pass `--save-variant` to save it alongside as `<name>-v2.<ext>`.
  - Pass `--overwrite` (or answer `y` at the interactive prompt) to explicitly replace it.

### Note on Java Filenames
Archived Java files use consistent descriptive slug filenames (e.g., `0001-two-sum.java`) so solutions stay aligned across languages. When compiling locally with `javac`, rename or copy the file to match its public class name (e.g., `Solution.java`).

---

## 5. Adding Future Programming Languages

To add a new language (for example, C++ or JavaScript):

1. Open `automation/config.py`.
2. Add a `LanguageSpec` entry to `LANGUAGES`:
   ```python
   "cpp": LanguageSpec(
       key="cpp",
       folder="CPP",
       display_name="C++",
       extension=".cpp",
       comment_prefix="// ",
       aliases=("c++", "cpp14", "cpp17", "cpp20"),
   ),
   ```
3. Create the matching folders (e.g., `LeetCode/CPP/.gitkeep`, `GeeksforGeeks/CPP/.gitkeep`, etc.) — `storage.py` also creates them automatically when saving the first solution.
4. Run `python -m automation.cli readme` to include the new language in the README breakdown table.

---

## 6. Maintenance & Troubleshooting

- **Expired LeetCode cookie (HTTP 401/403 or empty `submissionDetails`):** Refresh `LEETCODE_SESSION` and `LEETCODE_CSRFTOKEN` from your browser.
- **Cloudflare / HTTP 429 block:** Wait before retrying or use `automation/inbox/` / `import`. Do not reduce `DSA_RATE_LIMIT_SECONDS` below `1.5`.
- **Git push failed (network or auth error):** Your file and local commit are safe. Fix the network/credential issue and retry with:
  ```powershell
  python -m automation.cli push
  ```
- **Corrupted or out-of-sync README stats:** Run `python -m automation.cli readme`.
- **Run automated tests:**
  ```powershell
  python -m unittest discover -s automation/tests -v
  ```
