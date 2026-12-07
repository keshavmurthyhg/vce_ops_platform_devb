# Knowledge Base: Add a New OPS Platform Environment and Wire Its Release Manager Restart

## Purpose

This guide explains how to add a new OPS Platform environment to the standalone Admin Console and connect that environment's Release Manager **Restart now** button to the Admin Console.

It is written for beginners. Each step explains what to change, why it is required, how to deploy it, and how to diagnose common failures.

The examples use the DEVB integration:

| Setting | Example value |
|---|---|
| Display name | `DEVB` |
| Admin Console key | `devb` |
| Application folder | `C:\Users\a447927\Desktop\vce_ops_platform_devb` |
| Application port | `6100` |
| Admin Console folder | `C:\Users\a447927\Desktop\vce_ops_platform` |
| Admin Console URL | `http://127.0.0.1:8090` |

Replace these example values when adding another environment.

## Understand the Two Applications

The integration crosses two separate applications:

```text
Release Manager in the environment
        |
        | POST /api/release-manager/restart
        v
Environment backend maps label to Admin Console key
        |
        | POST http://127.0.0.1:8090/api/<key>/restart
        v
Standalone Admin Console stops and starts the environment
        |
        | GET /api/status
        v
Release Manager polls until the expected port is running
```

The environment application must not implement its own process-killing logic. The standalone Admin Console already owns process control, launch logs, restart history, cooldown protection, and elevated-stop handling.

## Before You Start

Collect and confirm all four values before editing code:

1. A unique uppercase display name, such as `DEVB`.
2. A unique lowercase route key, such as `devb`.
3. The absolute application folder.
4. The port used by the application's main `app.py`.

Check the application port in the environment's root `app.py`:

```python
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6100, ...)
```

Also verify that the environment has:

```text
<environment folder>\app.py
<environment folder>\venv\Scripts\python.exe
```

Do not reuse another environment's port or route key.

## Part 1: Add the Environment to the Admin Console

Work in the standalone Admin Console repository:

```text
C:\Users\a447927\Desktop\vce_ops_platform
```

### Step 1. Register the environment card

Open `app.py` and find `ENVIRONMENTS`.

Add one entry:

```python
ENVIRONMENTS = {
    # Existing environments remain here.
    "devb": {
        "label": "DEVB",
        "dir": os.path.join(DESKTOP, "vce_ops_platform_devb"),
        "port": 6100,
    },
}
```

What each field means:

| Field | Meaning |
|---|---|
| `devb` | Internal URL/API key. It becomes `/api/devb/restart`. |
| `label` | Text displayed on the Admin Console card. |
| `dir` | Folder containing the environment's `app.py` and virtual environment. |
| `port` | Port used for running-state checks, stop, restart, and share links. |

The template loops over `ENVIRONMENTS`, so this one registry entry automatically supplies the card, status polling, users, logs, quick links, automation controls, and scheduled-restart row.

Important: existing Admin Console keys may be historical and may not match their labels. For example, an old key named `prod` can control the card labeled DEVA. Always map by observed configuration, not by guessing from a key name.

### Step 2. Allow elevated stop for the new port

Open `process_utils.py` and find `_stop_with_elevation()`.

Add the new port to its allowlist:

```python
def _stop_with_elevation(port):
    if port not in (5000, 6020, 6100, 7020):
        return False, ["Elevation is only supported for configured environment ports."]
```

Why this is required: when Windows denies ordinary termination access, the desktop Admin Console can request administrator approval. The allowlist prevents that elevated helper from stopping arbitrary ports.

Never replace this allowlist with “allow every port.”

### Step 3. Add the environment to Admin Console diagnostics

Open `diagnose_admin.py`.

Add the environment to the UI fixture:

```python
environments = {
    key: dict(label=label, port=port, dir="", has_release_manager=True,
              has_data_rehost=True)
    for key, label, port in [
        ("dev", "PROD", 5000),
        ("prod", "DEVA", 6020),
        ("devb", "DEVB", 6100),
        ("test", "TEST", 7020),
    ]
}
```

Add it to the process checks too:

