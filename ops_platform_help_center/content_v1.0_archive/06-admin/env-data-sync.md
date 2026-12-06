---
title: Data Rehost
---

# Data Rehost (env_data_sync)

**Category:** Admin — **admin only** · **URL:** `/env-data-sync`

Refreshes a TEST/DEVA deployment's *operational data* (checklists, history, preferences, tracker
files — anything under a `data/`, `preferences/`, or `history/` folder) from PROD, or between any two
configured environments, with mandatory diff-first review and an automatic pre-overwrite backup.
Never touches code — see [Release Manager](release-manager.html) for that.

![Data Rehost landing page](../../assets/screenshots/env_data_sync/env-data-sync.png)

![Data Rehost pipeline: Diff, Select, Confirm, Apply with automatic backup](../../assets/diagrams/env-data-sync-pipeline.svg)

## Pipeline

```workflow
1. Configure environment paths once (Settings > Environment Paths, shared with Release Manager)
2. Diff scans both roots (structural walk, but only hashes files inside literal data/preferences/history folders)
3. Select which changed files to pull, with an optional "also remove files missing from source" toggle
4. Confirm by typing the target environment's name
5. Apply re-diffs server-side (rejects stale selections), backs up target's current files, then copies/removes
```

## What's excluded from every scan

- Exact paths: `data/users.json`, `data/auth_settings.json`, `data/login_audit.jsonl`,
  `data/login_lockouts.json`, `data/role_defaults.json` — this platform's own account/security data
  never travels between environments.
- The `env_data_sync`, `release_manager`, and `module_map` folders themselves — this pipeline never
  rehosts itself.
- `__pycache__`, `venv`/`.venv`, `.git`, and `.log`/`.pyc`/`.tmp` files.

## Backup

Before any write, `_backup_target_files()` zips the target's *current* content of every file about to
change into `env_data_sync/data/backups/<TARGET>_<timestamp>.zip`. This is an undo safety net only —
not a permanent version history the way [Release Manager](release-manager.html)'s snapshots are.

## Permissions

Every route hard-checks admin status server-side, deliberately in addition to the module ACL
(defense in depth) — not offered as a Viewer capability at any level.

## Clear Workspace

Clears the diff table and its selection, the filter chips, and the "also remove files missing from
source" checkbox, and disables the download button — resets the pipeline back to before Diff was run.
See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior
every module starts from.

## Key files

`env_data_sync/env_data_sync_routes.py` · `env_data_sync/module/service.py` ·
`env_data_sync/module/scope.py` · `data/environment_paths.json` ·
`env_data_sync/help/env_data_sync_help.py`
