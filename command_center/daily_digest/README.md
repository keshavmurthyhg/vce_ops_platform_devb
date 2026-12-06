# Command Center Daily Digest

This isolated module builds the weekday operations email without changing the
existing daily/monthly digest automations.

## Timing and data rules

- 06:20 IST, Monday-Friday: waits for the normal 06:00 automation sequence,
  reuses every tracker completed since 06:00, and reruns only trackers with an
  older/missing success timestamp. The message is sent no later than 06:30;
  incomplete or late data blocks the send.
- 14:50 IST, Monday-Friday: current OPS/WM KPIs plus today's support
  `Action Required` details. Integration failure details cover yesterday and
  today.
- Saturday and Sunday runs exit without sending.
- The notification-control schedule and its manual trigger reuse successful
  tracker results up to 60 minutes old and refresh only stale/missing trackers.
  The morning scheduled task uses its 06:00 cutoff in `morning_refresh.py`.
  No existing collector implementation is changed.
- The recipient defaults to the requester's address and may be overridden on
  the command line.

## Commands

Preview without live automation or sending:

```powershell
python command_center/daily_digest/run_digest.py --period morning --skip-refresh
```

Refresh and send a one-recipient sample:

```powershell
python command_center/daily_digest/run_digest.py --period morning --send --recipient "keshavamurthy.hg@consultant.volvo.com"
```

Register the two Windows Scheduled Tasks from an interactive PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File command_center/daily_digest/register_tasks.ps1
```

Outlook and the authenticated Windchill Edge session must be available in the
same interactive Windows session.
