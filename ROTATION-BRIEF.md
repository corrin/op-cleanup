# Password rotation product brief

**Current work** — [Implementation plan](ROTATION-PLAN.md) · [First ten sites and evidence gaps](ROTATION-SITES.md)

**Help people worldwide keep their website passwords up to date automatically, using the password manager they already trust.** The software should work on unfamiliar websites without someone teaching it each site. One difficult website must never stall the queue.

## Who we build for

This is free software for public use. People should be able to run, study, modify and share it. Publish the source and reproducible setup instructions under a free software license. Donations are optional and unlock no features. Evaluate dependencies for redistribution rights and ongoing costs at thousands of users.

Start with 1Password on Windows and Chrome. Google Password Manager is a candidate for future support. Verify that a password manager can perform the required operations before promising support. Keep personal cleanup history, account identifiers and one-off archive recovery out of the public workflow.

## Daily target

Each person chooses a daily target. **The first acceptance case is 10 verified changes every local calendar day, unattended, including weekends and holidays.** Count days in the user's time zone. A user's language, location and password manager may differ from the first tester's.

## What counts

Count a login once when all three conditions hold.

1. The website accepted the replacement password.
2. The same saved login was updated in the user's password manager and the replacement was read back successfully.
3. A fresh sign-in using that saved password reached the intended account. An existing session or a passkey alone cannot prove this.

Stop at the chosen target. Preserve the day's progress across restarts. If the target is missed, report the actual count, shortfall and reasons. Extra changes tomorrow cannot make up for a missed day.

## How the queue works

- Load the complete live 1Password list independently of Watchtower and cleanup reports. Use oldest modified first by default. In the interactive view, move a matching current-site login to the front.
- If the list cannot be loaded completely, stop and report the failure. Never run from a partial or stale list.
- Work through the queue without routine clicks. If one site fails, is unavailable or needs a person, log the step and reason, then continue to the next login. Leave exceptions available for review.
- If the site may have changed the password, preserve the replacement in the password manager and flag the login for reconciliation before another attempt. Never count an uncertain outcome.

## Keep the implementation small

The user's password manager owns credentials and vault policy. Use its existing capabilities for matching, sign-in, generation and saving wherever available. Reuse maintained tools, standards and data before writing code. Avoid maintaining a site directory, a library of per-site scripts or a second set of password rules.

Choose the architecture only after establishing which existing tools can meet the unattended requirement. The Chrome panel can show progress and exceptions. Opening it every day must not be necessary.

## Evidence required

- Demonstrate setup on a clean machine without the developer's files or accounts. Test a non-English site and a calendar-day boundary in another time zone.

- Demonstrate the same workflow on previously unseen sites without changing code. Record real outcomes and keep recordings private. Simulated responses cannot establish compatibility.
- Demonstrate that an unsupported site between successful rotations is logged and skipped, and that the run continues to 10 verified changes whenever enough accounts can complete.
- Demonstrate an interrupted run, a day with fewer than 10 successes and a new calendar day. Check the reported counts against the verified changes.

The [current preview](ROTATION.md) includes a successful live Toolshop integration test with site-specific steps. Unattended daily operation and general website coverage remain unproven.