```python
for label, folder, port in (
    ("PROD", "vce_ops_platform_prod", 5000),
    ("DEVA", "vce_ops_platform_deva", 6020),
    ("DEVB", "vce_ops_platform_devb", 6100),
    ("TEST", "vce_ops_platform_test", 7020),
):
```

Without these changes, the environment may work but the diagnostic tool will report missing or unexpected cards and will not inspect its startup files or restart permissions.

### Step 4. Update fixed user-facing environment text

Search Admin Console source for fixed lists such as:

```text
PROD, DEVA and TEST
all three environments
DEV/PROD/TEST
```

For example, update the diagnostic progress message in `static/js/admin.js`:

```javascript
diagnosticStatus.textContent = "Checking PROD, DEVA, DEVB and TEST...";
```

Prefer dynamic text when practical. Comments and help text should not claim there are only three environments after a fourth is added.

## Part 2: Wire the Environment's Release Manager Restart Button

Work in the new environment repository, for example:

```text
C:\Users\a447927\Desktop\vce_ops_platform_devb
```

### Step 5. Add the launcher key and expected port

Open `release_manager/release_manager_routes.py`.

Find these registries:

```python
LAUNCHER_BASE_URL = "http://127.0.0.1:8090"
LAUNCHER_ENV_KEYS = {
    "DEVA": "prod",
    "DEVB": "devb",
    "TEST": "test",
    "PROD": "dev",
}
RESTART_ENV_PORTS = {
    "DEVA": 6020,
    "DEVB": 6100,
    "TEST": 7020,
    "PROD": 5000,
}
```

`LAUNCHER_ENV_KEYS` converts the Release Manager's uppercase environment name into the Admin Console's internal route key.

For DEVB, the resulting request is:

```text
POST http://127.0.0.1:8090/api/devb/restart
```

`RESTART_ENV_PORTS` is an independent safety check. When Release Manager polls `/api/status`, it verifies that the returned DEVB entry is for port 6100. A wrong mapping fails safely instead of declaring the wrong application healthy.

Both dictionaries must be updated together.

### Step 6. Make the frontend show a restart button

Open `release_manager/statics/release_manager.js` and locate `RESTARTABLE_ENVS`:

```javascript
const RESTARTABLE_ENVS = ['DEV', 'DEVA', 'DEVB', 'TEST', 'PROD'];
```

Add the uppercase environment name if it is not present.

This list controls whether the completion prompt displays only text or also renders a **Restart <environment> now** button. It does not provide backend authorization or process control; the Python mappings from Step 5 are still required.

### Step 7. Update the static asset version when caching is a risk

The Release Manager template loads its JavaScript from `release_manager/templates/release_manager.html`.

If clients can cache an older file, update the asset version parameter:

```html
<script src="{{ url_for('release_manager.static',
    filename='release_manager.js', v='20261207-new-environment') }}"></script>
```

Use the project's established version convention. This forces browsers to request the new JavaScript URL.

## Part 3: Add Regression Tests

Create a focused test, for example `tests/test_release_manager_new_environment_restart.py`.

### Test the restart route mapping

```python
from unittest.mock import Mock, patch
from flask import Flask

from release_manager import release_manager_routes as routes

flask_app = Flask(__name__)


@patch.object(routes, "is_admin", return_value=True)
@patch.object(routes.requests, "post")
def test_devb_restart_uses_admin_console_devb_route(post, _is_admin):
    post.return_value = Mock(ok=True, json=lambda: {"ok": True})

    with flask_app.test_request_context(json={"target": "DEVB"}):
        response = routes.api_restart_env()

    assert response.status_code == 200
    post.assert_called_once_with(
        "http://127.0.0.1:8090/api/devb/restart", timeout=5
    )
```

### Test the expected recovery port

```python
@patch.object(routes, "is_admin", return_value=True)
@patch.object(routes.requests, "get")
def test_devb_restart_status_requires_port_6100(get, _is_admin):
    launcher_response = Mock()
    launcher_response.raise_for_status.return_value = None
    launcher_response.json.return_value = [
        {"key": "devb", "port": 6100, "running": True}
    ]
    get.return_value = launcher_response

    with flask_app.test_request_context(query_string={"target": "DEVB"}):
        response = routes.api_restart_status()

    assert response.status_code == 200
    assert response.get_json()["port"] == 6100
    assert response.get_json()["running"] is True
```

