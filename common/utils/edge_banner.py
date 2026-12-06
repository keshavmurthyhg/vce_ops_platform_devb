"""Label pages in a dedicated OPS Edge debug session without taking tab focus."""
import json
import threading
import time
import urllib.request

_workers = {}
_lock = threading.Lock()


def banner_script(environment, port, wc_environment=None):
    """Build the shared Edge badge, optionally with a distinct WC target."""
    label = f"OPS Platform | {environment} | {port}"
    ops_label = f"OPS {environment}"
    wc_label = f"WC {wc_environment}" if wc_environment else ""
    port_label = f"EDGE {port}"
    # Match common.css .brand-env-badge (DEVA uses its default gray).
    color = {"PROD": "#22c55e", "TEST": "#f59e0b", "DEV": "#3b82f6"}.get(environment, "#64748b")
    return """(() => {
      if (window.top !== window || !document.documentElement) return;
      const id = '__ops_platform_environment_banner__';
      let host = document.getElementById(id);
      const login = document.getElementById('globalUser');
      const hasHeader = login && login.getClientRects().length;
      const isRapid = /(^|\\.)rapid\\.volvogroup\\.net$/i.test(location.hostname);
      if (!host) {
        host = document.createElement('div');
        host.id = id;
        const root = host.attachShadow({mode:'open'});
        const badge = document.createElement('div');
        badge.id = 'environment';
        root.appendChild(badge);
        document.documentElement.appendChild(host);
      }
      // Keep the overlay outside header containers so fallback placement is
      // not clipped when a page hides or replaces its header.
      if (host.parentNode !== document.documentElement) document.documentElement.appendChild(host);
      const shared = 'position:fixed!important;z-index:2147483647!important;pointer-events:none!important;display:block!important;';
      if (isRapid) {
        // RAPID's Volvo wordmark is a CSS-rendered header asset rather than
        // a stable image node.  Anchor to its fixed header slot.
        host.style.cssText = shared +
          'top:28px!important;bottom:auto!important;left:138px!important;transform:none!important';
      } else if (hasHeader) {
        const rect = login.getBoundingClientRect();
        host.style.cssText = shared + 'bottom:auto!important;left:' + (rect.right + 12) + 'px!important;top:' + (rect.top + rect.height / 2) + 'px!important;transform:translateY(-50%)!important';
      } else {
        host.style.cssText = shared + 'top:8px!important;bottom:auto!important;left:60%!important;transform:translateX(-50%)!important';
      }
      const badge = host.shadowRoot.getElementById('environment') || host.shadowRoot.firstChild;
      badge.style.cssText = WC_LABEL
        ? 'display:inline-block;padding:2px 7px;border-radius:9px;color:white;font:700 10px/14px Segoe UI,sans-serif;letter-spacing:0.04em;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.28)'
        : 'display:inline-block;padding:1px 5px;border-radius:8px;color:white;font:700 9px/13px Segoe UI,sans-serif;letter-spacing:0.04em;white-space:nowrap';
      badge.textContent = WC_LABEL ? OPS_LABEL : LABEL;
      badge.style.background = COLOR;
      let wcBadge = host.shadowRoot.getElementById('wc-environment');
      let portBadge = host.shadowRoot.getElementById('edge-port');
      if (WC_LABEL) {
        if (!wcBadge) {
          wcBadge = document.createElement('span');
          wcBadge.id = 'wc-environment';
          host.shadowRoot.appendChild(wcBadge);
        }
        if (!portBadge) {
          portBadge = document.createElement('span');
          portBadge.id = 'edge-port';
          host.shadowRoot.appendChild(portBadge);
        }
        wcBadge.textContent = WC_LABEL;
        wcBadge.style.cssText = 'display:inline-block;margin-left:4px;padding:2px 7px;border:1px solid rgba(255,255,255,.7);border-radius:9px;background:#334155;color:#fff;font:700 10px/12px Segoe UI,sans-serif;letter-spacing:.04em;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.28)';
        portBadge.textContent = PORT_LABEL;
        portBadge.style.cssText = 'display:inline-block;margin-left:4px;padding:2px 7px;border-radius:9px;background:#111827;color:#e5e7eb;font:700 10px/14px Consolas,monospace;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.28)';
      } else {
        wcBadge?.remove();
        portBadge?.remove();
      }
    })()""".replace("OPS_LABEL", json.dumps(ops_label)).replace(
        "WC_LABEL", json.dumps(wc_label)).replace(
        "PORT_LABEL", json.dumps(port_label)).replace(
        "LABEL", json.dumps(label)).replace("COLOR", json.dumps(color))


