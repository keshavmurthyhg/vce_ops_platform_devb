"""Select and collect WVS evidence files for the morning daily digest."""
from __future__ import annotations

from pathlib import Path

from common.utils.monitoring_entities import load_monitoring_entities


def _percent(value) -> float:
    try:
        return float(str(value or 0).strip().rstrip("%"))
    except (TypeError, ValueError):
        return 0.0


def _job_identity(row: dict) -> tuple[str, str]:
    return (
        str(row.get("job") or row.get("Job") or "").strip().casefold(),
        str(row.get("number") or row.get("Number") or "").strip().casefold(),
    )


def _position(row: dict) -> int:
    try:
        return int(str(row.get("pos") or row.get("position") or 999999).replace(",", ""))
    except (TypeError, ValueError):
        return 999999


def _worker_queue_map() -> dict[str, str]:
    mapping = {}
    for row in load_monitoring_entities().get("workers", []):
        name = str(row.get("name") or "").strip().casefold()
        queue = str(row.get("queue") or "").strip()
        if name and queue and str(row.get("environment") or "").strip().casefold() in {
            "production", "prod",
        }:
            mapping[name] = queue
    return mapping


def select_failed_job_targets(data: dict, limit_per_queue: int = 3) -> list[dict]:
    """Return newest failed WVS rows for queues owned by breached workers."""
    limit = max(2, min(3, int(limit_per_queue)))
    threshold = _percent(data.get("worker_failure_cap"))
    worker_queues = _worker_queue_map()
    affected = set()
    for worker in data.get("worker_stats", []) or []:
        failure = _percent(worker.get("failed_pct") or worker.get("failed_percent"))
        if failure < threshold:
            continue
        name = str(worker.get("name") or worker.get("worker_name") or "").strip().casefold()
        queue = worker_queues.get(name)
        if queue:
            affected.add(queue.casefold())

    failed_by_queue: dict[str, list[dict]] = {queue: [] for queue in affected}
    seen = set()
    wvs_rows = (data.get("wm_kpis") or {}).get("wvs_jobs") or data.get("wvs_queue") or []
    for row in sorted(wvs_rows, key=_position):
        if str(row.get("status") or "").strip().upper() != "FAILED":
            continue
        queue = str(row.get("queue") or row.get("queue_name") or "").strip().casefold()
        if queue not in failed_by_queue:
            continue
        identity = _job_identity(row)
        if not any(identity) or identity in seen or len(failed_by_queue[queue]) >= limit:
            continue
        seen.add(identity)
        failed_by_queue[queue].append(dict(row))
    return [row for queue in sorted(failed_by_queue) for row in failed_by_queue[queue]]


def select_long_running_targets(data: dict) -> list[dict]:
    """Return unique persisted stuck jobs from the WM KPI snapshot."""
    rows = (data.get("wm_kpis") or {}).get("stuck_wvs_jobs") or []
    selected, seen = [], set()
    for row in rows:
        identity = _job_identity(row)
        if not any(identity) or identity in seen:
            continue
        seen.add(identity)
        selected.append(dict(row))
    return selected


def collect_morning_digest_job_logs(data: dict) -> list[Path]:
    """Collect every required WVS log; raise rather than send partial evidence."""
    from command_center.module.long_running_job_log_scraper import (
        scrape_failed_job_logs,
        scrape_long_running_job_logs,
    )

    failed_targets = select_failed_job_targets(data)
    long_running_targets = select_long_running_targets(data)
    collected = []
    if failed_targets:
        collected.extend(scrape_failed_job_logs(failed_targets))
    if long_running_targets:
        collected.extend(scrape_long_running_job_logs(long_running_targets))

    paths = [Path(path) for path in collected]
    expected = len(failed_targets) + len(long_running_targets)
    valid = [path for path in paths if path.is_file() and path.stat().st_size > 0]
    if len(valid) != expected:
        raise RuntimeError(
            "Morning digest WVS evidence collection was incomplete "
            f"({len(valid)}/{expected} valid job logs)."
        )
    unique = []
    seen_paths = set()
    for path in valid:
        resolved = path.resolve()
        if resolved not in seen_paths:
            unique.append(path)
            seen_paths.add(resolved)
    return unique
