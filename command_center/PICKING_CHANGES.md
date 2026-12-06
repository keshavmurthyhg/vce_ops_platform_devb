# Command Center change-picking guide

This is the durable manifest for promoting the current Command Center update to another branch or environment. Update it whenever this feature set changes so a future pick does not omit a shared dependency.

## User-visible scope

- KPI counts use the same deduplicated, all-time rows displayed by the Work Queue.
- All seven Windchill Monitoring KPI tiles click through to tracker-specific rows in the shared table.
- Work Queue supports a true All Time request and collapses repeated Outlook thread snapshots once per calendar day.
- The loading area is a configurable grouped slider with preview, pause, navigation dots, and a 3–20 second duration.
- Command Center help describes the current behavior.

## Files to pick

### Command Center (required)

- `command_center/command_center_routes.py`
- `command_center/help/command_center_help.py`
- `command_center/module/command_center_service.py`
- `command_center/module/unified_queue_service.py`
- `command_center/module/wm_kpi_service.py`
- `command_center/statics/command_center.css`
- `command_center/statics/command_center.js`
- `command_center/templates/command_center.html`
- `command_center/PICKING_CHANGES.md`

### Shared help-modal shell (required when absent on the target)

- `common/common_blueprint.py`
- `common/static/css/common.css`
- `common/static/js/common.js`
- `common/templates/index.html`
- `common/templates/main.html`
- `common/HELP_MODAL_MODULE.md`

### Tests (recommended)

- `tests/test_command_center_daily_deduplication.py`
- `tests/test_command_center_native_kpis.py`
- `tests/test_command_center_summary_alignment.py`

## Existing dependencies

The target must contain the Windchill Monitoring history loaders imported by `wm_kpi_service.py`: failed ESI change notices, pending ESI transactions, ONR document history, WVS/worker history, cadadmin checkout history, custom filters, and mixed-date parsing. Pick their owning Windchill/common changes first if those imports are absent.

Do not promote runtime data, screenshots, preference state, release backups, or cache directories with this feature. In particular, exclude `data/**`, `outputs/**`, `uploads/**`, `logs/**`, pytest/cache folders, and `release_manager/data/backups/**`.

## Recommended pick order

1. Pick missing shared and Windchill dependencies.
2. Pick the shared help-modal shell if needed.
3. Pick the Command Center implementation and UI files.
4. Pick the help provider and this manifest.
5. Pick and run the tests.

When commits are available, prefer `git cherry-pick <commit>` so history and authorship remain intact. If the source work is uncommitted, copy only the paths in this manifest and review `git diff --check` before committing.

## Verification

```powershell
python -m pytest tests/test_command_center_daily_deduplication.py tests/test_command_center_native_kpis.py tests/test_command_center_summary_alignment.py
python -m compileall command_center
git diff --check
```

Then verify in the browser:

1. Confirm the grouped loading slider appears, advances, pauses, and is editable for a user with `full_control`.
2. Confirm every operations KPI filters to the same number of table rows shown on its tile.
3. Confirm each Windchill Monitoring KPI opens its native tracker rows and changes the table headings.
4. Clear the KPI and confirm the normal queue and headings return.
5. Select All Time and confirm older records remain available.
6. Open `?` and review Loading Experience, KPI Strip, and Unified Work Queue topics.
