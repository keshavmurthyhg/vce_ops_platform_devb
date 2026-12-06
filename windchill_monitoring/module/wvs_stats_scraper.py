"""
wvs_stats_scraper.py  WVS Job Statistics scraper (manual-click mode)
Workflow:
  1. Open Job Statistics popup via Actions -> Job Statistics
  2. User clicks 'Display Summary Statistics' manually in Edge
  3. Script waits for frame to clear then repopulate
  4. Parses + saves to worker_stats_history.csv

v2 fix: MIN_GROWTH lowered to 500b (actual data growth is ~1170b, not 5000b)
        Phase 2 starts immediately after frame clears, no false-empty check
"""
import csv, os, time
from datetime import datetime
from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By

WORKER_HISTORY_CSV = os.path.join("data", "history", "worker_stats_history.csv")
WORKER_FIELDNAMES  = ["name","total","failed","success","failed_pct","success_pct","busy_time","captured_at"]
WVS_MONITOR_URL    = ("https://vcewindchill.got.volvo.net/Windchill/ptc1/wvs/queueMonitorMain"
                      "?containerOid=OR:wt.inf.container.OrgContainer:4678&u8=1")
DEBUG_PORT    = 9222
MIN_GROWTH    = 500    # lowered from 5000 — actual growth is ~1170b
POLL_INTERVAL = 5

def _build_driver():
    from windchill_monitoring.module.edge_manager import build_driver, ensure_edge_debug_ready
    ensure_edge_debug_ready()
    return build_driver()

def _get_wvs_handle(driver):
    for h in driver.window_handles:
        try:
            driver.switch_to.window(h)
            if "queueMonitorMain" in driver.current_url:
                return h
        except Exception:
            continue
    return None

def _close_stale_stats(driver, keep):
    for h in list(driver.window_handles):
        if h == keep: continue
        try:
            driver.switch_to.window(h)
            if "edrpubstat" in driver.current_url or "Job Statistics" in driver.title:
                driver.close()
        except Exception:
            pass
    driver.switch_to.window(keep)

def _click_text(driver, text):
    for xpath in [f"//a[normalize-space(.)='{text}']",
                  f"//button[normalize-space(.)='{text}']",
                  f"//*[normalize-space(text())='{text}']"]:
        try:
            el = driver.find_element(By.XPATH, xpath)
            if el.is_displayed():
                driver.execute_script("arguments[0].click();", el)
                time.sleep(0.8)
                return True
        except Exception:
            continue
    return False

def _frame_size(driver, frame_name):
    driver.switch_to.default_content()
    try:
        f = driver.find_element(By.NAME, frame_name)
        driver.switch_to.frame(f)
        size = len(driver.page_source)
        driver.switch_to.default_content()
        return size
    except Exception:
        driver.switch_to.default_content()
        return 0

def open_stats_popup(driver, monitor_handle):
    driver.switch_to.window(monitor_handle)
    before = set(driver.window_handles)
    _click_text(driver, "Actions")
    time.sleep(0.8)
    _click_text(driver, "Job Statistics")
    deadline = time.time() + 20
    while time.time() < deadline:
        new = set(driver.window_handles) - before
        if new:
            h = new.pop()
            driver.switch_to.window(h)
            for _ in range(20):
                url = driver.current_url
                if url and url != "about:blank":
                    time.sleep(2)
                    return h
                time.sleep(0.5)
            return h
        time.sleep(0.5)
    return None

