---
title: Automation Controls
---

# Automation Controls

**Category:** Admin — **admin only** · **URL:** `/automation-controls`

Use this module to control scheduled PROD automation without visiting every source module. It shows
the modules and trackers in their real execution order, together with each current enabled or paused
state.

![Automation Controls](../../assets/screenshots/automation_controls/automation-controls.png)

## How to use it

```workflow
1. Open Automation Controls from the Admin workspace
2. Find the source module and tracker
3. Enable, disable, or pause that scheduled step
4. Refresh to confirm the saved state
```

The controls read and write the same preference records used by each module's own Settings panel.
Changing a tracker here therefore changes it there as well. Disabling a scheduled step does not
disable unrelated trackers and does not prevent an authorized user from deliberately choosing that
module's **Run Now** action.

## Complete control reference

| Control/field | Meaning |
|---|---|
| **Refresh** | Re-read every module/tracker preference and latest scheduled-run timestamp without changing anything |
| Module master checkbox | Enable or pause all scheduled trackers in that module |
| **Tracker** | Collector name and its fixed execution position |
| **Status** | Effective `on`, `off`, or paused state after module and tracker settings are combined |
| **Interval** | Configured scheduler cadence, displayed in minutes |
| **Scheduled** checkbox | Enable or disable only that tracker; takes effect on the next scheduler cycle |
| **Last scheduled run** | Latest unattended module run recorded by the scheduler |

Windchill Monitoring exposes Transaction List (Failures), WVS Jobs Queue, Worker (Job) Statistics,
Cadadmin Checked-Out Objects, Change Report, Distribution Targets, and ONR Document History.
Operations Center exposes its registered email, failure, incident, Azure, and PTC collectors. The
order shown is the order used during an unattended cycle.

## Access and safety

Only admins can view or change these controls. Before disabling a production collector, check which
dashboards, alerts, and digests consume its saved history. Re-enable it after maintenance so the
corresponding data does not become stale.

## Getting help

Click **?** in the top-right toolbar for the in-app topic list. Click the book icon on the left rail
to return to this full Help Center.
