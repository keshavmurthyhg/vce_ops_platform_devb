"""Manual background downloader for ServiceNow incident attachment archives."""
from __future__ import annotations

import re
import json
import shutil
import threading
import time
import tempfile
import zipfile
from io import BytesIO
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from common.utils.links import get_url
from common.utils.automation_download_organizer import download_timestamp
from common.utils.user_group import build_group_mapping, filter_dataframe_by_group
from search.module.data_loader import load_data

PROJECT_ROOT = Path(__file__).resolve().parents[2]
from common.utils.directory_preferences import directory_path

ATTACHMENT_DIR = directory_path("search_download")
HISTORY_FILE = ATTACHMENT_DIR / "attachment_download_history.json"
SESSION_LOG_DIR = PROJECT_ROOT / "search" / "logs" / "attachment_downloads"
INCIDENT_RE = re.compile(r"^INC\d+$", re.IGNORECASE)
ATTACHMENT_COUNT_RE = re.compile(r"manage\s+attachments?\s*\(\s*(\d+)\s*\)", re.IGNORECASE)
ATTACHMENT_DETECTOR_VERSION = 2
_guard = threading.Lock()
_job = {"state":"idle","total":0,"processed":0,"downloaded":0,"skipped":0,"failed":0,
        "current":"","message":"Ready","started_at":None,"finished_at":None,"failures":[],"log_file":"","report_file":""}

def attachment_filename(number, when=None):
    """Build the canonical Ops Platform ServiceNow download filename."""
    return f"{str(number).strip().upper()}_attachments_{download_timestamp('snow', when)}.zip"

def incident_evidence_package_filename(number, when=None):
    """Name the user-facing ZIP containing attachments plus the HTML preview."""
    incident=str(number).strip().upper()
    return f"{incident}_Evidence_Package_{download_timestamp('snow', when)}.zip"

def incident_download_package_filename(number, package_type="Evidence", when=None):
    """Build a consistent incident-first filename for combined downloads."""
    incident=str(number).strip().upper()
    label=re.sub(r"[^A-Za-z0-9]+", "_", str(package_type or "Evidence")).strip("_")
    return f"{incident}_{label}_Package_{download_timestamp('snow', when)}.zip"

def build_incident_download_package(number, artifacts, package_type="Evidence"):
    """Bundle named generated artifacts with the newest stored attachment ZIP."""
    archive=find_attachment_archive(number)
    if archive is None:
        return None
    output=BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as package:
        for name, value in artifacts:
            safe_name=Path(str(name)).name
            payload=value.read_bytes() if isinstance(value, Path) else value
            if hasattr(payload, "getvalue"):
                payload=payload.getvalue()
            package.writestr(safe_name, payload)
        package.write(archive, arcname=archive.name)
    output.seek(0)
    return output, incident_download_package_filename(number, package_type)

def find_attachment_archive(number):
    """Return the newest safe attachment ZIP for an incident, if available."""
    incident=str(number or "").strip().upper()
    if not INCIDENT_RE.fullmatch(incident): return None
    output_root=(PROJECT_ROOT/"outputs").resolve()
    candidates=[]
    for path in output_root.rglob(f"{incident}_attachments_*.zip"):
        try:
            resolved=path.resolve()
            if resolved.is_file() and resolved.is_relative_to(output_root): candidates.append(resolved)
        except OSError: continue
    return max(candidates,key=lambda path:path.stat().st_mtime) if candidates else None

