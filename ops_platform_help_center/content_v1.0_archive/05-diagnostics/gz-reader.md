---
title: GZ Reader
---

# GZ Reader

**Category:** Diagnostics · **URL:** `/gz-reader`

Opens and analyzes `.gz` (or plain decompressed) Windchill exports — primarily `JMXData.gz` — via
in-browser streaming decompression. The server is only involved for the Split feature and summary
saves.

![GZ Reader page](../../assets/screenshots/gz_reader/gz-reader.png)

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
