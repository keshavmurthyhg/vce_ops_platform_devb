---
title: ServiceNow Archived Incident Links
---

# ServiceNow Archived Incident Links

This article explains how Ops Platform links to incidents that ServiceNow has moved from the active
`incident` table to the archive `ar_incident` table. The incident number keeps its original active
ServiceNow link. A separate retry icon or **archive** link opens the same number from `ar_incident`.

## Why the previous links stopped working

The previous link queried the active incident table:

```text
https://volvoitsm.service-now.com/nav_to.do?uri=incident.do?sysparm_query=number=INC108308006
```

After ServiceNow archives an incident, the record is no longer returned by `incident.do`. ServiceNow
shows **Record not found** even though the same incident remains available from `ar_incident.do`.

The archive link queries the archived incident table instead:

```text
https://volvoitsm.service-now.com/now/nav/ui/classic/params/target/ar_incident.do%3Fsysparm_query%3Dnumber%3DINC108308006
```

## Current Ops Platform behavior

```workflow
1. The user selects the incident number and ServiceNow opens the original active incident URL
2. If ServiceNow reports Record not found, the user returns to Ops Platform or the exported document
3. The user selects the retry icon or archive link beside the incident number
4. ServiceNow opens the same incident number from ar_incident.do
5. Both links use the user's existing ServiceNow session
```

The implementation is located in:

- `common/utils/links.py` — canonical incident URL used by Operations Center, Command Center,
  preview/export services, UI links, Word hyperlinks and PDF hyperlinks
- `report/module/ppt_creator.py` — PowerPoint hyperlink path

The incident number is a query value only. Ops Platform does not load, copy or modify the
ServiceNow record when a user follows the link.

## How archive status is identified

It is not identified automatically. The active link remains the default, and the user selects the
archive retry action only when ServiceNow reports **Record not found**.

Ops Platform cannot reliably inspect the result after opening ServiceNow in a new tab. The
ServiceNow page is on a different origin, requires the user's authenticated ServiceNow session, and
browser cross-origin protections prevent Ops Platform JavaScript from reading whether that page
contains **Record not found**.

This preserves the established behavior for current incidents and provides an explicit fallback for
archived incidents without guessing from incident number or age.

## Recommended active and archive routing

Use one of these approaches if both active and archived incidents must be supported from the same
interface:

| Approach | How it works | Reliability |
|---|---|---|
| ServiceNow-provided universal resolver | ServiceNow supplies one URL or server-side redirect that searches `incident` and `ar_incident` | Best; routing stays with the system of record |
| Source metadata | The collector/API provides a table or archived flag, and Ops Platform selects `incident.do` or `ar_incident.do` before rendering | Reliable when the metadata is authoritative and refreshed |
| Two explicit links | Display **Open active** and **Open archived** actions for the same incident | Reliable and simple, but requires one extra user choice |
| Number or age cutoff | Infer archive status from incident number or creation date | Not recommended; archival schedules change and can misroute records |

Do not detect archive status by scraping the ServiceNow page opened in the user's browser. It is
fragile, blocked by cross-origin controls, and depends on a particular ServiceNow page layout.

## Troubleshooting

| Symptom | Meaning | Action |
|---|---|---|
| ServiceNow asks for sign-in | The browser has no current ServiceNow session | Sign in, then reopen the incident link |
| Archive page shows Record not found | The record may still be active, the number may be incorrect, or access may be restricted | Search the incident number in ServiceNow and try the active incident table |
| Incident number opens `incident.do` | Expected primary behavior | Use the adjacent retry/archive link only if ServiceNow reports Record not found |
| Export has no archive retry link | The document was generated before this change; hyperlinks are embedded at export time | Regenerate the document |
| Link text is correct but the target is wrong | A generator may be bypassing the shared link utility | Check the shared utility and the PowerPoint URL constant, then run the archive-link regression tests |

## Verification

For a known archived incident such as `INC108308006`, generate or open a link and confirm that:

1. Selecting `INC108308006` opens the original `incident.do` URL.
2. A retry icon or **archive** link is displayed beside the incident number.
3. The retry target contains `ar_incident.do` and ends with `sysparm_query%3Dnumber%3DINC108308006`.
4. ServiceNow displays **Archive Incident** and the expected incident number after selecting retry.
5. Newly generated Word, PDF, PowerPoint and Command Center Excel previews contain both choices.

Automated regression coverage is in `tests/test_servicenow_archive_links.py` and
`tests/test_command_center_preview_export.py`.

