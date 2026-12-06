---
title: Release Manager
---

# Release Manager

**Category:** Admin — **admin only** · **URL:** `/release-manager`

Promotes platform *code* (not data) between DEV/TEST/PROD, with full diff review, a gated
Deploy → Validate → Finalize pipeline, and an immutable, rollback-able versioned snapshot per
environment and release.

![Release Manager — Promote tab](../../assets/screenshots/release_manager/release-manager.png)

## Stage-by-stage screens

| Stage | Screen | What must be checked |
|---|---|---|
| Compare/select | ![Compare stage](../../assets/screenshots/release_manager/stage-compare.png) | Source, target, module/file scope and every changed path. Download the diff when review evidence is required. |
| Validate/finalize | ![Release Wizard](../../assets/screenshots/release_manager/stage-validate-finalize.png) | Deployed file list, automated validation, manual attestation, SemVer choice and release notes. Finalize only after all evidence matches the deployed scope. |
| History | ![Version history](../../assets/screenshots/release_manager/stage-history.png) | Version, timestamp, modules/files, notes, operator and rollback availability. This is the durable record after Finalize. |
| Settings | ![Release settings](../../assets/screenshots/release_manager/settings.png) | Environment roots and narrowly scoped ignore rules. A broad ignore can hide a real code difference. |

These captures document the real UI and recorded history without initiating a new promotion. In
worked/training text, operator identities are shown as `abc` or `xyz`; generated notes should not
name an AI service or a real user.

![Release Manager code promotion pipeline: Diff, Deploy, Validate, Finalize, with Cancel and Rollback branches](../../assets/diagrams/release-manager-pipeline.svg)

## Tabs

**Promote · Release Wizard · Version History · Settings**

## Pipeline

```workflow
1. Diff scans code scope (every module folder + root app.py), masking env-specific lines before hashing
2. Deploy: admin selects files, server re-diffs, acquires a 30-min advisory lock on the target, takes a staging backup, copies files (preserving flagged env-specific lines)
3. Validate: every deployed .py must py_compile cleanly; every .html must have balanced Jinja tags
4. Validate (manual): admin exercises the app on target themselves, then checks a mandatory sign-off box
5. Finalize: requires the sign-off; takes a full immutable snapshot of the target; appends a Version History entry
```

**Cancel** (before Finalize) restores the target from the staging backup and clears the lock.
**Rollback** (any time later, from Version History) takes a pre-rollback snapshot first — itself
undoable — restores files from the chosen version's snapshot, re-validates, and logs a new history
entry. Files added by later releases that aren't in the old snapshot are left alone (a known,
documented limitation, not a bug).

## Ignore rules ("environment-specific lines")

From a file's diff view, select added/removed/modified lines and mark them environment-specific
(Settings > Ignore Patterns). Any run of digits in a saved rule generalizes to match any number — so
one port value covers every environment's variant. These rules never change what gets selected for
deploy; they only stop specific lines from being overwritten and from showing up as a difference —
and they're honored again automatically on rollback.

## What's never promotable

`env_data_sync`, `release_manager`, and `module_map` folders themselves, plus the admin-console files
(`common/admin_routes.py`, `common/templates/admin_users.html`,
`common/templates/admin_processes.html`, `common/help/admin_help.py`) even though they live inside
otherwise-promotable `common/`. Scope always excludes `data/`, `logs/`, `uploads/`, `outputs/`,
`backups/`.

## Reviewing the diff

Beyond the on-screen diff table, **Download Code Changes (.xlsx)** exports a detailed per-line diff,
and clicking a row opens a **per-file content diff modal** (line-level, same shape as a code review
view) instead of just a summary.

Use **Changes since** to choose a previous release snapshot from the source environment. Release
Manager still compares the live source with the live target, but only displays paths whose source
content changed after that snapshot. Older target differences are retained automatically as explicit
exclusions, so an intentionally omitted module does not reappear in every later promotion and the
server-side completeness gate remains intact.

Legacy history entries that predate snapshot capture are still selectable and are marked **time
baseline**. For those entries, the recorded release timestamp is used as a conservative fallback;
snapshot-backed entries remain the preferred content-accurate comparison.

The **Modified** column shows the source file timestamp (or the target timestamp for a removed file).
When generated data or history artifacts are detected, **Exclude data/history files** clears and
locks those rows for the current comparison. Detection includes data/history/output-style folders
and common artifact types such as XLSX, CSV, SQLite, PDF, and report images; rows remain visible for
audit review.

