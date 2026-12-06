---
title: Settings & Themes
---

# Settings & Themes

Click the **⚙ gear icon** in the top-right toolbar on any page to open Settings. What you see depends
on your role.

## Appearance — every user can change this

| Setting | Options |
|---|---|
| Theme | Light, Dark, System, Snow (navy), Windchill (WC UI) |
| Accent color | Any swatch, applies instantly |
| Font size | Small, Medium, Large |
| Font style | Any of the offered families |
| Text color override | Optional, applies instantly |

All Appearance changes apply immediately — no reload — and are remembered **per-browser**, not per
account. Your choice lives in this browser's `localStorage`; it won't follow you to a different
machine or browser, and clearing site data resets it to default.

```workflow
1. Click the gear icon (top-right toolbar)
2. Open Appearance
3. Pick a Theme / accent / font
4. Change applies instantly, everywhere in the app
```

![Settings modal — Appearance tab, visible to every role](../../assets/screenshots/platform_ui/settings-appearance.png)

### The 5 themes

- **Light** — default.
- **Dark** — full dark palette across every module, table, and modal.
- **System** — follows the OS light/dark preference, and updates live if the OS setting changes while
  the app is open.
- **Snow** — a navy-accented variant (`index_snow_ui.html` / `main_snow_ui.html` alternate templates).
- **Windchill** — mimics the Windchill web UI's own look, for a lower-friction transition when
  switching between this platform and Windchill itself.

| Light (default) | Dark |
|---|---|
| ![Home page, Light theme](../../assets/screenshots/home/home-quicklaunch.png) | ![Home page, Dark theme](../../assets/screenshots/home/home-dark-theme.png) |

![Home page, Snow theme](../../assets/screenshots/home/home-snow-theme.png)

![Home page, Windchill theme](../../assets/screenshots/home/home-windchill-theme.png)

## Admin-only tabs — not applicable to Viewers at all

**Viewers only ever see the Appearance tab.** The other four tabs are missing entirely from a
Viewer's settings modal — not grayed out, not read-only, simply not in the left-nav list — because
they change things that affect *every* user of the platform, not just the person editing them:

| Tab | Viewer sees it? | Configures |
|---|---|---|
| Files & Paths | ❌ Admin only | Upload/output folder locations |
| Data Sources | ❌ Admin only | Which data source (live API vs. local Excel/CSV) feeds each tracker — mirrors the `USE_SNOW_API` / `USE_AZURE_API` / `USE_PTC_API` toggles in `common/config.py` |
| Account | ❌ Admin only | Company/environment credentials — SNOW/Azure/PTC/Windchill URLs and usernames (`data/company_config.json`); secrets go to `.env` and are never displayed back, only a "configured/not configured" flag |
| Dashboard | ❌ Admin only | Home page tile defaults — which tiles appear in Quick Launch by default |

Changes to `common/config.py`-backed values (data source toggles, account fields) require an app
restart to take effect — they're read once at import time.

| Files & Paths | Data Sources |
|---|---|
| ![Settings modal — Files & Paths tab](../../assets/screenshots/platform_ui/settings-files-paths.png) | ![Settings modal — Data Sources tab](../../assets/screenshots/platform_ui/settings-data-sources.png) |

| Account | Dashboard |
|---|---|
| ![Settings modal — Account tab](../../assets/screenshots/platform_ui/settings-account.png) | ![Settings modal — Dashboard tab](../../assets/screenshots/platform_ui/settings-dashboard.png) |

## Module-specific settings

Several modules carry their own settings panel behind the icon rail — automation schedules (DCN
Analytics, Windchill Monitoring), server-name mapping (Operations Center), ignore-pattern rules
(Release Manager), and so on. These are documented on each module's own help page and are, with rare
exception, also admin-only, for the same reason as the platform-wide admin tabs: they affect shared,
not personal, state. A module that has any settings of its own adds a **Module Settings** button to
its icon rail — see [UI Nomenclature](ui-nomenclature.html).

## Download Panel — admin only

The download icon (top-right toolbar, admin only) opens a separate panel from Settings — see
[Standalone Modules](standalone-packaging.html) for the full workflow.

![Download panel — package a module as a standalone ZIP or desktop app](../../assets/screenshots/platform_ui/download-panel.png)
