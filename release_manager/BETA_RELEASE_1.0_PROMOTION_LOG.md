# Beta Release 1.0 — DEVA → TEST → PROD promotion log

Working log of promoting DEVA's current changes (Command Center
notifications, dcn_analytics/operations_center updates) to TEST and PROD as
"Beta Release 1.0", excluding the in-progress `windchill_monitoring` onr/esi
work. Kept here so the decisions, the tooling used, and the mistakes made
along the way (and their fixes) aren't lost.

## Scope decisions

- **WM exclusion**: `windchill_monitoring/` folder only. Files living
  *outside* that folder but WM-related by name (`command_center/module/
  wm_kpi_service.py`, `common/utils/wm_streak_tracker.py`,
  `data/preferences/wm_*`) were **not** excluded — they moved normally.
- **Debug artifacts excluded from every commit**: `data/debug/*` (~180
  scraper screenshot/HTML dumps) and `drivers/msedgedriver.exe.bak_v149` —
  scratch output, not real changes.
- **`vce_ops_platform` (no suffix)** — a different, unrelated codebase (a
  desktop launcher, not the Ops Platform web app). Left untouched, on hold
  pending clarification of what was actually wanted there.
- **Version numbers**: TEST was already at platform v1.2 with real release
  history, so literal "1.0" wasn't valid there (versions must strictly
  increase, format `\d+(\.\d+)*` — no `-beta` suffix). Settled on:
  - DEVA: v1.3 (checkpoint label, not a promotion target)
  - TEST: v1.3 (must be > 1.2)
  - PROD: **v1.1 → v1.2 → v1.3** (a 3-step ladder, not a single jump — see
    below)
  - Git branch name in every repo: `beta-release-1.3` (the "beta-release
    1.0" label lives in commit messages/release notes, not the strict
    semver field).

## Tooling used

Rather than hand-copying files, used the existing `release_manager/` module
(already built into this codebase for exactly this DEV→TEST/PROD promotion
workflow — diffing, environment-specific-line preservation for `app.py`'s
port binding and `common/config.py`'s `ENV` flag, pre-change staging
backups, full version-snapshot backups on finalize, and a
`versions_<ENV>.json` history ledger).

**Found and fixed one gap in it along the way**: `command_center` was
missing from `common/utils/dependency_analyzer.py`'s `SCOPE_DIRS` list —
without it, `release_manager` would silently never scan/promote the module
at all. Added it (one line).

## What changed in each repo

### DEVA — branch `beta-release-1.3`
Committed all pending working-tree changes except `data/debug/*` and the
driver backup: Command Center notification wiring, `dcn_analytics`/
`operations_center` loader updates, and the `windchill_monitoring` onr/esi
work (kept here — not promoted downstream). Also carries the
`dependency_analyzer.py` fix and `release_manager/data/versions_DEVA.json`
(v1.3).

### TEST — branches `1.2` (checkpoint) and `beta-release-1.3`
- `1.2`: tags TEST's pre-existing single commit as a checkpoint (it already
  *was* v1.2 per `versions_TEST.json`'s history, just never branch-tagged).
- `beta-release-1.3`: DEVA's changes promoted via `release_manager`
  (`command_center`, `common`, `dcn_analytics`, `operations_center`,
  `app.py`), `windchill_monitoring` excluded. Plus `common/admin_routes.py`'s
  new Automations admin page + 2 nav links, applied by hand — that file is
  blanket-excluded from automated promotion (mixes shared code with
  per-environment admin-console state), but this specific diff was real
  shippable feature code, not per-env state, so it was patched in directly
  rather than dropped.

### PROD — ladder: `beta-release-1.1` → `beta-release-1.2` → `beta-release-1.3`
Built as three separate releases instead of one jump, per request:
1. **v1.1** — PROD's own pre-existing, never-committed code, released
   *as-is* (partial `command_center` module, `teams_notifier.py`, the
   Command Center Teams digest script). No DEVA content.
