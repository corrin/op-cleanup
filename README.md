# 1Password cleanup

Keep the inventory, reports and completed CSV files in `$HOME\op-cleanup`. They contain private account metadata. The audit loads its Python dependencies from the existing `lib` folder there or from the Python environment.

From this project directory, run `py -3.12 audit.py` to rebuild both reports from local data. Run `Review.cmd` to refresh the inventory and DNS checks and open the report. The refresh requires 1Password authorization and sends domain names to the DNS resolver.

`Review.cmd` also reads Login and Password items to compare passwords. Passwords stay in memory; `inventory.json` stores only a same-password label, the lowest item ID sharing that password. The report's Keep, Delete and Decide flags group copies of one account per site, including URL-less items matched by title (for example "Ebay" to ebay.com). Rules and tests are in `dupes.py` and `test_dupes.py`; run `py -3.12 -m unittest test_dupes`.

For real password dates, export each account as 1PUX from the 1Password app (sidebar ellipsis > Export) into `$HOME\op-cleanup`, run `py -3.12 audit.py fetch passwords history dns`, then delete the export. A later refresh without `history` drops the dates, because `fetch` rebuilds the inventory. The file holds every password in plain text. The step keeps only each item's password-set date and the IDs of copies holding a password it replaced.

Run `py -3.12 tag_results.py --count` for live read-only counts. See [Tag results](Tag-results.md) for the importer.
