# Help Modal Module

The help modal is a shared, two-pane flyout available from the `?` button in the platform header. The topic list is anchored on the right; selecting a topic opens its content panel to the left. On screens up to 720 px wide, the panes stack vertically.

## Ownership

| Concern | File |
| --- | --- |
| Shared markup and trigger | `common/templates/main.html` |
| Open, close, focus, hover, and compatibility behavior | `common/static/js/common.js` |
| Layout, themes, responsive rules, and motion | `common/static/css/common.css` |
| Module-specific help content | `<module>/help/*_help.py` or `common/help/*_help.py` |
| Module-specific loader | Usually the module template or JavaScript bundle |
| Help API route | The module's Flask routes, conventionally `/api/help/<module-id>` |

The shared DOM IDs are a compatibility contract. Do not rename `helpDropdown`, `helpDropdownContent`, `helpModalIndexPane`, `helpModalContentPane`, `helpModuleTitle`, or `helpContentTitle` without updating every module loader.

## Data contract

A help endpoint returns JSON in this shape:

```json
{
  "module_title": "Module documentation",
  "topics": [
    {
      "title": "Getting started",
      "content": "<h3>Getting started</h3><p>Topic HTML...</p>"
    }
  ]
}
```

`module_title` labels the topic pane. Each topic becomes a `.help-index-item`; its trusted server-provided `content` is inserted into `helpModalContentPane`. Do not pass untrusted user content through this field without sanitizing it on the server.

## Module integration

Each page exposes a global `loadModuleHelpData()` function. It should:

1. Resolve `helpModalIndexPane` and `helpModalContentPane`.
2. Show a loading state and fetch the module's help endpoint.
3. Set `helpModuleTitle` from `module_title`.
4. Create one `button.help-index-item` per topic.
5. On click, remove `.active-help-topic` from sibling buttons, activate the selected button, and insert its HTML into the content pane.
6. Select the first topic when content is available.
7. Replace the loading state with a visible error message if loading fails.

The shared `MutationObserver` notices new topic buttons, adds the delayed-hover behavior, opens the content panel when a topic becomes active, and moves keyboard focus to the first available topic.

Automation Controls and Notification Controls are exceptions: their common loader is registered in `common/static/js/common.js` because those pages intentionally keep their own JavaScript limited to operational controls.

## Interaction lifecycle

- `toggleHelpDropdown(event)` is called by the header trigger.
- `openHelpDropdown()` shows the flyout and overlay, updates `aria-expanded`, installs the topic observer, and calls the page loader.
- A topic click updates the content; the observer calls `_openContentPanel()`.
- `closeHelpContent()` collapses only the selected topic and returns focus to its topic button.
- `closeHelpDropdown()` closes both panes, clears hover state, and returns focus to the header trigger.
- Clicking the overlay or pressing `Escape` closes the flyout.
- `toggleHelpSystemModal()` and `closeHelpModal()` remain as legacy aliases for older modules.

## Accessibility and responsive behavior

The flyout is declared as a labelled modal dialog. The trigger exposes its expanded state, close buttons have accessible names, topic content exposes its hidden state, keyboard focus stays within the open dialog, and focus is restored on close. Keep these attributes in place when changing markup.

At widths of 720 px or less, content stacks above the topic list. `prefers-reduced-motion` disables the entrance and panel transitions. Any layout change must be checked in light and dark themes at desktop and narrow viewport widths.

## Modification checklist

- Preserve the shared IDs and global function names unless all consumers are migrated together.
- Keep loaders idempotent; help content is fetched every time the flyout opens.
- Use `textContent`/`innerText` for topic titles and module titles.
- Keep topic HTML in the help provider rather than hard-coding it in shared JavaScript.
- Verify empty, loading, success, and failed-request states.
- Verify mouse click, keyboard focus, `Escape`, overlay click, and both close buttons.
- Check that long module/topic titles truncate instead of changing panel width.
- Check light, dark, desktop, and narrow-screen layouts.

## Quick browser test

1. Open any module and activate the `?` button.
2. Confirm the first topic receives focus and its content opens.
3. Select another topic and confirm its title and body change.
4. Close only the content pane and confirm focus returns to the topic.
5. Press `Escape`; confirm the whole flyout closes and focus returns to `?`.
6. Repeat in dark mode and below 720 px viewport width.