def select_incidents(filters):
    df, _ = load_data()
    rows = df[df["Source"].astype(str).str.upper().eq("SNOW")].copy()
    status = str(filters.get("status") or "Resolved").strip()
    if status:
        normalized_status = rows["Status"].astype(str).str.strip().str.casefold()
        # A ServiceNow incident commonly advances from Resolved to Closed while
        # retaining the same resolved timestamp.  For a resolved-date attachment
        # run, "Resolved" therefore means the complete resolved lifecycle; an
        # exact match would silently omit every incident already moved to Closed.
        if status.casefold() == "resolved" and filters.get("date_field", "resolved") == "resolved":
            rows = rows[normalized_status.isin({"resolved", "closed"})]
        else:
            rows = rows[normalized_status.eq(status.casefold())]
    group = str(filters.get("group") or "").strip()
    if group:
        rows = filter_dataframe_by_group(rows, build_group_mapping(rows), [group])
    date_column = "Resolved Date" if filters.get("date_field", "resolved") == "resolved" else "Created Date"
    if filters.get("start_date"):
        rows = rows[rows[date_column] >= pd.to_datetime(filters["start_date"])]
    if filters.get("end_date"):
        rows = rows[rows[date_column] < pd.to_datetime(filters["end_date"]) + pd.Timedelta(days=1)]
    values = rows["Number"].fillna("").astype(str).str.strip().str.upper()
    return [v for v in dict.fromkeys(values) if INCIDENT_RE.fullmatch(v)]

def job_status():
    with _guard: return {**_job, "failures": list(_job["failures"])}

def _update(**values):
    with _guard: _job.update(values)

def start_attachment_job(filters):
    from search.module.servicenow_attachment_preferences import get_attachment_preferences
    preferences=get_attachment_preferences()
    if not preferences.get("enabled", True):
        raise RuntimeError("ServiceNow attachment automation is disabled by admin preferences")
    if not preferences.get("collection", {}).get("manual_runs_enabled", True):
        raise RuntimeError("Manual ServiceNow attachment runs are disabled by admin preferences")
    with _guard:
        if _job["state"] in {"queued", "running"}:
            raise RuntimeError("A ServiceNow attachment download is already running")
        _job.update({"state":"queued","total":0,"processed":0,"downloaded":0,"skipped":0,"failed":0,
                     "current":"","message":"Selecting incidents…","started_at":datetime.now().isoformat(timespec="seconds"),
                     "finished_at":None,"failures":[],"log_file":"","report_file":""})
    threading.Thread(target=_run_job,args=(dict(filters),preferences),daemon=True,name="snow-attachment-download").start()
    return job_status()

def _load_history():
    try:
        data=json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data,dict) else {}
    except (FileNotFoundError,json.JSONDecodeError,OSError): return {}

def _save_history(history):
    ATTACHMENT_DIR.mkdir(parents=True,exist_ok=True)
    temporary=HISTORY_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(history,indent=2,sort_keys=True),encoding="utf-8")
    temporary.replace(HISTORY_FILE)

def _history_entry_is_current(history, number):
    """Retry legacy empty results after attachment-detection improvements."""
    entry=history.get(number)
    if not isinstance(entry,dict): return bool(entry)
    if entry.get("result") != "no_attachments": return True
    return int(entry.get("detector_version") or 0) >= ATTACHMENT_DETECTOR_VERSION

def _new_session_log():
    SESSION_LOG_DIR.mkdir(parents=True,exist_ok=True)
    stem=f"ServiceNow_Attachments_{download_timestamp('snow')}"
    path=SESSION_LOG_DIR/f"{stem}.jsonl"; counter=2
    while path.exists(): path=SESSION_LOG_DIR/f"{stem}_{counter}.jsonl"; counter+=1
    path.touch()
    return path

def _new_cycle_report():
    ATTACHMENT_DIR.mkdir(parents=True,exist_ok=True)
    stem=f"ServiceNow_Attachments_Report_{download_timestamp('snow')}"
    path=ATTACHMENT_DIR/f"{stem}.txt"; counter=2
    while path.exists(): path=ATTACHMENT_DIR/f"{stem}_{counter}.txt"; counter+=1
    return path

