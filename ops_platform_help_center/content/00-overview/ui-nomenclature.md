---
title: UI Nomenclature
---

# UI Nomenclature

The names below are used consistently across every module's help topic (both this help center and the
in-app "?" flyout) — knowing them makes every other page in this help center easier to follow.

## Home page

![Home page with every region labeled: Top Bar, Waffle Menu, Top-Right Action Icons, Icon Rail](../../assets/diagrams/nomenclature-home.png)

| # | Name | What it is |
|---|---|---|
| 1 | **Top Bar** | The 48px dark bar present on every page — waffle menu, brand/environment badge, module name, global search, top-right action icons, avatar chip |
| 2 | **Waffle Menu** | Click the grid icon to switch modules without returning to the home page — shows your Quick Launch tiles plus a link to "Explore all modules" |
| 3 | **Top-Right Action Icons** | Help (**?**), Settings (gear), Event Viewer, Download Module Package (admin only), and the avatar chip (opens the user menu — Manage Users for admins, Sign out for everyone) |
| 4 | **Icon Rail** | The 48px vertical strip on the left of every module page. Always visible. Bottom-to-top: module-specific panel buttons, then Module Settings (if the module has any), then **Help Center** (opens this site in a new tab), then **Clear workspace** |
| — | **Quick Launch** | The home page's primary panel — your most-used modules, one row each |
| — | **All Modules** | The home page's right-hand panel — everything you have access to, grouped by category |

## A module page (fly panel open)

![Module page with Top Bar, Icon Rail, Fly Panel, Sub-Toolbar, and Main Content Area labeled](../../assets/diagrams/nomenclature-module-page.png)

| # | Name | What it is |
|---|---|---|
| 1 | **Top Bar** | Same as the home page's — waffle, module name in place of the brand, search, action icons |
| 2 | **Icon Rail** | This module's own panel buttons (Dashboard, Filters, Data Sources, etc. — different per module) plus the shared Help Center / Clear workspace pair at the bottom |
| 3 | **Fly Panel** | Slides in from the rail at a fixed 240px width when a rail button is clicked — filters, settings, or reference info for whichever rail button is active. Closed by clicking its **✕**, clicking the same rail button again, or <kbd>Esc</kbd> |
| 4 | **Sub-Toolbar** | The white bar directly under the top bar, right of the rail/fly panel — this module's own primary actions (tabs, Refresh, Export, etc.) |
| 5 | **Main Content Area** | The module's actual page content — scrolls independently of everything else |

## Clear Workspace

![Icon rail bottom cluster — Module Settings, Help Center, Clear workspace](../../assets/diagrams/rail-bottom-icons.png)

The broom icon at the bottom of every icon rail (below Help Center). It resets that **one module's**
own in-progress state back to a clean slate — never your account, session, or any other module.

Generically (`clearWorkspace()` in `common/static/js/common.js`, what a module gets unless it defines
its own version) it's a pure client-side reset: blanks every text input and file input on the page,
resets every dropdown to its first option, and clears a handful of preview containers. **Most modules
define their own, more precise version instead** — same idea, but scoped to that module's actual
fields (e.g. Search's clears its filter selects and date range; Release Manager's also clears the
manual sign-off attestation checkbox specifically so it can never carry over between releases). Each
module's own page documents exactly what its Clear Workspace clears. **Converter** is the one
exception that isn't purely client-side — it also calls the server to purge its preview cache/disk
cache. Nothing anywhere sends a request that deletes or changes shared platform data; it only ever
touches that browser tab's own in-progress work.

## Other named UI pieces (not pictured above)

| Name | What it is |
|---|---|
| **Help Dropdown** | Opens from the Top Bar's **?** icon — an Explorer-style flyout: a topics list on the right, with the selected topic's content sliding in on the left |
| **Settings Modal** | Opens from the Top Bar's gear icon — a left-nav + right-content dialog. Tab list depends on role: see [Settings & Themes](settings-themes.html) for exactly which tabs a Viewer sees versus an Admin |
| **Download Panel** | Opens from the Top Bar's download icon (admin only) — packages any module as a standalone ZIP or (Excel Merge only) a desktop `.exe`. See [Standalone Modules](standalone-packaging.html) |
| **Module Settings panel** | A rail-button panel (when a module has one) that's actually a table of contents into the Settings Modal, scoped to that module's own settings sections |
| **Rail Button** | Any button in the Icon Rail; clicking one opens the Fly Panel to that button's panel. A blue left-edge accent marks whichever one is currently active |
| **KPI card / tile** | The colored summary boxes at the top of dashboard-style modules (Operations Center, DCN Analytics, etc.) — a number plus a one-line label |
| **Version badge** | The small pill next to "Ops Platform" in the Top Bar (documented here as `v1.0.0`) — click it to open a popover with release notes, changed modules, and a link to Release Manager |
