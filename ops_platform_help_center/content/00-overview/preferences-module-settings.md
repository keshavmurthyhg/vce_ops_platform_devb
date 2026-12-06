---
title: Preferences & Module Settings
---

# Preferences & Module Settings

Administrators start at the Administration workspace, which groups access and security,
automation and communication, platform health, and environment and release controls.

![Admin Preferences workspace](../../assets/screenshots/admin_preferences/admin-preferences.png)

## Navigating the Administration workspace

Open the avatar menu or top-right preferences control, select **Admin Preferences**, then choose a
card from the workspace. The landing page is a navigation hub; changing a card does nothing until
the destination page's own Save/Apply/Run action is used.

![Admin Preferences navigation hub](../../assets/screenshots/admin_preferences/preferences-overview.png)

| Destination | Current screen | Purpose and behavior |
|---|---|---|
| Users | ![Users](../../assets/screenshots/admin_preferences/users.png) | Create, suspend/reactivate, reset/unlock and delete accounts; assign role/module capabilities and temporary Full Control. Changes affect authorization immediately. |
| Role Defaults | ![Role defaults](../../assets/screenshots/admin_preferences/role-defaults.png) | Seed module access/capabilities and Quick Launch for future Admin or Viewer accounts. Existing accounts are not silently rewritten. |
| Processes | ![Processes](../../assets/screenshots/admin_preferences/processes.png) | Inspect environment processes and lifecycle state. Start/stop/restart are operational actions, not preference saves. |
| Logs | ![Logs](../../assets/screenshots/admin_preferences/logs.png) | Select an environment/log and inspect recent output for startup, automation and integration failures. Viewing is read-only. |
| Site Status | ![Site status](../../assets/screenshots/admin_preferences/site-status.png) | Review environment availability and configured endpoints before changing integrations or promoting code. |
| Host ID | ![Host ID](../../assets/screenshots/admin_preferences/host-id-detail.png) | Shows the machine identity used by environment-specific controls/licensing. Copy it exactly; do not substitute a user or IP address. |
| Automations | ![Automations](../../assets/screenshots/admin_preferences/automations.png) | Central master/tracker enable, pause and run controls. Saving schedule state differs from Run Now, which starts live work. |
| Tracker Timings | ![Tracker timings](../../assets/screenshots/admin_preferences/tracker-timings.png) | Review last/next run, interval and state. Use it to distinguish an overdue scheduler from an empty result. |
| Credentials | ![Credentials](../../assets/screenshots/admin_preferences/credentials.png) | Configure integration usernames/tokens. Stored secrets remain masked; blank normally preserves the current secret unless the page says Clear. |
| Environment Variables | ![Environment variables](../../assets/screenshots/admin_preferences/environment-variables.png) | Review effective project/module variables and masked OS values. Restart where configuration is read at import/startup. |
| Directories | ![Directories](../../assets/screenshots/admin_preferences/directories.png) | Configure approved input/output/environment roots. The service account must have access; paths are environment-specific. |
| Brand Studio | ![Brand Studio](../../assets/screenshots/admin_preferences/brand-studio.png) | Configure shared product name/logo/brand presentation. Preview first, save intentionally, then verify login and authenticated pages. |

The navigation screenshot is the answer to “where do I start?”; the destination screenshots show
where the value is actually reviewed or changed. Platform-wide actions require Admin even when a
Viewer can see similarly named personal appearance/profile controls.

This guide explains where every preference lives, who can change it, when it takes effect, and how
to undo it. Platform preferences are opened with the **gear** in the top-right toolbar. A module's
own settings are opened from **Module Settings** on its left icon rail or from a settings control
inside that module.

## Before changing anything

1. Check the environment badge: **PROD**, **DEVA**, or **TEST**.
2. Decide whether the change is personal or shared. Appearance is browser-local; most other settings
   affect everyone using that environment.
3. Record the current value if the screen has no dedicated Reset button.
4. Change one related group at a time and use its **Save** button.
5. Read the inline status message. Do not assume closing the window saved the change.
6. Refresh the page when the setting affects data already loaded. Restart the server only where this
   guide explicitly says configuration is read at startup.

## Platform preferences

### Appearance

Open **gear → Appearance**. Every signed-in user can change these options.

![Appearance preferences](../../assets/screenshots/platform_ui/settings-appearance.png)

| Option | Choices/behavior |
|---|---|
| Theme | **Light**, **Dark**, **System**, **Snow**, or **Windchill** |
| Accent color | Select a preset swatch; buttons, focus states, and highlights update immediately |
| Font size | Small, Medium, or Large |
| Font style | Select one of the available UI font families |
| Text color override | Optional custom text color; clear/reset it to return to the theme value |
| Reset to Defaults | Restores the default appearance values |
| Done | Closes the window; appearance changes are already applied |

