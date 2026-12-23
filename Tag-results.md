# Import recorded results into 1Password

Use Python 3.12 and the signed-in 1Password CLI. Copy results-template.csv to `$HOME\op-cleanup\results.csv`. Include only independently recorded outcomes, one per item. Leave unchecked items out. The importer never tries a login.

| Column | Value |
| --- | --- |
| item_id | 26-character 1Password item ID from the local inventory |
| result | Login succeeded, Login failed, or Automated check was unsuccessful |
| checked_at | Time of the check with offset, such as 2026-12-22T11:45:00+13:00 |

Use UTF-8. Do not include passwords, usernames or additional columns. The CSV is input only. No database or progress file is created.

Run in PowerShell from this folder. The first command previews changes. The second applies them across accessible vaults, including shared ones.

```powershell
py -3.12 tag_results.py "$HOME\op-cleanup\results.csv"
py -3.12 tag_results.py "$HOME\op-cleanup\results.csv" --apply
```

1Password may ask for Windows Hello. Shared tags are visible to vault members. The three exact outcome tags are reserved. The importer replaces any of those on a matching Login or Password item, preserving other tags. A matching tag is skipped even if the item was edited later. A tag records a past outcome and does not guarantee current access.

The CLI replaces the entire tag list. Avoid simultaneous edits during a run. Tag writes change item modification dates. The importer checks for edits newer than the supplied outcome before changing tags and verifies writes in groups of up to 20. If a run stops, earlier edits may already have succeeded. Resolve the reported issue and rerun the same file. Do not change a check time to bypass a conflict.

Run offline tests with `py -3.12 -m unittest test_tag_results`. Tests use fictional items and a simulated CLI.