2. **v1.2** — catches PROD up to TEST's 2026-07-22 `windchill_monitoring`/
   `excel_compare` release (an older, already-vetted changeset — copied
   verbatim from TEST's `1.2` branch). Separate from today's WM work.
3. **v1.3** — today's DEVA promotion, same scope as TEST's v1.3
   (`windchill_monitoring` still excluded — the WM work added in step 2 was
   the old TEST release, not today's onr/esi changes).

## Mistakes made mid-flight, and fixes

1. **PROD's first "v1.1" mistakenly included today's DEVA content.**
   Initial `finalize_release(PROD, "1.3")` was corrected to "1.1" per
   instruction, but the underlying commit still had DEVA's command_center
   promotion baked in rather than PROD's true original state. Fixed by
   `git reset --hard master`, restoring the untracked-but-overwritten files
   from the pre-deploy staging backup zip, and recommitting only PROD's
   real pre-session drift as v1.1 — then rebuilding v1.2/v1.3 on top
   properly.

2. **Version manifests written to the wrong place.** `common/utils/
   version_manager.py` reads `release_manager/data/versions_<ENV>.json`
   *relative to whichever process is running it* — not from a shared
   location. Running the promotion scripts from DEVA wrote
   `versions_TEST.json`/`versions_PROD.json` into **DEVA's own**
   `release_manager/data/`, so TEST's and PROD's own running Flask apps
   still showed "No releases recorded yet" / v1.0. Fixed by copying the
   correct manifests into each environment's own
   `release_manager/data/` folder and committing them there too. (Also
   discovered PROD already had a *stale, unrelated* `versions_TEST.json`
   and an expired lock file from a manual `DEV→PROD` release someone ran
   back on 2026-07-21 — confirms this tool keeps a local cache per
   location, not one shared source of truth.)

3. **Creating `release_manager/data/` inside TEST broke TEST's app
   startup.** `app.py` gates the whole Release Manager blueprint import on
   `os.path.isdir("release_manager")` (`_HAS_RELEASE_MANAGER`), with no
   try/except around the import itself. TEST never had the real
   `release_manager` module (only PROD did) — adding just a `data/` folder
   made the directory-existence check true while the actual code was still
   absent, crashing on `ModuleNotFoundError` at startup. Fixed by removing
   the directory, then — since the user wanted TEST to actually match
   PROD's behavior (Release Manager visible to admins only, hidden for
   everyone else) — properly installing the full `release_manager` module
   (routes, `service`/`scope`/`backup_manager`/`validate`, help page,
   statics, templates) copied from DEVA. Admin-only visibility came for
   free: `common/templates/main.html`'s version badge is already gated by
   `{% if current_user and current_user.role == 'admin' %}`, and every
   route in `release_manager_routes.py` hard-checks `is_admin()`
   server-side — both already part of `common/` from the earlier
   promotion.

4. **TEST's Release Manager UI showed "TEST (not configured)".** Separate
   from the manifest, `data/environment_paths.json` (which environment
   maps to which folder) is *also* read relative to the running process —
   TEST never had this file at all (PROD did). Added it, mirroring PROD's
   DEV/TEST/PROD/DEVA mapping.

5. **v1.3's recorded backup/timestamp was stale.** The original
   `finalize_release(TEST, "1.3")` snapshot was taken right after the
   *initial* promotion, before the release_manager-crash fix and
   `environment_paths.json` addition above — so it didn't reflect what was
   actually, finally deployed. Re-took the full snapshot backup and updated
   the v1.3 history entry's `released_at`/`notes`/`backup_ref` (in both
   TEST's own manifest and DEVA's cached copy) to match the real, fully-
   fixed state.

## Backups

`release_manager` takes two kinds automatically:
- **Staging backup** — every file about to be overwritten, taken right
  before each `deploy()` call (`release_manager/data/backups/_staging/`).
- **Full snapshot** — the entire code scope, taken at each `finalize_release`
  (`release_manager/data/backups/<ENV>_<version>__<timestamp>.zip`).

Nothing destructive happened to any repo's `master` branch — every change
landed on new branches, so the pre-existing state is always still there
independent of these zip backups.

## Final branch state (all pushed to `origin`)

| Repo | Branches |
|---|---|
| `vce_ops_platform_deva` | `beta-release-1.3` |
| `vce_ops_platform_test` | `1.2`, `beta-release-1.3` |
| `vce_ops_platform_prod` | `beta-release-1.1`, `beta-release-1.2`, `beta-release-1.3` |
| `vce_ops_platform` (no suffix) | untouched — separate, unrelated codebase |

## Outstanding

- `vce_ops_platform` (no suffix): still waiting on clarification of what
  was actually meant here, since its contents don't match the other three
  repos at all.
- One pre-existing, unrelated PyCompile error in PROD's `unused/converter/
  module/ppt_slide_renderer_word.py` — dead/archived code, not in
  `release_manager`'s scope, not touched by this release.
- GitHub flagged `data/history/support_emails_history.csv` (65.81 MB, in
  DEVA) as over its recommended 50 MB file-size guidance on push — still
  under the 100 MB hard limit, but worth moving to Git LFS or excluding
  from git if it keeps growing.