Appearance is stored in browser `localStorage`, so it follows that browser profile—not the account.
It does not require admin access or a server restart.

| Dark theme | Windchill theme |
|---|---|
| ![Dark-theme home page](../../assets/screenshots/home/home-dark-theme.png) | ![Windchill-theme home page](../../assets/screenshots/home/home-windchill-theme.png) |

### Files & Paths

Open **gear → Files & Paths** as an admin.

![Files and Paths preferences](../../assets/screenshots/platform_ui/settings-files-paths.png)

Use the displayed upload/output fields to point the environment at approved local folders. Enter
absolute paths accessible to the account running Flask. Save, then verify a harmless upload/export
in the intended environment. A nonexistent or inaccessible folder can break every module that uses
the shared location; do not copy paths blindly between PROD, DEVA, and TEST.

### Data Sources

Open **gear → Data Sources** as an admin.

![Data Source preferences](../../assets/screenshots/platform_ui/settings-data-sources.png)

Choose whether SNOW, Azure DevOps, and PTC data come from their live APIs or the environment's local
Excel/CSV fallback. Save the selection and restart the application because these source flags are
read while modules are imported. After restart, open Operations Center's **Data Sources** panel to
confirm the effective source and last refresh.

### Account

Open **gear → Account** as an admin.

![Account and integration preferences](../../assets/screenshots/platform_ui/settings-account.png)

This tab contains ServiceNow, Azure DevOps, PTC, and Windchill connection values such as instance
URL, organization/project, username, and secret fields. Existing passwords/tokens are never returned
to the browser; a configured indicator means a secret already exists. Leave a secret blank to retain
the stored value unless the screen explicitly says otherwise. Save and restart before testing a live
integration. Screenshots intentionally use example values.

### Dashboard

Open **gear → Dashboard** as an admin.

![Dashboard defaults](../../assets/screenshots/platform_ui/settings-dashboard.png)

Select which modules seed **Quick Launch** for newly created accounts/role defaults. This does not
grant module permission and does not retroactively overwrite an existing user's personal dashboard.
Users can still pin, unpin, favorite, or hide tiles they are allowed to see.

## Individual module settings

### Command Center — Data Limits & Status Mapping

Open **Module Settings → Data Limits & Status Mapping**.

![Command Center data limits and status mapping](../../assets/screenshots/command_center/settings-cc-data-limits.png)

| Setting | Effect |
|---|---|
| ServiceNow Incident Row Limit | Caps incident rows loaded into Command Center |
| Azure Bug Row Limit | Caps Azure bug rows |
| Azure User Story Row Limit | Caps user stories; cannot exceed the shared collector's 500-row ceiling |
| PTC Case Row Limit | Caps PTC case rows |
| Team Roster | Comma-separated name fragments used to keep team-owned items |
| Active Status Words | Separate case-insensitive lists for SNOW, ADO, PTC, Outlook, and Windchill |
| Resolved / Closed Status Words | Drives resolved classification and the Team Board Resolved column |
| Blocked Status Words | Drives blocked classification; Outlook deliberately recognizes `awai` |
| Backlog / Not-Started Status Words | Drives backlog classification for supported sources |
| Resolved Lookback | Drops older resolved items from the Team Board without deleting source data |
| Save Data Limits | Persists the full group and refreshes classification on the next load |

### Operations Center

Open **Module Settings** and choose one of these sections.

| Section | Screenshot | Options |
|---|---|---|
| Automation | ![Operations Center automation settings](../../assets/screenshots/operations_center/settings-ops-automation.png) | Master automation, record limit, collector enable/interval/pause, and date-range presets |
| Filtering | ![Operations Center filtering settings](../../assets/screenshots/operations_center/settings-ops-filtering.png) | Add/remove field–operator–value rules that clean tracker tables |
| Reports & Alerts | ![Operations Center report settings](../../assets/screenshots/operations_center/settings-ops-report.png) | Report and digest behavior used by the Reports/Prepare Digest panels |
| Dashboard | ![Operations Center dashboard settings](../../assets/screenshots/operations_center/settings-ops-dashboard.png) | Show or restore individual KPI cards |
| Server Mapping | See the [Operations Center guide](../01-operations/operations-center.html) | Map environment, actual FQDN/host, and parsed display server |

Use the section's own **Save Preferences** action. Automation settings affect unattended runs; an
authorized **Run Now** remains available for intentional one-off collection.

