---
title: GZ Reader
---

# GZ Reader

**Category:** Diagnostics · **URL:** `/gz-reader`

Opens and analyzes `.gz` (or plain decompressed) Windchill exports — primarily `JMXData.gz` — via
in-browser streaming decompression. The server is only involved for the Split feature and summary
saves.

![GZ Reader page](../../assets/screenshots/gz_reader/gz-reader.png)

## Worked example: JMXData.gz

The supplied `JMXData.gz` is read locally in Edge. A completed load shows the detected format, row
count, page indicator and virtual table; it must not remain behind the Reading overlay.

![Loaded JMXData table](../../assets/screenshots/gz_reader/jmx-table-results.png)

Read left to right: Timestamp and User establish context; Component and MBean/Cache identify the
subsystem; Attribute names the metric; Value is the captured reading; Raw Segment preserves nearby
source text for validation. Use Raw Text when a parsed row looks ambiguous.

![JMXData raw-text view](../../assets/screenshots/gz_reader/jmx-raw-results.png)

File-open errors now exit the progress overlay and show the actual message. The reader tolerates the
current template's removed status fields, and next-page loading initializes its saved line offset
before reporting progress.

## Workflow

```workflow
1. Select a .gz (up to ~460MB compressed / ~3.7GB decompressed) or plain JMXData file
2. Format auto-detects from the first 64KB — JMX binary/XML/CSV/JSON/text
3. Browser streams and decompresses in 4MB chunks, extracting up to 500,000 rows into a virtual-scrolled table
4. Filter by timestamp range, Component namespace, MBean/Cache, or Value
5. Split (server-side): sync the file first, then stream-decompress into named chunk files for preview/download
6. Save Summary writes a .txt report server-side
```

## Parsing specifics

JMX detection requires at least 3 hits against a marker list (`wt.queue`, `wt.folder`, `wt.fv.`,
`wt.admin`, `com.ptc.core`, `com.ptc.windchill`, `wt.intersr`, `wt.method`, `wt.inf.`,
`fv.FileServers`, `esi.tgt`). Extracted columns: Timestamp, User, Component, MBean/Cache, Attribute,
Value, Raw Segment.

## Results view

A format pill (JMX/TEXT) shows what was auto-detected. **Raw Text / Chunks** view toggle, plus a
**Wrap** toggle for long lines. Large files paginate — **"⏩ Load Next 500k Rows"** plus a page
indicator, rather than one unbounded table. Each Split chunk gets its own tab with an individual
preview/download.

The toolbar's **"⬇ Download Decompressed"** button is currently non-functional — clicking it shows an
error directing you to use Split instead; use Split for a real downloadable file.

## Icon rail panels

**Open File** — the `.gz`/plain-file picker.
![Open File rail panel](../../assets/screenshots/gz_reader/rail-open-file.png)

**Split File** — server-side chunk-splitting controls.
![Split File rail panel](../../assets/screenshots/gz_reader/rail-split-file.png)

**Filter Records** — timestamp range, Component namespace, MBean/Cache, Value.
![Filter Records rail panel](../../assets/screenshots/gz_reader/rail-filter-records.png)

## Clear Workspace

Aborts any in-flight decompression and closes an open streaming connection if one is active, then
clears the loaded rows/headers/chunks, hides the result views, and clears the file picker. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`gz_reader/gz_reader_routes.py` · `gz_reader/module/gz_parser.py` · uploads `uploads/gz_reader/` ·
chunks/downloads in `outputs/` · `gz_reader/help/gz_reader_help.py`