Release environment dropdowns contain only DEVA, TEST, and PROD. DEV configuration and release
history remain stored for compatibility and are not deleted.

## Version History

Every release/rollback entry records version, modules changed, notes, released-by, and its
`backup_ref` — with a "Restore this version" action per entry.
`GET /api/release-manager/version/current` (any logged-in user, not admin-gated) is what powers the
version badge shown platform-wide.

## Semantic versioning (SemVer)

Release numbers use `MAJOR.MINOR.PATCH`, with optional SemVer pre-release labels such as
`1.1.0-beta.1`. Choose the bump from the compatibility impact, not from the number of files changed:

| Change type | Version action | Example |
|---|---|---|
| Breaking behavior, removed contract, or incompatible operational procedure | Increment **MAJOR**, reset MINOR and PATCH | `1.4.2` → `2.0.0` |
| Backward-compatible capability or material enhancement | Increment **MINOR**, reset PATCH | `1.4.2` → `1.5.0` |
| Backward-compatible correction only | Increment **PATCH** | `1.4.2` → `1.4.3` |
| Release candidate or staged validation build | Add a pre-release identifier | `1.5.0-beta.1` |

In the UI, **Feature / Enhancement** accepts an explicit valid SemVer value and requires it to be
greater than the target's current version. **Bug fix** calculates the next patch version
automatically. The first finalized release may replace the seeded default; subsequent explicit
versions must sort higher than the current release. The version recorded at Finalize becomes the
platform badge, the per-module version for every touched module, the history key, and part of the
immutable snapshot name.

## End-to-end release procedure

1. Confirm the source and target environments and verify that no unrelated release is in progress.
2. Run **Compare**, review Added / Modified / Removed files, open file-level diffs, and export the
   code-change workbook when an auditable offline review is needed.
3. Select only the intended modules and files. Register true environment-specific lines as ignore
   patterns; do not use ignore rules to hide ordinary code differences.
4. Choose **Deploy**. The server re-runs the diff, validates the submitted plan against current disk
   state, acquires the target lock, creates the staging backup, copies/removes the selection, and
   runs static validation and completeness checks.
5. Exercise the changed behavior in the target environment, including permissions, background
   automation, downloads, error paths, and affected cross-module navigation.
6. Review the validation result, confirm every selected change reached the target, then check the
   manual attestation. The attestation is deliberately cleared whenever the workspace is reset.
7. Select the SemVer action, review or generate release notes, and choose **Finalize Release**.
   Finalize repeats validation and drift/completeness checks, creates the immutable full snapshot,
   writes the version manifest/history, clears the deployment lock, and starts dependency install
   progress if `requirements.txt` changed.
8. Restart the target when required. The UI can request a restart through the external Admin Console
   on port 8090 for supported environments; otherwise restart manually from the Admin Console.
9. Verify the version badge, Version History entry, core login/home journey, Admin Preferences, and
   every changed module after restart.

If validation or testing fails before Finalize, choose **Cancel Deploy**: the staging backup is
restored, newly added files are removed, and the lock is cleared. For a finalized release, use
**Restore this version** from Version History. Rollback first snapshots the current state, restores
the selected immutable snapshot, validates restored files, records a rollback history entry, and
keeps environment-specific lines governed by the same ignore rules.

At Finalize, you choose the **version type** — Feature/Enhancement (pick an explicit version number)
or Bug fix (auto-increments) — and can **auto-generate release notes from the compare** instead of
writing them by hand. If `requirements.txt` changed, its install runs as an async background job with
a live progress log rather than blocking Finalize. After a successful Finalize, a **"Restart
&lt;env&gt; now"** button can restart that environment immediately via the separate external Admin
Console launcher (port 8090) — DEVA isn't wired into that launcher's environment list, so it always
gets a manual-restart prompt instead.

## Permissions

Every route except `version/current` hard-checks admin status server-side. Left unclassified in the
module ACL, so the default for a Viewer would be full_control-only even if ever exposed.

## Clear Workspace

Clears the diff table and its selection, the filter chips, and the ignore-candidates list — **and
also unchecks the manual sign-off attestation checkbox**. That last part is deliberate, not
incidental: a comment in the source calls it out as compliance-critical, since a sign-off attesting
you exercised *this* deploy must never silently carry over to a different one. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`release_manager/release_manager_routes.py` · `module/service.py` · `module/validate.py` ·
`module/backup_manager.py` · `module/scope.py` · `module/ignore_rules.py` ·
`release_manager/help/release_manager_help.py`