Mock the Admin Console HTTP calls. A unit test must never stop or restart a live environment.

Run the focused tests:

```powershell
python -m pytest tests/test_release_manager_new_environment_restart.py -q -p no:cacheprovider
```

Also run whitespace validation:

```powershell
git diff --check -- release_manager/release_manager_routes.py release_manager/statics/release_manager.js tests/test_release_manager_new_environment_restart.py
```

## Part 4: Deployment Order

The order matters because the Release Manager cannot call a route that the running Admin Console does not yet know.

### Step 8. Back up and review

Before deployment:

1. Review `git status --short` in both repositories.
2. Preserve unrelated changes; do not reset a dirty worktree.
3. Review the exact diffs for the files changed in this guide.
4. Confirm the new folder and port one final time.

### Step 9. Deploy and restart the Admin Console first

1. Put the Admin Console changes in `C:\Users\a447927\Desktop\vce_ops_platform`.
2. Close and reopen the Admin Console, or use its approved restart procedure.
3. Open `http://127.0.0.1:8090/api/status`.
4. Confirm an entry like:

```json
{
  "key": "devb",
  "label": "DEVB",
  "port": 6100
}
```

5. Confirm the DEVB card appears.

Do not continue if the running Admin Console still serves the old three-environment configuration.

### Step 10. Deploy the Release Manager changes

Copy or promote the environment-side changes into the new environment repository. Then restart that environment once from the Admin Console card.

This first restart cannot depend on the newly changed Release Manager button because the running environment process still has the old Python mappings loaded in memory.

After the environment is back online:

1. Sign in as an administrator.
2. Open Release Manager.
3. Complete a safe workflow that displays the restart prompt, or invoke the restart control in an approved test window.
4. Confirm the button reads **Restart DEVB now**.
5. Click it only when a restart is authorized.
6. Confirm the UI reports that DEVB returned online.
7. Confirm the Admin Console restart history records the manual restart.

## Verification Checklist

- [ ] New environment card appears in the Admin Console.
- [ ] Card shows the correct folder and port.
- [ ] Status detects the correct running process.
- [ ] Start, stop, and restart target only the new port.
- [ ] Launch log is stored under the new Admin Console key.
- [ ] Scheduled restart settings include the new environment.
- [ ] Automation controls include the new environment.
- [ ] Admin diagnostic recognizes the new card and process.
- [ ] Release Manager renders the new environment's restart button.
- [ ] Restart endpoint calls `/api/<new-key>/restart`.
- [ ] Readiness endpoint validates the new environment's exact port.
- [ ] Focused tests pass without touching a live process.

## Troubleshooting

### The Admin Console card does not appear

Likely causes:

- The running Admin Console was not restarted after editing `ENVIRONMENTS`.
- A different copy of the Admin Console is listening on port 8090.
- The environment entry was added to the wrong repository.
- A Python syntax error prevented the updated console from starting.

Checks:

```powershell
Invoke-RestMethod http://127.0.0.1:8090/api/status
```

Confirm the new key is in the response. Run the built-in Admin Console diagnostic to compare served files with local files.

### The card appears but says “No process listening”

Check that:

1. The configured port matches the environment's root `app.py`.
2. The application is actually listening on that port.
3. No other process owns the port.

Useful Windows checks:

```powershell
Get-NetTCPConnection -LocalPort 6100 -State Listen
Get-Process -Id <PID>
```

If the port is wrong in either repository, correct both the Admin Console `ENVIRONMENTS` entry and Release Manager `RESTART_ENV_PORTS`.

### Start fails with “venv python not found”

The Admin Console expects:

```text
<configured folder>\venv\Scripts\python.exe
```

Fix the folder name or create/install the environment's virtual environment using the approved project setup. Do not point the card at another environment's virtual environment.

### Stop or restart reports access denied

Possible causes:

- The environment was started by an elevated or different Windows session.
- The new port is missing from `_stop_with_elevation()`.
- The user cancelled the Windows administrator prompt.

Fixes:

1. Confirm the port is in the strict elevation allowlist.
2. Use the local desktop Admin Console.
3. Retry and approve the Windows prompt.
4. If the listener is a ghost or belongs to another session, inspect it in Task Manager's Details view with processes from all users visible.

### Release Manager shows a button but returns “No managed restart available”

The JavaScript list contains the environment, but `LAUNCHER_ENV_KEYS` does not.

Add the uppercase name and lowercase Admin Console key to `LAUNCHER_ENV_KEYS`, restart the environment application, and retry.

### Release Manager shows only text and no restart button

The environment is missing from `RESTARTABLE_ENVS`, or the browser is using cached JavaScript.

Fix the list, update the static asset version, restart the environment, and perform a hard refresh.

### Restart reports “Launcher mapping mismatch”

Release Manager found the expected key but the Admin Console returned a different port.

Treat this as a safety failure. Do not remove the check. Compare:

- Admin Console `ENVIRONMENTS[<key>]["port"]`
- Release Manager `RESTART_ENV_PORTS[<ENV>]`
- The environment's actual `app.run(..., port=...)`

All three must agree.

### Release Manager cannot reach the launcher

Confirm the Admin Console is running locally at `http://127.0.0.1:8090`.

```powershell
Invoke-WebRequest http://127.0.0.1:8090/api/status -UseBasicParsing
```

If the Admin Console uses another host or port by design, update `LAUNCHER_BASE_URL` through an approved configuration change. Do not silently fall back to direct process termination.

### Restart was requested but recovery times out

Release Manager polls for approximately 90 seconds. Check:

1. The Admin Console card and launch log.
2. Missing dependencies or Python import errors.
3. Port conflicts.
4. Whether startup normally takes longer than the polling window.
5. Whether the application started on a different port.

Fix the startup failure first. Increase the polling window only when measured healthy startup time justifies it.

### Endpoint tests return HTTP 401

The combined application has a global authentication gate. A Flask test client can be rejected before a patched route-level `is_admin()` is reached.

For focused unit tests, call the route function inside `Flask.test_request_context()` as shown above. Use a separate authenticated integration test when the goal is to test the full access-control stack.

Never weaken production authentication to make a test pass.

### Pytest reports access denied for its temporary directory

Use a writable explicit base directory:

```powershell
python -m pytest tests/test_release_manager_new_environment_restart.py `
  -q -p no:cacheprovider `
  --basetemp C:\Users\a447927\Desktop\vce_ops_platform_devb\tests\_tmp_new_env_restart
```

If managed filesystem policy still blocks cleanup, run the approved test command with the required workspace permission. Do not report success based only on partial test progress; confirm the final exit code and summary.

### Tests pass but the live button still uses old behavior

Python mappings are loaded when the environment process starts, and JavaScript may be cached by the browser.

Deploy in this order:

1. Restart the Admin Console.
2. Restart the environment once from the Admin Console card.
3. Reload Release Manager with the new static asset version.

## Rollback

If the new integration must be removed:

1. Disable any scheduled restart for the new environment.
2. Remove the environment from `LAUNCHER_ENV_KEYS` and `RESTART_ENV_PORTS`.
3. Remove it from `RESTARTABLE_ENVS`.
4. Restart the environment application.
5. Remove the Admin Console `ENVIRONMENTS` entry.
6. Remove its port from the elevation allowlist.
7. Remove it from Admin Console diagnostics and fixed UI text.
8. Restart the Admin Console.
9. Verify existing environment cards and restart routes still work.

Rollback should remove configuration and code only. It must not delete the environment folder, user data, release history, backups, or logs unless a separately approved retention procedure requires that deletion.

## Design Rules to Keep

1. One authoritative Admin Console registry controls process operations.
2. Release Manager proxies to the Admin Console; it does not kill processes directly.
3. Every environment has a unique key, folder, and port.
4. Restart readiness validates both the key and expected port.
5. Elevated stop remains restricted to explicitly approved ports.
6. Tests mock restart HTTP calls and never restart live applications.
7. Deployment restarts the Admin Console before the managed environment.
8. Existing dirty-worktree changes are preserved and reviewed, not reset.