def wait_for_data_after_manual_click(driver, stats_handle, timeout=600):
    """
    Two-phase detection:
      Phase 1: wait for pubstatisticslist frame to CLEAR (drop to near 0)
               This happens immediately after user clicks Display Summary Statistics
      Phase 2: wait for frame to GROW above baseline by MIN_GROWTH bytes
               Growth of just 500b is enough — actual data adds ~1170b

    Returns True when data detected, False on timeout.
    """
    driver.switch_to.window(stats_handle)
    baseline = _frame_size(driver, "pubstatisticslist")
    print(f"[WVSStats] Baseline: {baseline}b  (waiting for button click...)")

    # Early-exit: user already clicked "Display Summary Statistics" before
    # triggering collectStats — data is already in the frame (>5 KB).
    # Skip the two-phase wait entirely and parse immediately.
    if baseline > 5000:
        print(f"[WVSStats] Data already present ({baseline}b) — skipping wait, parsing now.")
        return True

    deadline = time.time() + timeout
    elapsed  = 0
    cleared  = False

    while time.time() < deadline:
        try:
            driver.switch_to.window(stats_handle)
        except Exception:
            print("[WVSStats] Stats tab closed.")
            return False

        size   = _frame_size(driver, "pubstatisticslist")
        growth = size - baseline

        if not cleared:
            # Phase 1: detect the clear event (frame drops to near 0)
            if size < max(baseline * 0.1, 200):
                cleared = True
                print(f"[WVSStats] [{elapsed}s] Frame cleared — button clicked ✔ Computing...")
            else:
                print(f"[WVSStats] [{elapsed}s] {size}b waiting for click")
        else:
            # Phase 2: detect repopulation — any positive growth above baseline
            print(f"[WVSStats] [{elapsed}s] {size}b growth={growth:+d}b")
            if size > baseline and growth >= MIN_GROWTH:
                print(f"[WVSStats] ✔ Data loaded! ({size}b, +{growth}b)")
                return True
            # Don't exit on small growth — wait for more data to load

        time.sleep(POLL_INTERVAL)
        elapsed += POLL_INTERVAL

    print(f"[WVSStats] Timeout after {timeout}s — saving what's available.")
    return False

