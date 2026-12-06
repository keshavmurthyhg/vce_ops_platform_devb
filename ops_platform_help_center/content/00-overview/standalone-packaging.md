---
title: Standalone Modules
---

# Standalone Modules

**Admin-only feature.** Most modules can be packaged as a self-contained ZIP to run independently of
this server — handy for handing one tool to someone without giving them access to everything else.

```workflow
1. Open the download icon in the top-right toolbar (hidden for Viewer accounts)
2. Pick a module (or "All Modules" for the full platform) and what to include
3. Extract the ZIP on the target machine
4. pip install -r requirements.txt, then python app.py
```

The panel's **"Include help modules"** checkbox has no effect either way — help content is always
bundled into the package regardless of how it's set. Don't rely on unchecking it to produce a
smaller/help-free package.

There's no generated launcher script — running it is the same `python app.py` pattern as the combined
server, just scoped to that one module's blueprint, on its own port (see the port table in the repo
root `README.md`).

## What's included

- The module's own source, templates, static files, and help content
- The shared `common/` library
- A generated standalone `app.py` (built on the fly by `app.py`'s `_make_standalone_app()`), plus
  `requirements.txt`
- Data files and upload/output folder stubs, if selected

## Not offered for standalone download

- **Module Map** — it scans this platform's own codebase; there's nothing meaningful to scan once
  it's the only thing in the package.
- **Data Rehost / Release Manager** — both require live access to this platform's own PROD/TEST/DEVA
  environments, which only exists on this host. A standalone copy couldn't do its job.

## Standalone limitations

- Cross-module navigation (waffle menu entries to other modules) won't resolve — the package only
  contains the one module.
- No login system is included — a standalone package has no accounts of its own.
- Any live-Windchill/browser-automation feature still needs Edge + the same driver setup
  (`drivers/msedgedriver`) the full platform relies on.

## Desktop app builds

**Excel Merge** additionally ships as a pre-built Windows desktop executable (PyInstaller +
pywebview — `excel_merge/app_desktop.py`, `excel_merge/excel_merge_desktop.spec`) available from the
same download panel: a proper standalone `.exe`, not a Python package. Building one requires running
`pyinstaller <module>/<module>_desktop.spec --noconfirm --distpath dist --workpath build` ahead of
time — the download endpoint packages whatever's already built under `dist/`, it doesn't build on
demand. No other module has a desktop build yet.
