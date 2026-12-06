---
title: Incident Closure
---

# Incident Closure

**Category:** Operations · **No home-page tile** — reached only from [Gantt](gantt.html)'s
"Mark Resolved" action on a SNOW incident item. Gated on the same `gantt` module-access grant as
Gantt itself, rather than its own permission entry.

Auto-resolves linked vendor tickets/Azure items/support emails and packages an RCA document +
checklist export + incident-scoped Gantt report into one downloadable zip.

![Close Incident preview](../../assets/screenshots/gantt/modal-close-incident.png)

## Workflow

```workflow
1. Preview: read-only look at linked vendor tickets, Azure items, support emails, and the checklist summary
2. Upload any closing PPT attachments (.ppt/.pptx only, 40MB per file)
3. Server builds an RCA docx, a checklist xlsx, and an incident-scoped Gantt xlsx — one shared timestamp
4. Incident and every linked item flip to resolved locally — no write-back to real Azure DevOps/PTC/SNOW
5. Zip downloads as <IncidentNumber>_<DDMonYYYY>_<HHMMSS>.zip
```

If the linked checklist isn't fully cleared (any pending/failed items remain), the Preview step's
summary panel shows an inline "⚠ Not fully cleared" hint — informational only, it doesn't block
closing the incident.

## Complete closing procedure

1. In Gantt, open the SNOW incident through **Edit Item**, a daily progress cell, or its context
   menu and choose a Resolved status.
2. Review or complete the **Incident Checklist**. Record Pass, Fail, or N/A and comments for the
   applicable Intake & Triage, Diagnosis, Resolution, Validation, and Closure checks. Administrators
   can continue when incomplete, but the closure preview clearly reports pending and failed counts.
3. Confirm the resolve action. Gantt opens **Close Incident** and loads a read-only preview; no item
   is changed merely by opening this dialog.
4. Review **Will be auto-resolved with this incident**. Vendor tickets, Azure bugs/stories, and
   support emails are found through their incident relationships and displayed before closure.
5. Review the checklist percentage and Pass/Fail/N/A/Pending totals.
6. Optionally attach one or more `.ppt` or `.pptx` closure decks, up to 40 MB per file. Attachments
   are included unchanged in the final ZIP.
7. Choose **Close & Generate Report**. The server generates the RCA Word document, checklist Excel
   workbook, and incident-scoped Gantt Excel workbook using one shared timestamp, then adds any
   closure decks.
8. After successful generation, the incident and discovered linked items are marked Resolved in the
   local Gantt store and the browser downloads the closure ZIP. This does not write status changes
   back to ServiceNow, Azure DevOps, PTC, Outlook, or Windchill.
9. Retain the ZIP with the operational closure record and verify the Gantt row and Closed Report.

If preview loading fails, close the dialog and verify the incident still exists in Gantt. If report
generation fails, the dialog shows the error and leaves the incident open so the problem can be
corrected and retried. **Cancel** or the × button closes the preview without changing any status.

The RCA document reuses [Report](../03-reports-documents/report.html)'s own `generate_word_doc_wrapper()`,
falling back to a minimal document built from Gantt's daily-progress notes if the incident has since
dropped out of `data/Snow.xlsx`.

## How items get linked

`incident_closure/module/linkage_service.py`:

- **Vendor tickets** — direct `parent_ref` field on the item
- **Azure bugs/stories** — regex-extracted Azure DevOps URLs pasted into SNOW notes
- **Support emails** — the same reference-matching Gantt itself uses (`_extract_email_ref`)

## Key files

`incident_closure/closure_routes.py` · `module/linkage_service.py` · `module/zip_builder.py` ·
`module/rca_export_service.py` · `module/checklist_export_service.py` · `module/gantt_export_service.py`

Its own help topics live inside Gantt's in-app help ("Incident Checklist" and "Closing an
Incident") rather than a separate help flyout, since it's never navigated to on its own.