def _write_cycle_report(path,filters,rows,status,session_log=None,fatal_error=""):
    """Write one human-readable, incident-level report after every collection cycle."""
    grouped={name:[row for row in rows if row.get("status")==name] for name in ("DOWNLOADED","SKIPPED","FAILED")}
    lines=[
        "ServiceNow Attachment Download Cycle Report",
        "="*43,
        f"Started: {status.get('started_at') or ''}",
        f"Finished: {status.get('finished_at') or datetime.now().isoformat(timespec='seconds')}",
        f"State: {status.get('state') or ''}",
        f"Filters: {json.dumps(filters,ensure_ascii=False,sort_keys=True)}",
        f"Selected: {status.get('total',0)}",
        f"Processed: {status.get('processed',0)}",
        f"Downloaded: {len(grouped['DOWNLOADED'])}",
        f"Skipped: {len(grouped['SKIPPED'])}",
        f"Failed: {len(grouped['FAILED'])}",
        f"JSONL audit log: {session_log.relative_to(PROJECT_ROOT) if session_log else ''}",
    ]
    if fatal_error: lines.append(f"Cycle error: {fatal_error}")
    for label in ("DOWNLOADED","SKIPPED","FAILED"):
        lines.extend(["",f"{label} INCIDENTS ({len(grouped[label])})","-"*32])
        if not grouped[label]: lines.append("None")
        for row in grouped[label]:
            detail=row.get("file") or row.get("reason") or row.get("error") or ""
            lines.append(f"{row.get('incident','')} | {detail}")
    temporary=path.with_suffix(".tmp")
    temporary.write_text("\n".join(lines)+"\n",encoding="utf-8")
    temporary.replace(path)

