"""Non-blocking wait countdowns for OPS Edge debug tabs and popups.

This module owns all countdown rendering.  Automation modules only call the
small helpers below; failures in the optional UI never interrupt a collector.
"""
import json
import time


def wait_timer_script(seconds, label="Waiting"):
    """Return JavaScript that adds a countdown beside the environment badge."""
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
          // execute_script may currently be inside a Windchill iframe.  A
          // node created by that frame's document cannot be appended to the
          // top document's shadow root (WrongDocumentError), so always use
          // the document which owns the banner.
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
          timer.style.cssText = 'position:absolute;left:calc(100% + 4px);top:0;margin:0;padding:1px 6px;border-radius:8px;background:#111827;color:#fff;font:700 9px/13px Segoe UI,sans-serif;letter-spacing:.02em;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.35);pointer-events:none';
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
    """Show a best-effort countdown in the current top-level tab or popup."""
    try:
        driver.execute_script(wait_timer_script(seconds, label))
    except Exception:
        pass


def clear_wait_timer(driver):
    """Remove a countdown without allowing overlay errors to fail a job."""
    try:
        driver.execute_script(clear_wait_timer_script())
    except Exception:
        pass


def wait_with_timer(driver, seconds, label="Waiting"):
    """Sleep while displaying a countdown in the current tab or popup."""
    show_wait_timer(driver, seconds, label)
    try:
        time.sleep(seconds)
    finally:
        clear_wait_timer(driver)
