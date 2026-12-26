# Password Rotation Assistant for 1Password

Source and licence ? [corrin/op-cleanup](https://github.com/corrin/op-cleanup) ? [GPL-3.0-only](LICENSE)

The [product brief](ROTATION-BRIEF.md) defines the daily target and acceptance criteria. This guide covers the current preview.

Change passwords on sites you use, starting with the site you’re on. Use 1Password to generate and save each new password. This free, independent Chrome side panel runs on Windows. This preview works alongside the official 1Password extension. It is unaffiliated with 1Password. Donations are optional and unlock no features.

## Install

1. Install Chrome, Python 3.12 with the Windows Python launcher, 1Password for Windows and the official [1Password browser extension](https://support.1password.com/getting-started-browser/). Sign in and enable SDK integration in the desktop app's Developer settings.
2. Extract the release to a permanent folder you control. Open `chrome://extensions`, enable Developer mode, click **Load unpacked**, select the `rotation` folder and copy its extension ID.
3. In PowerShell at the extracted folder, run the command below with the copied ID and your 1Password account name. Use your own account name, never a password or token.

```powershell
.\rotation-setup.ps1 -ExtensionId 'paste-the-32-letter-id' -Account 'your-account-name'
```

4. Open Password Rotation Assistant to request access automatically. Sign in or unlock 1Password if prompted. Approve the desktop prompt only if you initiated it. [Desktop authorization](https://www.1password.dev/sdks/concepts) grants temporary account-wide access. Review the helper before approving it. Loading the queue reads vaults and item overviews. Starting a Reddit change allows the helper to read and edit the selected login.

The installer creates or reuses a local Python environment, installs pinned dependencies and registers one native messaging host for the current Windows user and extension ID. If Chrome cannot connect, check the ID, account name, desktop integration and installation path. Rerun setup if you move the folder or switch accounts. Reconnect if authorization expires.

## Rotate

Opening the panel loads one live queue across all accessible vaults in the account. Each vault’s active count must match its returned inventory before the panel displays any logins. The panel requires Chrome tab access for the current host and port. The current site’s eligible logins move ahead of the saved sort order. The current site stays ahead of unrelated selections. A failed or incomplete load stops the session. A successful empty account shows zero logins.

The public setup loads active logins and website-linked password items. A private account-specific `<scope>.rotation.json` can supply cleanup batch IDs. Archived items in that batch appear only when their saved website matches the active tab. They open the site's password settings like other entries. 1Password may not offer autofill for archived items. The queue does not use visit history.

Matching uses 1Password website fields. Never-fill fields are ignored, exact hosts must match and site-wide fields use the helper’s public suffix data. Open site uses the complete saved HTTP or HTTPS address, including port, path, query and fragment. Site-specific automation uses its reviewed settings page. Cross-domain associations private to the official extension are unavailable.

**Change password** on Reddit requires an existing signed-in session with a username matching the selected login. Keep the settings tab active and the panel open. The helper uses the 1Password SDK to generate a password and add a concealed **Pending Reddit password** field to the same login. The extension fills and submits the Reddit dialog once. After Reddit confirms success the helper replaces the password and removes the temporary field in one update. If interrupted, keep the session open. Check which password works before removing the pending field. The panel watches for a fresh sign-in. Signing out and signing in are manual.

Archived items require an active-item check before navigation. If the item is still archived, the panel stays on the current tab. After restoring it in the desktop app, retry to recheck the same item. A private configuration can designate one archived Reddit login by vault and item ID for **Unarchive and change password**. This opt-in operation reads that item into helper memory, passes the original item JSON with state ACTIVE to the CLI, then checks the same item’s active status through the SDK. This is an undocumented CLI operation. Even a successful edit can erase the username, notes and other fields. The public setup has no designated item. Adobe assistance requests access on Adobe subdomains to follow authentication redirects. It opens an unambiguous Change button and looks for English status messages. After success it checks the item edit time once and watches the same tab for a fresh password sign-in. Other sites offer **Open site** for manual changes without automatic verification.

Verification looks for a password form submission followed by a visible sign-out control on the destination origin in that tab. It cannot prove the exact account or credential used. Unsupported forms, missing evidence or an interrupted attempt leave the login unverified. Keep your session open if a change is uncertain and check 1Password history. Changing the first login stops its monitor.

**Login queue** contains sorting, filters and search. **Review related logins** compares entries across vaults by site. Compare the item IDs in 1Password before hiding a duplicate. Restore via **Login queue → Duplicate**. Grouping never writes to 1Password. Edited dates include non-password edits.

Use **All** to revisit completed or skipped items. **Needs attention** includes private problem reports. On Adobe, Chrome may ask for optional access to account.adobe.com when starting a change. With approval the assistant checks the security page for a unique Password section Change button, opens it and looks for English prompts, warnings and success messages. On Adobe, use 1Password for sign-in, generation and saving. You approve the change on Adobe. After a success message, the assistant checks the selected login’s modification time once. An edit alone cannot prove that a password changed. If monitoring stops, check Adobe and 1Password before retrying. Disconnect before leaving your computer. 1Password controls authorization expiry. The panel clears its queue on disconnect or an authorization error. Previously loaded titles can remain visible until the next helper request or until the panel closes.

## Privacy and removal

There is no analytics or inventory upload. The Windows helper stores your account name and host configuration under `%LOCALAPPDATA%\RotationAssistant`. The panel receives vault identifiers, item IDs, titles, saved web addresses and modification dates while connected. During Reddit rotation, the helper receives the Reddit username and passes both passwords over native messaging to the panel and the isolated script in the selected settings document. Reddit receives them through its form. The extension does not persist or log password values. Chrome local storage retains an account hash, vault and item identifiers, progress, verification dates, reason codes, selected site origins and sort preferences until removal. These are local metadata, not encrypted vault storage.

Opening a site contacts that site. Choosing **Open public draft on GitHub** sends the previewed domain, issue category and extension version to GitHub in the URL, which may also appear in browser history. GitHub receives normal request metadata. Submission is a separate action under your public GitHub identity. Avoid private sites and sensitive details. Use **Keep private** to record a local issue instead. Manage published issues on [GitHub](https://github.com/corrin/op-cleanup/issues).

Remove the extension in Chrome to clear progress. Run `.\rotation-setup.ps1 -Remove` to unregister the helper and remove its configuration. This leaves the project folder and Python environment intact.

## Maintaining the catalogue

Review each report before adding an exact hostname to `rotation/sites.json`. Use a status of Supported, Partial, Manual, Unsupported or Passwordless, a plain-text note. For documented destinations use settingsUrl and signInUrl within the same domain. These routes do not control login eligibility. Record a public source where available. Unknown sites use the standard change-password location. Unsupported sites remain accessible through the filter. Ship reviewed changes with an extension release. Never include user details, query parameters, redirects or per-account paths.

## Local diagnostics

### Offline control regression

Run `.venv\Scripts\python rotation_entry.py` to classify the latest local GitHub, Adobe and Reddit entry observations without contacting the sites. Missing observations, unexpected destinations, missing controls and script failures produce a nonzero exit. Use `--observe github`, `--observe adobe` or `--observe reddit` only for a deliberate refresh of one public entry page. This saves document hosts, statuses, control types and failure categories locally. It does not sign in or record field values.

Run `.venv\Scripts\python test_recorded_forms.py --fetch` once for the pinned upstream GitHub and Reddit HTML samples. Run `.venv\Scripts\python -m unittest test_recorded_forms` offline to check field roles, marker placement and button readiness. Playwright trial clicks do not submit. The Reddit cases also run the extension's sign-in and settings detection functions. The saved settings fragment lacks the surrounding modal and account identity, so a passing test requires the extension to stop. Neither check proves an account was changed.

Use `.venv\Scripts\python offline_batch.py inspect FILE.json` to check a private recording before import. It reports how many actions have a matching field-role combination on a different site in the same evidence category, how many whole sequences match, and how often recorded alternatives are available. Chrome Recorder JSON supports an offline action sequence. Video is unsupported.

For a Chrome export, run `offline_batch.py inspect FILE.json`, then `offline_batch.py import FILE.json`. The importer compares the two identifiers, current and initial values, confirmation and replacement values, and checks that the replacement differs from the initial value. Both login submissions must have a navigation to a different host or path from the initial entry. Both sign-out clicks must have navigation events. Keep the original private. SQLite retains only the hostname, source step numbers and control roles for accepted sequences.

Use `offline_batch.py rebuild` to recompile registered Chrome files and compare the derived sequence IDs with the ledger. Keep the original files at the registered paths. New recordings use a new folder. A missing or changed sequence fails the source check. Importing another file registers it for daily regression without a site-specific test script. The ledger stores local paths, sequence IDs and semantic events. It excludes the raw field values.

`offline_batch.py benchmark` runs at least 2,000 imports, cycling through the registered sources. The count measures offline compilation throughput. Distinct websites and full browser runs require separate measurements.

The daily run rechecks source files and replays each imported sequence once with disposable markers in an offline browser. `SEQUENCE_PASS` covers the recorded path through the controls. It contributes zero rotations. A navigation event cannot prove the server accepted a password, invalidated a session or rejected the former password. Unobserved branches remain untested.

`rotation_patterns.Observer` records an instrumented Playwright QA session. Create one observer per run with a private path, site label and unique run ID. Wrap each action with `observe(button, fields, perform, outcome)`. Supply the button locator, participating field locators, a callable that performs the action and waits for the resulting screen, and the resulting message or navigation locator. Pass other observed button locators as `alternatives=` when available. The driver receives the controls in sorted order and the model checks its choice against the recorded edge. Use a fresh context for verification. Keep registration separate. The observer writes `observations/1` JSON containing control descriptions, result text, context numbers and elapsed milliseconds. Keep these files outside Git. Labels and results can reveal private data. This requires QA instrumentation and does not capture arbitrary manual browsing.

`offline_batch.py import FILE.json` compiles the observations into a `rotation/1` control sequence and checks the entire route before adding it to SQLite. A normalized package is also accepted directly. Importing identical data twice is safe. A changed recording needs a distinct run ID. Use `offline_batch.py audit` to validate all imported recordings. The observations/1 compiler recognises a limited English vocabulary. It requires observed change success, a fresh context, rejection of the previous value, successful verification and sign-out. Unknown actions or missing results stop import.

Use `.venv\Scripts\python offline_batch.py run` for the local daily check and `.venv\Scripts\python offline_batch.py report` for counts and gaps. The ledger lives in `%LOCALAPPDATA%\RotationAssistant\offline`. It maps 15 disposable local identities to each imported trace. Test values are protected with Windows DPAPI. A pending value after an ambiguous interruption excludes that identity from subsequent runs.

The browser displays inert controls derived from the recorded roles. A control pass tests state transitions and bookkeeping only. It cannot establish website compatibility, visual fidelity, generalisation or live rotation. Missing response branches stop the individual test. The standalone stress test uses a temporary ledger and contributes no daily results.

Each scheduled run also tests the pinned offline forms. The report separates `FORM_PASS` checks from `CONTROL_PASS` cases. A missing sample yields `UNRECORDED` and an incomplete batch. Each simulated transition in SQLite's `steps` table references the zero-based event index in the recording for that attempt. Form tests never contribute to the daily total.

### Live Toolshop check

Run `.venv\Scripts\python toolshop_live.py` once from the source folder. This includes the SDK check. Approve Rotation Assistant SDK check in 1Password. The live test registers a disposable account on Practice Software Testing with fictional details and a random example.com address. It uses an isolated Playwright browser and the helper's actual password staging and save functions. It checks the old and saved passwords in a fresh browser session, then signs out. It removes the temporary vault item but leaves the disposable account on Toolshop.

Find the private videos in `%LOCALAPPDATA%\RotationAssistant\captures\<run ID>`. Filter the helper log by the same attempt ID for the step outcomes and HTTP statuses. The videos can show account details. A failed run can leave partial videos. This test covers neither the Chrome side panel nor the 1Password toolbar.

### Chrome capture check

Keep the sanitized Network HAR and Recorder JSON from Chrome DevTools in a private, unsynced directory outside this repository. Even sanitized exports can include personal data or typed values.

```powershell
.venv\Scripts\python rotation_trace.py C:\private\capture.har C:\private\flow.json
```

This checks recorded navigation documents offline. It does not run recorded actions, verify sign-in, submit a password change or check a vault write. Missing requests abort. Local function tests cover implementation details only.

### Helper logs

Run `.venv\Scripts\python rotation_sdk_check.py` from the source folder for a live SDK check. Approve the desktop prompt for Rotation Assistant SDK check. It creates a temporary login in the personal vault, stages a generated password, checks both fields, commits the update, reads it back and removes the temporary login. The check uses the helper's save code. It does not contact a website. If interrupted, check the personal vault for a remaining item titled “Rotation SDK check” with a random suffix.

The helper writes newline-delimited JSON to `%LOCALAPPDATA%\RotationAssistant\rotation.jsonl`. It retains one previous file at 500 KiB. Random session and request references group events by helper process and request. Each event includes UTC time, version, elapsed milliseconds, stage, outcome and any classified failure or CLI exit code. Logs omit vault and login identifiers, URLs, titles, field values, raw exceptions and command output.

Follow authorization, listing, archived lookup, activation, active status, item retrieval, generation, recovery copy, password update and readback separately. Readback makes one more SDK request to compare the saved password with the generated value. Website observations have a `reddit_` prefix. The helper cannot see desktop unlock attempts or toolbar actions. It can identify a wrong passcode only when the CLI reports it explicitly. A start without an outcome is inconclusive. Only events observed during a run count as evidence.