def _read_all_grid_rows(driver, grid, grid_index=None):
    """Read every row from an ExtJS grid, including buffered off-screen rows.

    Windchill's worker grid only keeps a viewport-sized window of rows in the
    DOM.  A single ``find_elements`` call therefore commonly stops at 30 even
    when the grid's vertical scrollbar contains more workers.  Walk the
    scroller from top to bottom and merge each rendered window by its complete
    cell tuple.
    """
    if grid_index is not None:
        try:
            rows = driver.execute_async_script("""
                const gridIndex = arguments[0];
                const done = arguments[arguments.length - 1];
                const seen = Object.create(null);
                const result = [];
                let previousGridTop = -1;
                let previousWindowTop = -1;
                let passes = 0;
                function currentGrid() {
                    return document.querySelectorAll('div.x-grid3')[gridIndex];
                }
                function collect() {
                    const current = currentGrid();
                    if (!current) return null;
                    current.querySelectorAll('div.x-grid3-row').forEach(row => {
                        const values = Array.from(
                            row.querySelectorAll('div.x-grid3-cell-inner')
                        ).map(cell => (cell.innerText || cell.textContent || '').trim());
                        const key = JSON.stringify(values);
                        if (!seen[key]) {
                            seen[key] = true;
                            result.push(values);
                        }
                    });
                    return current.querySelector('.x-grid3-scroller') ||
                           current.closest('.x-grid3')?.querySelector('.x-grid3-scroller');
                }
                function step() {
                    const scroller = collect();
                    if (++passes > 200) {
                        done(result);
                        return;
                    }
                    const windowTop = window.pageYOffset ||
                        document.documentElement.scrollTop || document.body.scrollTop || 0;
                    const gridTop = scroller ? scroller.scrollTop : 0;
                    if (previousWindowTop < 0) {
                        window.scrollTo(0, 0);
                        if (scroller) scroller.scrollTop = 0;
                    } else {
                        window.scrollTo(0, Math.min(
                            Math.max(document.documentElement.scrollHeight,
                                     document.body.scrollHeight) - window.innerHeight,
                            windowTop + Math.max(window.innerHeight - 20, 1)
                        ));
                        if (scroller) {
                            scroller.scrollTop = Math.min(
                                scroller.scrollHeight - scroller.clientHeight,
                                gridTop + Math.max(scroller.clientHeight - 20, 1)
                            );
                            scroller.dispatchEvent(new Event('scroll', {bubbles: true}));
                        }
                    }
                    const nextWindowTop = window.pageYOffset ||
                        document.documentElement.scrollTop || document.body.scrollTop || 0;
                    const nextGridTop = scroller ? scroller.scrollTop : 0;
                    if (nextWindowTop === previousWindowTop &&
                            nextGridTop === previousGridTop) {
                        collect();
                        done(result);
                        return;
                    }
                    previousWindowTop = nextWindowTop;
                    previousGridTop = nextGridTop;
                    setTimeout(step, 100);
                }
                step();
            """, grid_index)
            if rows:
                return rows
        except Exception as exc:
            print(f"[WVSStats] Browser-side grid traversal unavailable; using Selenium: {exc}")

    rows = []
    seen = set()

    def collect_rendered_rows():
        for row_el in grid.find_elements(By.CSS_SELECTOR, "div.x-grid3-row"):
            cells = row_el.find_elements(By.CSS_SELECTOR, "div.x-grid3-cell-inner")
            texts = tuple(c.text.strip() for c in cells)
            if texts not in seen:
                seen.add(texts)
                rows.append(list(texts))

    # Start at the top so repeated collections are deterministic even if the
    # user has manually scrolled the popup before automation reaches it.
    position = driver.execute_script("""
        const grid = arguments[0];
        const scroller = grid.querySelector('.x-grid3-scroller') ||
                         grid.closest('.x-grid3')?.querySelector('.x-grid3-scroller');
        if (!scroller) return null;
        scroller.scrollTop = 0;
        scroller.dispatchEvent(new Event('scroll', {bubbles: true}));
        return [scroller.scrollTop, scroller.scrollHeight, scroller.clientHeight];
    """, grid)
    collect_rendered_rows()
    if not position:
        return rows

    # Move by one viewport at a time.  The final assignment is clamped by the
    # browser, and the unchanged position marks the true end of the grid.
    for _ in range(200):
        previous_top = position[0]
        position = driver.execute_script("""
            const grid = arguments[0], previousTop = arguments[1];
            const scroller = grid.querySelector('.x-grid3-scroller') ||
                             grid.closest('.x-grid3')?.querySelector('.x-grid3-scroller');
            if (!scroller) return null;
            scroller.scrollTop = Math.min(
                scroller.scrollHeight - scroller.clientHeight,
                previousTop + Math.max(scroller.clientHeight - 20, 1)
            );
            scroller.dispatchEvent(new Event('scroll', {bubbles: true}));
            return [scroller.scrollTop, scroller.scrollHeight, scroller.clientHeight];
        """, grid, previous_top)
        if not position or position[0] == previous_top:
            break
        time.sleep(0.1)
        collect_rendered_rows()
    return rows


