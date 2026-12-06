---
title: Document Converter
---

# Document Converter

**Category:** Reports & Documents · **URL:** `/converter`

Converts a Windchill RCA PowerPoint into slide-image previews, lets you assign slides/images to RCA
sections (Problem/Root Cause/Resolution), and exports a merged Word/PDF/PPT RCA document — and the
reverse: RCA text → a new PPT.

![Document Converter page](../../assets/screenshots/converter/converter.png)

## Workflow

```workflow
1. Upload a PPT — incident number is extracted from slide-1 metadata, with a filename-regex fallback
2. Slide thumbnails generate automatically (optionally skipping title slides)
3. Click a thumbnail to open it full-size in the Lightbox; assign slides/images to Problem / Root Cause / Resolution zones from there or the grid, edit RCA text
4. Generate: standard Word (auto-appends PPT slides), or the full RCA build with your zone assignments
5. Optionally reverse the flow: build a new PPT from RCA text/images
6. Download individually, as an images ZIP, or the generated PPTX
```

The incident-extraction step is a real gate — the request fails if no valid incident number (8+
characters, matching `INC\d{6,}`) can be found in either the slide metadata or the filename.

## Slide grid

Toolbar has a **Collapse** toggle and **Select All / Clear selection** for bulk actions across
thumbnails. Slides already assigned to an RCA zone carry a **"✓ Pre-filled"** badge so you can see at
a glance what's already been used.

## Lightbox

Click any slide thumbnail to open it full-size in a Lightbox overlay — zoom, fit-to-screen, download,
and Prev/Next navigation between slides without closing it. From inside the Lightbox you can also
**Add to RCA: Problem / Root Cause / Resolution** directly — the same zone-assignment action the grid
offers, without returning to it first. (No screenshot here — it only renders after a real PPT upload,
and this help center's capture tooling deliberately never uploads files.)

## Options

Just three controls: **Skip Titles** and **Skip Dividers** toggles (excluded from thumbnail
generation), **Slide DPI** (150/200/300), **Output Format**, and **Images in Report** (3 modes) — no
Section Manager, Template, Environment, or Language selection exists in this module. The PPT-creation
sub-tool (reverse flow) additionally offers slide selection, a Light/Dark theme, and a speaker-notes
toggle.

## Icon rail panels

**RCA Assignment** — assign slides/images to Problem/Root Cause/Resolution zones.
![RCA Assignment rail panel](../../assets/screenshots/converter/rail-rca-assignment.png)

**Download** — per-file, images-ZIP, and PPTX download buttons.
![Download rail panel](../../assets/screenshots/converter/rail-download.png)

**Options** — Skip Titles/Dividers, Slide DPI, Output Format, Images in Report — see Options above.
![Options rail panel](../../assets/screenshots/converter/rail-options.png)

## Clear Workspace

The one module where this isn't purely client-side: it also calls `POST /converter/clear-cache` to
purge the server's in-memory preview store and its on-disk slide-image cache
(`converter_routes.py: clear_cache()`), in addition to resetting the uploaded PPT, preview/slide
containers, generated filenames, RCA zone assignments, and every option checkbox/toggle in the
browser. See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for how every
other module's version compares.

## Key files

`converter/converter_routes.py` · `converter/module/converted_preview.py` ·
`converter/module/ppt_metadata.py` · `converter/module/ppt_creator.py` · `converter/module/ppt_to_doc.py` ·
`converter/help/converter_help.py`

Reuses [RCA Report Generator](report.html)'s `generate_word_doc_wrapper()` for the standard-Word path.
