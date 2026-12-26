# Password Rotation Assistant for 1Password

A free, independent Chrome side panel for Windows that helps you work through saved logins, starting with the website you have open.

**Developer preview.** The helper can modify a selected 1Password login. Start with a disposable account. The offline test suite replays recorded actions for Reddit, GitHub and Adobe. Those tests do not establish that live password changes work on all three sites.

[Installation and limitations](ROTATION.md) ? [Website coverage](ROTATION-SITES.md) ? [Development plan](ROTATION-PLAN.md)

## Help add website support

A useful first contribution is a description of one unfamiliar step. Read [Contributing](CONTRIBUTING.md) or open a [website compatibility report](https://github.com/corrin/op-cleanup/issues/new?template=website.yml). Keep recordings, credentials and logs private.

## Licence

This project is licensed under the [GNU General Public License version 3 only](LICENSE) (`GPL-3.0-only`). Third-party dependencies retain their own licences. Donations are optional.

## Original 1Password cleanup tools

Set up once: `py -3.12 -m venv .venv` then `.venv\Scripts\python -m pip install -r requirements.txt`.

`data\` holds the inventory, DNS results, reports and completed CSV files; `export\` holds a 1PUX export while it is needed. Both are git-ignored because they hold private account data, and the repo is public: check `git status` before committing.

From this project directory, run `.venv\Scripts\python audit.py` to rebuild both reports from local data. Run `Review.cmd` to refresh the inventory and DNS checks and open the report. The refresh requires 1Password authorization and sends domain names to the DNS resolver.

`Review.cmd` also reads Login and Password items to compare passwords. Passwords stay in memory; `inventory.json` stores only a same-password label, the lowest item ID sharing that password. The report's Keep, Delete and Decide flags group copies of one account per site, including URL-less items matched by title (for example "Ebay" to ebay.com). Rules and tests are in `dupes.py` and `test_dupes.py`; run `.venv\Scripts\python -m unittest test_dupes`.

For real password dates, export each account as 1PUX from the 1Password app (sidebar ellipsis > Export) into `export\`, run `.venv\Scripts\python audit.py fetch history dns`, then delete the export. The history step also compares current passwords from the export, so `passwords` (a second read of the vault) is only needed without one. A later refresh without `history` drops the dates, because `fetch` rebuilds the inventory. The file holds every password in plain text. The step keeps only each item's password-set date and the IDs of copies holding a password it replaced.

Run `.venv\Scripts\python tag_results.py --count` for live read-only counts. See [Tag results](Tag-results.md) for the importer.