def parse_stats_from_frame(driver, stats_handle):
    driver.switch_to.window(stats_handle)
    driver.switch_to.default_content()
    try:
        driver.switch_to.frame(driver.find_element(By.NAME, "pubstatisticslist"))
    except Exception:
        try: driver.switch_to.frame(1)
        except Exception:
            driver.switch_to.default_content()
            return [], []

    SKIP = {"( 0 objects )", "0 objects", "", " "}
    s_raw, w_raw = [], []
    for i, grid in enumerate(driver.find_elements(By.CSS_SELECTOR, "div.x-grid3")):
        rows_data = []
        for texts in _read_all_grid_rows(driver, grid, grid_index=i):
            if any(t for t in texts if t and t not in SKIP and "objects" not in t.lower()):
                rows_data.append(texts)
        if i == 0: s_raw = rows_data
        elif i == 1: w_raw = rows_data

    if not s_raw and not w_raw:
        soup = BeautifulSoup(driver.page_source, "lxml")
        for tbl in soup.find_all("table"):
            trs  = tbl.find_all("tr")
            if len(trs) < 2: continue
            hdrs = [c.get_text(strip=True) for c in trs[0].find_all(["th","td"])]
            rows = []
            for tr in trs[1:]:
                cells = [td.get_text(strip=True) for td in tr.find_all("td")]
                cells = [c for c in cells if c and c not in SKIP and "objects" not in c.lower()]
                if cells: rows.append(cells)
            if "Authoring Application" in hdrs and rows: s_raw = rows
            elif any("Worker" in h for h in hdrs) and rows: w_raw = rows

    driver.switch_to.default_content()
    SH = ["Authoring Application","Worker Type","Total Jobs","Failed Jobs","Successful Jobs","% Failed Jobs","% Successful Jobs"]
    WH = ["Worker Name","Total Jobs","Failed Jobs","Successful Jobs","% Failed Jobs","% Successful Jobs","Busy Time"]

    def to_dicts(raw, hdrs):
        result = []
        for row in raw:
            while len(row) < len(hdrs): row.append("")
            result.append(dict(zip(hdrs, row[:len(hdrs)])))
        return result
    return to_dicts(s_raw, SH), to_dicts(w_raw, WH)

def find_stats_handle(driver):
    """
    Find the currently open Job Statistics popup window in Edge.
    Returns the window handle, or None if not open.
    """
    for h in driver.window_handles:
        try:
            driver.switch_to.window(h)
            url   = driver.current_url or ""
            title = driver.title or ""
            if "edrpubstat" in url or "Job Statistics" in title:
                return h
        except Exception:
            continue
    return None


def auto_click_display_summary_statistics(driver, stats_handle, timeout=20):
    """
    Collect stats from the already-open Job Statistics popup.
    Does NOT click any button — just waits `timeout` seconds for whatever
    data is currently displayed to be stable, then parses and saves.
    Returns (summary_rows, worker_rows).
    """
    try:
        driver.switch_to.window(stats_handle)
        print(f"[WVSStats] Job Statistics popup open — waiting {timeout}s then collecting…")
        from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
        show_wait_timer(driver, timeout, "Statistics")
        try:
            time.sleep(timeout)
        finally:
            clear_wait_timer(driver)
        summary, workers = parse_stats_from_frame(driver, stats_handle)
        if workers:
            save_worker_history(workers)
            print(f"[WVSStats] Auto-collected {len(workers)} worker rows.")
        else:
            print("[WVSStats] No worker data found in popup (table may be empty).")
        return summary, workers
    except Exception as e:
        print(f"[WVSStats] Auto-collect error: {e}")
        return [], []


def save_worker_history(worker_rows, csv_path=WORKER_HISTORY_CSV):
    try:
        os.makedirs(os.path.dirname(csv_path) or ".", exist_ok=True)
        write_header = not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        normalised = []
        for r in worker_rows:
            vals = list(r.values())
            name = vals[0] if len(vals) > 0 else ""
            if "segot" not in str(name).lower() and "segow" not in str(name).lower():
                continue
            normalised.append({
                "name":        name,
                "total":       vals[1] if len(vals) > 1 else "",
                "failed":      vals[2] if len(vals) > 2 else "",
                "success":     vals[3] if len(vals) > 3 else "",
                "failed_pct":  vals[4] if len(vals) > 4 else "",
                "success_pct": vals[5] if len(vals) > 5 else "",
                "busy_time":   vals[6] if len(vals) > 6 else "",
                "captured_at": ts,
            })
        if not normalised:
            print("[WVSStats] No valid worker rows to save.")
            return False
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=WORKER_FIELDNAMES)
            if write_header: writer.writeheader()
            writer.writerows(normalised)
        print(f"[WVSStats] Saved {len(normalised)} workers to {csv_path}")
        return True
    except PermissionError:
        print("[WVSStats] File locked. Skipping.")
        return False
    except Exception as e:
        print(f"[WVSStats] Save error: {e}")
        return False
