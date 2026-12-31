# Drop-In Inbox Folder

All files dropped in subdirectories of `automation/inbox/` are **ignored by Git**.

Place accepted solution files here and run:

```powershell
python -m automation.cli inbox --dry-run
python -m automation.cli inbox
```

Expected layout:

```text
automation/inbox/
├── LeetCode/
│   ├── 0001-two-sum.py
│   └── 0001-two-sum.meta.json   (optional)
├── GeeksforGeeks/
│   └── missing-in-array.java
├── CodeChef/
│   └── FLOW001.py
└── HackerRank/
    └── solve-me-first.py
```

Example optional `.meta.json` sidecar:

```json
{
  "title": "Two Sum",
  "problem_id": "1",
  "problem_url": "https://leetcode.com/problems/two-sum/",
  "difficulty": "Easy",
  "verdict": "Accepted",
  "topics": ["Array", "Hash Table"],
  "runtime": "42 ms",
  "memory": "17.8 MB"
}
```
