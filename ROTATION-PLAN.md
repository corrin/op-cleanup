# Milestone 1 — Can one workflow rotate passwords across real websites?

Start each session with the [site tracker](ROTATION-SITES.md). Pick the first missing piece of evidence for a ready site. When blocked, record why and move to another site. Update the tracker before finishing. The [product brief](ROTATION-BRIEF.md) defines the eventual public utility.

**Current priority is breadth.** Cover the first ten real services. Repeating one working example does not increase coverage. A site is complete only when its real workflow has been verified and its recorded behaviour can be tested offline.

## Decisions

- Use Python and Playwright with disposable browser contexts. Leave everyday browser profiles untouched. Run locally without a paid service.
- Keep one rotation implementation. Site-specific observations belong in the test data. Record every exception that requires custom production code and the effort involved.
- Reuse maintained tools before adding code. Measure how much work it takes to add the next site and repair an outdated recording.
- Park 1Password integration, extension changes, other password managers, distribution and forgotten-password recovery. SQLite is temporary test infrastructure. It has no role as a public password manager.
- Registration is optional setup. Reuse an existing designated account when available. Automate provisioning where supported. Accept manual setup. Keep any useful registration evidence separately. A missing registration recording never blocks rotation tests.
- Use authorised practice accounts. Never substitute a production account. If a site requires an intervention, log it and continue without waiting for the user.

## Architecture review and next experiment

Reddit supplied six distinct combinations of action and field roles across ten actions. GitHub used all six plus settings, sign-out confirmation and return to login. Eleven of GitHub's fifteen actions have a Reddit equivalent after tuning. The unchanged importer failed GitHub. Exact sequence comparison found zero matching sites. These numbers measure different things. The first attempt is the measure of onboarding effort.

The Chrome importer, the instrumented observer and the replay driver each encode an expected workflow. The Chrome path assumes two identifier entries, a single change form and a fixed sequence of submissions. Its replay projects the recorded button as the only choice. This tests the sequence and field wiring. It cannot test whether a driver can choose correctly among real controls.

### Shared library

1. Keep source readers small. Each translates its input into ordered observations with source references, available controls, the chosen action, context boundaries and observed outcomes. Mark unavailable information explicitly. Keep recorded values out of reusable data.
2. Use one vocabulary and one set of field and action classifiers across readers. Group controls by the form they belong to. Keep sign-in, account navigation, current-password verification, replacement, sign-out and verification as composable operations. A recording supplies the order and evidence. A separate policy checks whether the required outcomes were observed.
3. Keep the recorded environment independent of the driver. For a decision test, display the recorded alternatives, withhold the expected choice from the driver, then compare its choice with the recorded action. When only the chosen control is available, report sequence coverage. Stop an unobserved branch without fabricating a response.
4. Rebuild derived cases from the original private inputs when the classifiers change. Run the entire recording corpus. Replaying cached roles alone misses importer regressions.

### Measure the next site

Freeze the source revision or snapshot before inspecting the holdout. Record the first result, unknown actions, reused operations, changed production lines and modules, manual edits, elapsed effort and regressions. Count test and fixture changes separately. Record a zero-edit import only if the original capture works on the frozen build without hand labelling. A rule used by one recording remains provisional until another independent recording exercises it.

Reddit and GitHub are development inputs. Adobe failed the first unchanged run and is part of the development corpus. See the [experiment results](ROTATION-SITES.md#generalisation-experiment). Report sequence coverage, control selection and confirmed outcomes separately. If the run needs tuning, retain its original result and choose an unseen site for the next holdout.

## One workflow, two environments

| Step | Real observation | Offline regression |
|---|---|---|
| Sign in | Confirm the intended account | Reproduce the observed sign-in and identity evidence |
| Find settings | Record the actual navigation, redirects and dialogs | Let the same engine navigate the recorded interface |
| Change a known password | Observe validation, rejection and acceptance | Apply only evidenced outcomes to local account state |
| End the session | Observe explicit sign-out or session invalidation | Remove the simulated session as observed |
| Verify | Confirm the saved replacement works in a clean session | Demonstrate that the old value fails and the saved replacement succeeds |

Record incorrect-password and invalid-change outcomes separately. A failed login does not establish how a site rejects a wrong current password on its change form. Track missing branches independently from the successful path.

## Evidence and simulation

1. **Observe once.** Use site-independent Playwright capture during authorised live observations. Keep the source revision, timestamp, interaction sequence, relevant page states and outcomes together. Revisit only for a missing observation or evidence of a site change.
2. **Process locally.** Derive the smallest useful per-site simulation from recorded observations. Each transition must reference its source run and step. Track different versions separately. Never join independent runs into a purported single session.
3. **Preserve behaviour.** Reproduce relevant interface structure, navigation, feedback, session state and password changes. Use disposable local values. A recorded success response alone cannot establish whether a different input should succeed.
4. **Enforce isolation.** Deny external traffic and fail the run on any attempted outbound request. No live fallback. The engine sees only the browser interface. Only the test harness can inspect the simulation's internals.
5. **Stop on missing evidence.** Record `UNRECORDED`, the preceding state and the missing interaction. End that case and continue with the next. Never manufacture a response or count a gap as either a pass or an engine defect.

Keep raw captures private, outside Git. Exclude live credentials, cookies, tokens, recovery material and personal identifiers from reusable fixtures, reports and public issues.

## Execution and recovery

Store site and recording versions, protected local test values, attempts, coverage gaps and daily counts in private SQLite. Use Windows DPAPI for test secrets. Keep one active batch. Run oldest eligible first. Persist progress across restarts.

Count each account once per local calendar day, after fresh verification. Preserve both values when the outcome is uncertain and exclude that account until reconciled. Skip unsupported sites, explicit rejection and intervention requests with a reason. Stop the batch on incomplete inventory or loss of isolation. Report any daily shortfall without carrying it forward.

## Both gates must pass

**A — Generalisation.** Select three distinct recorded workflows covering a conventional form, dynamic application and modal. Develop against two. Reserve the third before tuning, record the engine revision, then run it unchanged against the held-out site. Verify the same behaviour against live evidence. If tuning is necessary, record the failure and reserve another unseen site. A field-recognition test alone cannot pass this gate.

**B — Unattended operation.** Run the offline suite on at least 15 isolated test identities. Require 10 verified simulated rotations on each of seven consecutive local calendar days. Check interrupted runs, duplicate launches, midnight rollover, missing evidence between successes and zero external traffic. Exercise a deliberately insufficient pool separately and verify the shortfall.

Report live verifications, stateful offline passes and component checks separately. Neither gate can be satisfied by counting the same recorded sequence as multiple websites. See the [site tracker](ROTATION-SITES.md) for current evidence.
