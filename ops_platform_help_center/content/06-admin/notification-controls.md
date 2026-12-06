---
title: Notification Controls
---

# Notification Controls

**Category:** Admin — **admin only** · **URL:** `/notification-controls`

Use this module to manage member email subscriptions for OPS notifications and to verify an
individual notification without waiting for its normal schedule.

![Notification Controls](../../assets/screenshots/notification_controls/notification-controls.png)

## How to use it

```workflow
1. Open Notification Controls from the Admin workspace
2. Review the notification and its subscribed members
3. Update the required subscriptions and save
4. Use the individual manual trigger only when a delivery test is intended
```

Subscription changes affect future deliveries. A manual trigger is a real notification action, not
a preview: confirm the recipients and notification type before running it. Delivery uses the same
configured OPS notification path as the corresponding scheduled alert or digest.

## Complete control reference

| Control/option | Meaning |
|---|---|
| **Member email** | Valid recipient address to add to the matrix |
| **Add member** | Adds an unsaved row with every notification initially cleared |
| Notification checkbox | Opts that row into or out of the notification named by its column |
| Send icon above a column | Immediately runs that notification for all enabled members after confirmation |
| **Remove** | Removes the member row locally; click Save changes to persist it |
| **Save changes** | Persists the complete member/subscription matrix |
| Status message | Reports unsaved changes, validation problems, job progress, completion, or failure |

Notification columns are **Command Center alerts**, **Command Center summary**, **Daily Ops digest**,
**PROD failure alerts**, **Monthly Ops digest**, **PROD access / IP changes**, **Support email alerts**,
and **Windchill alerts**.

## Access and safety

The module is visible only to admins. Treat manual triggers as outbound communication and avoid
repeating them while a previous request is still being processed.

## Getting help

Click **?** in the top-right toolbar for concise in-app guidance. Click the book icon on the left
rail for the full Help Center.