### Windchill Monitoring

| Section | Screenshot | Options |
|---|---|---|
| Automation | ![Windchill Monitoring automation settings](../../assets/screenshots/windchill_monitoring/settings-wm-automation.png) | Master switch, Transaction Filter date range, seven tracker schedules/states, and KPI-click behavior |
| Filtering | ![Windchill Monitoring filtering settings](../../assets/screenshots/windchill_monitoring/settings-wm-filtering.png) | Custom field/operator/value cleanup rules |
| Dashboard | ![Windchill Monitoring dashboard settings](../../assets/screenshots/windchill_monitoring/settings-wm-dashboard.png) | Choose visible KPI cards and restore closed cards |

Click **Save Preferences** and wait for its status message. The central
[Automation Controls](../06-admin/automation-controls.html) page writes the same scheduler settings.

### DCN Analytics

| Section | Screenshot | Options |
|---|---|---|
| Automation | ![DCN Analytics automation settings](../../assets/screenshots/dcn_analytics/settings-dcn-automation.png) | Master schedule, saved-search job name/time/day/enabled state, on-demand Today's search, and Edge session |
| Filtering | ![DCN Analytics filtering settings](../../assets/screenshots/dcn_analytics/settings-dcn-filtering.png) | Custom rules applied to daily summary rows |

Saved-search names must match Windchill exactly. Save before testing an on-demand run; launching a
search is a live browser-automation action, unlike merely editing the schedule.

### Windchill Automation — Environments

Open **Module Settings → Environments**.

![Windchill Automation environment settings](../../assets/screenshots/windchill_automation/settings-wc-environments.png)

Select the registered TEST environment used by search/Where Used/Change Notice workflows, or add a
custom environment name and URL. Validate the URL and VPN connection before saving. Environment
selection changes where subsequent live automation runs; it does not move existing results.

### Search

Open the left-rail **Settings** panel.

![Search module settings](../../assets/screenshots/search/rail-settings.png)

Configure the module's result/display behavior, then use its panel action to apply/save. Search
filters themselves—source, status, date mode/range, and keyword—are working inputs, not persistent
platform preferences. **Clear workspace** resets those inputs.

### Excel Merge

Open **Merge Settings** on the icon rail.

![Excel Merge settings](../../assets/screenshots/excel_merge/rail-merge-settings.png)

Choose the sheet/key and merge behavior for the current job, including duplicate handling and source
precedence. These options describe the pending merge; review the preview before downloading the
result.

### Environment Variables

Open **Admin Preferences > Environment & releases > Environment Variables** to review the
project-wide or module-specific environment settings currently used by the platform. Secrets are
masked, and the advanced section lists the operating-system environment. Values loaded by
`common/config.py` refresh after an app restart.

### Release Manager

Open its **Settings** tab to configure environment paths and exact-line ignore rules. Environment
paths are shared with Data Rehost. Ignore rules suppress approved environment-specific differences
from promotion; use the narrowest possible rule and review the compare again before Deploy. See
[Release Manager](../06-admin/release-manager.html) for version bump, release notes, validation,
attestation, finalize, history, and rollback behavior.

### Data Rehost

Data Rehost uses the same configured environment paths as Release Manager. Confirm source and target
on every compare. Its file selections are operation inputs, not durable user preferences. A pull
creates a pre-overwrite backup, but you should still inspect the diff before applying it.

### Automation and Notification Controls

- [Automation Controls](../06-admin/automation-controls.html) is the central editor for module master
  switches and individual scheduled trackers.
- [Notification Controls](../06-admin/notification-controls.html) stores the recipient/subscription
  matrix. Its send icons trigger real outbound notifications and are not preference previews.

## Saving, resetting, and troubleshooting

| Symptom | Check |
|---|---|
| Change disappeared after closing | Use the section-specific Save button and confirm its success message |
| Setting changed but loaded data did not | Refresh the module; restart if the setting is an import-time data source/account value |
| Viewer cannot see a tab | Files & Paths, Data Sources, Account, Dashboard defaults, and most module settings are admin-only |
| Scheduled job still runs | Check both the module master and tracker checkbox in Automation Controls; allow one scheduler cycle |
| Run Now still works while paused | Expected: pause controls unattended scheduling, not deliberate Full Control actions |
| Dashboard tile is missing | Check module permission, personal hidden/pinned state, role defaults, and Dashboard defaults |
| Live integration fails after editing Account | Verify VPN, URL, username/project, configured secret, and restart the environment |
| Need to undo appearance changes | Appearance → Reset to Defaults, or clear the site's browser-local data |