def wait_timer_script(seconds, label="Waiting"):
    """Return browser JS that shows a countdown beside the environment badge."""
    return """(() => {
      const deadline = Date.now() + SECONDS * 1000;
      const attach = () => {
        let timerWindow = window;
        try { if (window.top && window.top.document) timerWindow = window.top; } catch (_) {}
        const host = timerWindow.document.getElementById('__ops_platform_environment_banner__');
        if (!host || !host.shadowRoot) {
          if (Date.now() < deadline) setTimeout(attach, 250);
          return;
        }
        const root = host.shadowRoot;
        let timer = root.getElementById('wait-timer');
        if (!timer) {
          timer = timerWindow.document.createElement('div');
          timer.id = 'wait-timer';
          root.appendChild(timer);
        }
        if (timerWindow.__opsWaitTimerInterval) timerWindow.clearInterval(timerWindow.__opsWaitTimerInterval);
        const render = () => {
          const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
          const minutes = Math.floor(remaining / 60);
          const secs = String(remaining % 60).padStart(2, '0');
          timer.textContent = TIMER_LABEL + ' ' + minutes + ':' + secs;
          timer.style.cssText = 'display:inline-block;margin-left:4px;padding:1px 6px;border-radius:8px;background:#111827;color:#fff;font:700 9px/13px Segoe UI,sans-serif;letter-spacing:.02em;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.35)';
          if (remaining === 0) {
            timerWindow.clearInterval(timerWindow.__opsWaitTimerInterval);
            timerWindow.__opsWaitTimerInterval = null;
          }
        };
        render();
        timerWindow.__opsWaitTimerInterval = timerWindow.setInterval(render, 250);
      };
      attach();
    })()""".replace("SECONDS", str(max(0, int(seconds)))).replace(
        "TIMER_LABEL", json.dumps(str(label)))


def clear_wait_timer_script():
    return """(() => {
      let timerWindow = window;
      try { if (window.top && window.top.document) timerWindow = window.top; } catch (_) {}
      if (timerWindow.__opsWaitTimerInterval) timerWindow.clearInterval(timerWindow.__opsWaitTimerInterval);
      timerWindow.__opsWaitTimerInterval = null;
      const host = timerWindow.document.getElementById('__ops_platform_environment_banner__');
      host?.shadowRoot?.getElementById('wait-timer')?.remove();
    })()"""


def show_wait_timer(driver, seconds, label="Waiting"):
    try:
        driver.execute_script(wait_timer_script(seconds, label))
    except Exception:
        pass


def clear_wait_timer(driver):
    try:
        driver.execute_script(clear_wait_timer_script())
    except Exception:
        pass


def wait_with_timer(driver, seconds, label="Waiting"):
    """Sleep while displaying a countdown in the current Edge tab/popup."""
    show_wait_timer(driver, seconds, label)
    try:
        time.sleep(seconds)
    finally:
        clear_wait_timer(driver)


def refresh_banners(port, environment, wc_environment=None):
    """Refresh every web tab, including popups, via its own CDP connection."""
    import websocket
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
        targets = json.load(response)
    for target in targets:
        if target.get("type") != "page" or not target.get("url", "").startswith(("https://", "http://")):
            continue
        connection = None
        try:
            connection = websocket.create_connection(
                target["webSocketDebuggerUrl"], timeout=2, suppress_origin=True)
            connection.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                       "params": {"expression": banner_script(
                                           environment, port, wc_environment)}}))
            connection.recv()
        except Exception:
            pass  # Tabs can close or navigate between discovery and evaluation.
        finally:
            if connection is not None:
                connection.close()


def watch_banners(port, environment, wc_environment=None):
    failures = 0
    while failures < 30:
        try:
            refresh_banners(port, environment, wc_environment)
            failures = 0
        except Exception:
            failures += 1
        time.sleep(2)


def ensure_banner_worker(port, environment, wc_environment=None):
    config = (environment, wc_environment)
    with _lock:
        entry = _workers.get(port)
        worker = entry[1] if isinstance(entry, tuple) else entry
        existing_config = entry[0] if isinstance(entry, tuple) else None
        if worker is None or not worker.is_alive() or existing_config != config:
            worker = threading.Thread(
                target=watch_banners,
                args=(port, environment, wc_environment),
                daemon=True,
            )
            _workers[port] = (config, worker)
            worker.start()


if __name__ == "__main__":
    import sys
    watch_banners(int(sys.argv[1]), sys.argv[2])
