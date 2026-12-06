---
title: Release Manager
---

# Release Manager

**Category:** Admin — **admin only** · **URL:** `/release-manager`

Promotes platform *code* (not data) between DEV/TEST/PROD, with full diff review, a gated
Deploy → Validate → Finalize pipeline, and an immutable, rollback-able versioned snapshot per
environment and release.

![Release Manager — Promote tab](../../assets/screenshots/release_manager/release-manager.png)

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

## Version History

Every release/rollback entry records version, modules changed, notes, released-by, and its
`backup_ref` — with a "Restore this version" action per entry.
`GET /api/release-manager/version/current` (any logged-in user, not admin-gated) is what powers the
version badge shown platform-wide.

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
