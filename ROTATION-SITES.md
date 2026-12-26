# First ten websites — evidence tracker

**3 of 10 have offline action coverage. 0 of 10 have complete simulations. Both milestone gates remain open.** See the [implementation plan](ROTATION-PLAN.md) for acceptance criteria. The private setup checklist holds account details. Keep this table free of identifiers and credentials.

| Website | Evidence available | Next missing evidence |
|---|---|---|
| GitHub | Chrome export 001 passed offline sequence replay after shared changes. Its 45 steps yield 15 actions including a second menu, confirmation on sign-out and explicit return to login. | The change submit navigated back to security settings. No recorded success message, fresh browser context or previous-password rejection. |
| Adobe | Chrome export 001, 23 steps and 13 actions. Split sign-in, separate current-password verification and a two-field change form passed offline replay after tuning. | Missing explicit change response, fresh-context verification and negative outcomes |
| Reddit | Chrome export 001 passed offline sequence replay. Its 40 steps yield 10 actions with matching field values and four observed navigations. | Missing explicit change result and independent verification. The export records actions and navigation, without a fresh browser context or a rejection of the previous password. |
| Mozilla | No workflow evidence | Confirm a suitable practice login |
| WordPress.com | Upstream WordPress form sample only. Hosted service match unverified. | Confirm the hosted account workflow |
| Dropbox | Upstream login HTML sample available | Observe the password-change workflow |
| GitLab | No workflow evidence | Confirm a suitable practice login |
| Atlassian | No workflow evidence | Confirm a password-based practice login |
| Zoom | No workflow evidence | Confirm a password-based practice login |
| Canva | No workflow evidence | Establish whether password sign-in is available |

## How to update this tracker

- Work on GitHub and Adobe first. Move on when blocked. Do not wait for registration or repeatedly contact a service to run regressions.
- For each site track sign-in, settings, rejected login, rejected change, accepted change, sign-out and fresh verification. Keep source references and missing branches in the private ledger. Record a separate offline result for each observed branch.
- Mark a site complete only after its required branches have recorded evidence, the engine has completed the live workflow and offline regression passes without external traffic. Registration is never part of this count.
- Record the date, revision, sites used for tuning and held-out site before attempting gate A. A site used to tune recognition cannot be called unseen.

## What the current checks establish

| Check | Result | Limit |
|---|---|---|
| Toolshop live experiment | One successful change and fresh sign-in with site-specific automation | Reference only, outside the first ten |
| Toolshop control regression | Ten local cases completed on 2026-12-25 | Eight transitions from the successful run imported into the shared offline runner. Missing invalid-change response and original page behaviour |
| Scheduled control checks | Windows task registered and launched successfully | Seven days of full offline rotations remain unproven |
| GitHub static forms | Login and change fields recognised | [DuckDuckGo samples](https://github.com/duckduckgo/duckduckgo-autofill/tree/32e926277a1dd1df3bc4aa3656ee113d511682a1/test-forms) cannot establish server behaviour |

The shared field classifier recognises both sign-in and change forms on the pinned GitHub and Reddit samples. No complete independent observation file has passed the compiler yet. The existing Chrome HAR and Recorder export came from a different Toolshop session than the successful automated videos. Do not combine them to claim a complete recording.

## Generalisation experiment

The Adobe operator reported seeing the success confirmation, signing back in with the replacement and signing out. The export contains no explicit assertion for the confirmation or account page. This is a reported live outcome, separate from the offline sequence result.

The first Adobe inspection with snapshot `cd2e7c453f4c` failed at initial site detection because the first navigation opened a blank tab. The frozen source and first result are stored locally under the offline snapshots directory. The passing revision accepted a blank start, cross-host navigation and Continue on a password form, and corrected the priority of menu and security labels. The first passing diff added nine lines and removed eight in three shared production modules. No manual edits to the recording. The driver was unchanged.

Across the three Chrome exports, fourteen distinct combinations of action and field roles account for 38 actions. Reddit shares 10/10 with at least one other site, GitHub 11/15 and Adobe 5/13. These are retrospective counts after tuning. None of the three files contains unchosen controls. Their replay cannot establish independent control selection. Reserve a different site for the next blind test.
