---
title: Incident Closure
---

# Incident Closure

**Category:** Operations · **No home-page tile** — reached only from [Gantt](gantt.html)'s
"Mark Resolved" action on a SNOW incident item. Gated on the same `gantt` module-access grant as
Gantt itself, rather than its own permission entry.

Auto-resolves linked vendor tickets/Azure items/support emails and packages an RCA document +
checklist export + incident-scoped Gantt report into one downloadable zip.

## Workflow

```workflow
1. Preview: read-only look at linked vendor tickets, Azure items, support emails, and the checklist summary
2. Upload any closing PPT attachments (.ppt/.pptx only, 40MB per file)
3. Server builds an RCA docx, a checklist xlsx, and an incident-scoped Gantt xlsx — one shared timestamp
4. Incident and every linked item flip to resolved locally — no write-back to real Azure DevOps/PTC/SNOW
5. Zip downloads as <IncidentNumber>_<DDMonYYYY>_<HHMMSS>.zip
```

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