def _log_session(path,event,**details):
    record={"timestamp":datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds"),"event":event,**details}
    with path.open("a",encoding="utf-8") as stream:
        stream.write(json.dumps(record,ensure_ascii=False,default=str)+"\n")

def _walk_frames(driver, callback, depth=0):
    found = callback()
    if found or depth >= 8: return found
    frames = driver.execute_script("""const o=[],q=[document],s=new Set();while(q.length){const r=q.shift();if(!r||s.has(r))continue;s.add(r);for(const e of r.querySelectorAll('*')){if(e.shadowRoot)q.push(e.shadowRoot);if(e.tagName==='IFRAME'||e.tagName==='FRAME')o.push(e)}}return o""")
    for frame in frames:
        try:
            driver.switch_to.frame(frame)
            found = _walk_frames(driver, callback, depth+1)
            if found: return found
            driver.switch_to.parent_frame()
        except Exception: driver.switch_to.default_content()
    return None

def _find_control(driver, labels):
    labels = [x.casefold() for x in labels]
    def find():
        return driver.execute_script("""const w=arguments[0],q=[document],s=new Set();while(q.length){const r=q.shift();if(!r||s.has(r))continue;s.add(r);for(const e of r.querySelectorAll('button,a,[role=button],input')){if(e.shadowRoot)q.push(e.shadowRoot);const t=[e.innerText,e.textContent,e.title,e.getAttribute('aria-label'),e.value].filter(Boolean).join(' ').trim().toLowerCase();if(e.getClientRects().length&&w.some(x=>t===x||t.includes(x)))return e}}return null""", labels)
    driver.switch_to.default_content()
    return _walk_frames(driver, find)

def _scroll_record_to_top(driver):
    """Reset the reused ServiceNow tab, record frames, and inner scrollers."""
    def scroll():
        driver.execute_script("""window.scrollTo(0,0);const q=[document],seen=new Set();while(q.length){const r=q.shift();if(!r||seen.has(r))continue;seen.add(r);const root=r.scrollingElement||r.documentElement;if(root){root.scrollTop=0;root.scrollLeft=0}for(const e of r.querySelectorAll('*')){if(e.shadowRoot)q.push(e.shadowRoot);if(e.scrollTop)e.scrollTop=0;if(e.scrollLeft)e.scrollLeft=0}}return false""")
        return False
    driver.switch_to.default_content()
    _walk_frames(driver, scroll)
    driver.switch_to.default_content()

def _find_paperclip_control(driver):
    """Find the toolbar attachment icon without mistaking the inline link for it."""
    def find():
        return driver.execute_script("""const q=[document],s=new Set();while(q.length){const r=q.shift();if(!r||s.has(r))continue;s.add(r);for(const e of r.querySelectorAll('button,a,[role=button],input')){if(e.shadowRoot)q.push(e.shadowRoot);if(!e.getClientRects().length)continue;const t=[e.title,e.getAttribute('aria-label'),e.getAttribute('data-original-title'),e.value].filter(Boolean).join(' ').trim().toLowerCase(),marker=[e.id,e.className,e.querySelector('[class*=paperclip]')?.className].filter(x=>typeof x==='string').join(' ').toLowerCase();if(!t.includes('manage attachment')&&(marker.includes('paperclip')||marker.includes('header_add_attachment')||/^(add|show|view)?\\s*attachments?$/.test(t)))return e}}return null""")
    driver.switch_to.default_content()
    return _walk_frames(driver, find)

def parse_attachment_count(text):
    """Read the inline ServiceNow ``Manage Attachments (N)`` indicator."""
    match=ATTACHMENT_COUNT_RE.search(str(text or ""))
    return int(match.group(1)) if match else None

def _find_attachment_count(driver):
    def find():
        value=driver.execute_script("""const q=[document],s=new Set(),re=/manage\\s+attachments?\\s*\\(\\s*(\\d+)\\s*\\)/i;while(q.length){const r=q.shift();if(!r||s.has(r))continue;s.add(r);for(const e of r.querySelectorAll('a,button,span,div')){if(e.shadowRoot)q.push(e.shadowRoot);if(!e.getClientRects().length)continue;const text=(e.innerText||e.textContent||'').trim(),m=text.match(re);if(m)return m[1]}}return null""")
        return int(value) if value is not None else None
    driver.switch_to.default_content()
    return _walk_frames(driver,find)

def _incident_is_rendered(driver, number):
    wanted=str(number).strip().upper()
    def find():
        return bool(driver.execute_script("""const wanted=arguments[0],q=[document],s=new Set();while(q.length){const r=q.shift();if(!r||s.has(r))continue;s.add(r);for(const e of r.querySelectorAll('*'))if(e.shadowRoot)q.push(e.shadowRoot);const text=(r.body?.innerText||r.host?.innerText||'').toUpperCase();if(text.includes(wanted))return true}return false""",wanted))
    driver.switch_to.default_content()
    return bool(_walk_frames(driver,find))

def _wait_incident_rendered(driver, number, timeout=15):
    """Wait for the incident record, never for an optional attachment section."""
    deadline=time.time()+timeout
    while time.time()<deadline:
        if _incident_is_rendered(driver,number): return True
        time.sleep(.25)
    return False

def _wait_control(driver, labels, timeout=45):
    deadline=time.time()+timeout
    while time.time()<deadline:
        element=_find_control(driver,labels)
        if element: return element
        time.sleep(.5)
    raise TimeoutError(f"ServiceNow control not found: {labels[0]}")

def _wait_zip(folder,before,started,timeout=180):
    deadline=time.time()+timeout
    while time.time()<deadline:
        candidates=[p for p in folder.glob("*.zip") if p.name not in before and p.stat().st_mtime>=started-2]
        active_partials = [p for p in folder.glob("*.crdownload") if p.stat().st_mtime >= started-2]
        if candidates and not active_partials:
            newest=max(candidates,key=lambda p:p.stat().st_mtime); size=newest.stat().st_size; time.sleep(.5)
            if newest.exists() and newest.stat().st_size==size: return newest
        time.sleep(.5)
    raise TimeoutError("Timed out waiting for the attachment zip")

def _find_attachment_links(driver):
    """Return filename links from the open attachment dialog, excluding view/actions."""
    def find():
        return driver.execute_script("""const q=[document],seen=new Set();while(q.length){const r=q.shift();if(!r||seen.has(r))continue;seen.add(r);for(const e of r.querySelectorAll('*'))if(e.shadowRoot)q.push(e.shadowRoot);for(const dialog of r.querySelectorAll('[role=dialog],.modal-dialog,.modal-content')){if(!dialog.getClientRects().length)continue;const links=[];for(const a of dialog.querySelectorAll('a')){if(!a.getClientRects().length)continue;const text=(a.innerText||a.textContent||'').trim(),lower=text.toLowerCase();if(!text||lower==='view'||lower==='[view]'||lower.includes('download all')||lower.includes('choose file'))continue;links.push(a)}if(links.length)return links}}return null""")
    driver.switch_to.default_content()
    return _walk_frames(driver,find) or []

def _wait_downloaded_file(folder,before,started,timeout=180):
    """Wait for one complete browser download of any attachment file type."""
    deadline=time.time()+timeout
    while time.time()<deadline:
        active=[p for p in folder.glob("*.crdownload") if p.stat().st_mtime>=started-2]
        candidates=[p for p in folder.iterdir() if p.is_file() and p.name not in before
                    and not p.name.endswith(".crdownload") and p.stat().st_mtime>=started-2]
        if candidates and not active:
            newest=max(candidates,key=lambda p:p.stat().st_mtime); size=newest.stat().st_size; time.sleep(.5)
            if newest.exists() and newest.stat().st_size==size: return newest
        time.sleep(.5)
    raise TimeoutError("Timed out waiting for an individual attachment download")

def _attachment_link_name(driver,link):
    value=driver.execute_script("return (arguments[0].innerText||arguments[0].textContent||'').trim()",link)
    return Path(str(value or "").strip()).name

def _normalized_attachment_name(value):
    """Compare browser filenames while ignoring presentation-only whitespace runs."""
    return " ".join(Path(str(value or "")).name.replace("\u00a0"," ").split()).casefold()

def _bundle_individual_downloads(number,folder,paths,expected_names=None):
    """Cross-check incident files, create a verified ZIP, then remove loose files."""
    expected=[Path(name).name for name in (expected_names or [path.name for path in paths])]
    actual=[path.name for path in paths]
    if len(expected)!=len(actual) or any(_normalized_attachment_name(wanted)!=_normalized_attachment_name(found) for wanted,found in zip(expected,actual)):
        raise RuntimeError(f"Attachment verification failed; expected {expected!r}, downloaded {actual!r}")
    staging_files=[p for p in paths[0].parent.iterdir() if p.is_file()] if paths else []
    if {p.resolve() for p in staging_files}!={p.resolve() for p in paths}:
        extras=sorted(p.name for p in staging_files if p.resolve() not in {x.resolve() for x in paths})
        raise RuntimeError(f"Unexpected files in incident download staging: {extras!r}")
    destination=folder/attachment_filename(number); base_stem=destination.stem; suffix=2
    while destination.exists(): destination=destination.with_name(f"{base_stem}_{suffix}.zip"); suffix+=1
    used=set()
    partial=destination.with_suffix(".zip.partial")
    try:
        with zipfile.ZipFile(partial,"w",zipfile.ZIP_DEFLATED) as archive:
            for path,name in zip(paths,expected):
                stem=Path(name).stem; extension=Path(name).suffix; candidate=name; index=2
                while candidate.casefold() in used:
                    candidate=f"{stem}_{index}{extension}"; index+=1
                used.add(candidate.casefold()); archive.write(path,arcname=candidate)
        with zipfile.ZipFile(partial) as archive:
            if archive.testzip() is not None or len(archive.infolist())!=len(expected):
                raise RuntimeError("Created attachment ZIP failed integrity verification")
        partial.replace(destination)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    for path in paths:
        path.unlink()
    return destination

def download_one(driver,number,folder,preferences=None):
    timers=(preferences or {}).get("timers", {})
    folder.mkdir(parents=True,exist_ok=True); driver.get(get_url("incident",number))
    if not _wait_incident_rendered(driver,number,timers.get("incident_render_timeout_seconds",15)):
        raise TimeoutError(f"Incident page did not render: {number}")
    # Reused browser tabs retain their previous scroll offset. The attachment
    # controls are at the top of the record and can otherwise be missed.
    _scroll_record_to_top(driver)
    # Only the inline Manage Attachments (N) indicator proves that files exist;
    # the toolbar paperclip can be absent in some ServiceNow record layouts.
    count=_find_attachment_count(driver)
    if not count: return None
    opener=_find_paperclip_control(driver)
    if opener is None:
        try: opener=_wait_control(driver,["manage attachments"],timers.get("control_timeout_seconds",5))
        except TimeoutError: return None
    driver.execute_script("arguments[0].click()",opener)
    try: download=_wait_control(driver,["download all"],timers.get("control_timeout_seconds",5))
    except TimeoutError: download=None
    if download is not None:
        before={p.name for p in folder.glob("*.zip")}; started=time.time()
        driver.execute_script("arguments[0].click()",download); source=_wait_zip(folder,before,started,timers.get("download_timeout_seconds",180))
        destination=folder/attachment_filename(number); base_stem=destination.stem; suffix=2
        while destination.exists(): destination=destination.with_name(f"{base_stem}_{suffix}.zip"); suffix+=1
        source.replace(destination); return destination
    links=_find_attachment_links(driver)
    if len(links) != count:
        raise RuntimeError(f"Expected {count} attachment links but found {len(links)}")
    expected=[_attachment_link_name(driver,link) for link in links]
    if any(not name for name in expected) or len(expected)!=count:
        raise RuntimeError("Could not read every ServiceNow attachment filename")
    staging=Path(tempfile.mkdtemp(prefix=f".{number}_",dir=folder))
    downloaded=[]
    try:
        driver.execute_cdp_cmd("Page.setDownloadBehavior",{"behavior":"allow","downloadPath":str(staging)})
        for index,wanted in enumerate(expected):
            # ServiceNow refreshes the dialog after a filename is clicked, so
            # rediscover and revalidate the complete incident list each time.
            links=_find_attachment_links(driver)
            current=[_attachment_link_name(driver,link) for link in links]
            if current != expected:
                raise RuntimeError(f"Attachment list changed during download; expected {expected!r}, found {current!r}")
            before={p.name for p in staging.iterdir() if p.is_file()}; started=time.time()
            driver.execute_script("arguments[0].click()",links[index])
            path=_wait_downloaded_file(staging,before,started,timers.get("download_timeout_seconds",180))
            if _normalized_attachment_name(path.name)!=_normalized_attachment_name(wanted):
                raise RuntimeError(f"Attachment filename mismatch; expected {wanted!r}, downloaded {path.name!r}")
            downloaded.append(path)
        return _bundle_individual_downloads(number,folder,downloaded,expected)
    finally:
        driver.execute_cdp_cmd("Page.setDownloadBehavior",{"behavior":"allow","downloadPath":str(folder)})
        if staging.exists(): shutil.rmtree(staging)

def _run_job(filters,preferences):
    driver=None; lock=None; lock_acquired=False; session_log=None; cycle_rows=[]; fatal_error=""
    report_path=_new_cycle_report()
    _update(report_file=str(report_path.relative_to(PROJECT_ROOT)))
    try:
        session_log=_new_session_log(); _update(log_file=str(session_log.relative_to(PROJECT_ROOT)))
        _log_session(session_log,"session_started",filters=filters)
        numbers=select_incidents(filters)
        maximum=preferences.get("collection",{}).get("max_incidents_per_run",2500)
        numbers=numbers[:maximum]
        _update(state="running",total=len(numbers),message=f"Selected {len(numbers)} incident(s)")
        _log_session(session_log,"incidents_selected",total=len(numbers))
        if not numbers:
            _update(state="completed",message="No incidents matched the filters",finished_at=datetime.now().isoformat(timespec="seconds"))
            _log_session(session_log,"session_completed",downloaded=0,skipped=0,failed=0,total=0); return
        from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK,build_driver,ensure_edge_debug_ready
        lock=AUTOMATION_LOCK
        lock_acquired=lock.acquire(timeout=preferences.get("timers",{}).get("automation_lock_timeout_seconds",30))
        if not lock_acquired: raise RuntimeError("Another browser automation is currently running")
        if not ensure_edge_debug_ready(start_url=get_url("incident",numbers[0]),wait_secs=30): raise RuntimeError("The authenticated Edge automation browser is unavailable")
        driver=build_driver(apply_saved_credentials=False)
        driver.execute_cdp_cmd("Page.setDownloadBehavior",{"behavior":"allow","downloadPath":str(ATTACHMENT_DIR)})
        history=_load_history()
        for index,number in enumerate(numbers,1):
            _update(current=number,message=f"Processing {number} ({index} of {len(numbers)})")
            skip_processed=preferences.get("collection",{}).get("skip_previously_processed",True)
            if skip_processed and (_history_entry_is_current(history,number) or any(ATTACHMENT_DIR.glob(f"{number}_attachments_*.zip"))):
                status=job_status(); _update(skipped=status["skipped"]+1,processed=index)
                cycle_rows.append({"incident":number,"status":"SKIPPED","reason":"already_processed"})
                _log_session(session_log,"incident_skipped",incident=number,reason="already_processed"); continue
            try:
                saved=download_one(driver,number,ATTACHMENT_DIR,preferences)
                if saved or preferences.get("collection",{}).get("record_no_attachments",True):
                    history[number]={"completed_at":datetime.now().isoformat(timespec="seconds"),"result":"downloaded" if saved else "no_attachments","file":saved.name if saved else "","detector_version":ATTACHMENT_DETECTOR_VERSION}
                    _save_history(history)
                status=job_status(); key="downloaded" if saved else "skipped"; _update(**{key:status[key]+1})
                cycle_rows.append({"incident":number,"status":"DOWNLOADED" if saved else "SKIPPED","file":saved.name if saved else "","reason":"" if saved else "no_attachments"})
                _log_session(session_log,"attachment_downloaded" if saved else "incident_skipped",incident=number,file=saved.name if saved else "",reason="" if saved else "no_attachments")
            except Exception as exc:
                status=job_status(); _update(failed=status["failed"]+1,failures=(status["failures"]+[{"number":number,"error":str(exc)}])[-50:])
                cycle_rows.append({"incident":number,"status":"FAILED","error":str(exc)})
                _log_session(session_log,"incident_failed",incident=number,error=str(exc))
            _update(processed=index)
            delay=float(preferences.get("timers",{}).get("inter_incident_delay_seconds",.5))
            if delay and index < len(numbers): time.sleep(delay)
        status=job_status(); _update(state="completed",current="",message=f"Downloaded {status['downloaded']}; skipped {status['skipped']}; failed {status['failed']}",finished_at=datetime.now().isoformat(timespec="seconds"))
        _log_session(session_log,"session_completed",total=status["total"],downloaded=status["downloaded"],skipped=status["skipped"],failed=status["failed"])
    except Exception as exc:
        fatal_error=str(exc)
        _update(state="failed",current="",message=str(exc),finished_at=datetime.now().isoformat(timespec="seconds"))
        if session_log: _log_session(session_log,"session_failed",error=str(exc))
    finally:
        try:
            _write_cycle_report(report_path,filters,cycle_rows,job_status(),session_log,fatal_error)
        except Exception as exc: _update(message=f"{job_status().get('message','')}; report failed: {exc}")
        if driver:
            try: driver.quit()
            except Exception: pass
        if lock and lock_acquired:
            try: lock.release()
            except Exception: pass
