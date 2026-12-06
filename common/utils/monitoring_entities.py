"""Admin-managed queue and worker names used by monitoring views."""
from common.utils.preferences import load_preferences, save_preferences

DEFAULT_QUEUES = [
    {"name": name} for name in (
        "CREOQUEUE", "CATIATWXQUEUE", "CATIAATB", "CATIAQUEUE",
        "CATIAHUGEASM", "CATIAQUEUE/HUGE", "OFFICEQUEUE", "THUMBNAIL", "CREOILLUSTRATE",
    )
]

DEFAULT_WORKERS = [
    {"environment": env, "name": name, "queue": queue} for env, name, queue in (
        ("Production", "segotwvm1602.vcn.ds.volvo.net-CATIAV5:1", "CATIATWXQUEUE"),
        ("Production", "segotwvm1603.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE"),
        ("Production", "segotwvm1604.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE"),
        ("Production", "segotwvm1605.vcn.ds.volvo.net-CATIAV5:1", "CATIAHUGEASM"),
        ("Production", "segotwvm1480.vcn.ds.volvo.net-CATIAV5:1", "CATIATWXQUEUE"),
        ("Production", "segotwvm1481.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE"),
        ("Production", "segotwvm1482.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE"),
        ("Production", "segotwvm1483.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE"),
        ("Production", "segotwvm1484.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE"),
        ("Production", "segotwvm1485.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE"),
        ("Production", "segotwvm1486.vcn.ds.volvo.net-CATIAV5:1", "CATIAHUGEASM"),
        ("Production", "segotwvm1487.vcn.ds.volvo.net-CATIAV5:1", "CATIAHUGEASM"),
        ("Production", "segotwvm1488.vcn.ds.volvo.net-CATIAV5:1", "CATIAHUGEASM"),
        ("Production", "segotn13403-1.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("Production", "segotn13403-2.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("Production", "segotn13403-3.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("Production", "segotn13404-1.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("Production", "segotn13404-2.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("Production", "segotn13404-3.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("Production", "SEGOTN15670.vcn.ds.volvo.net-OFFICE:1", "OFFICEQUEUE"),
        ("Production", "SEGOTN15669.vcn.ds.volvo.net-ILLUSTRATE:2", "CREOILLUSTRATE"),
        ("Production", "segotn18415-1.got.volvo.net-PROE:1", "CATIAATB"),
        ("Production", "segotn18415-2.got.volvo.net-PROE:1", "CATIAATB"),
        ("Production", "segotn18415-3.got.volvo.net-PROE:1", "CATIAATB"),
        ("Production", "segotn19368-1.got.volvo.net-PROE:1", "CATIAATB"),
        ("Production", "segotn19368-2.got.volvo.net-PROE:1", "CATIAATB"),
        ("Production", "segotn19368-3.got.volvo.net-PROE:1", "CATIAATB"),
        ("QA", "segotwvm1476.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE/HUGE"),
        ("QA", "segotwvm1338.vcn.ds.volvo.net-CATIAV5:1", "CATIATWXQUEUE"),
        ("QA", "segotn13337.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("QA", "segotn17435.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("QA", "SEGOTN15580.vcn.ds.volvo.net-OFFICE:1", "OFFICEQUEUE"),
        ("QA", "SEGOTN15482.vcn.ds.volvo.net-ILLUSTRATE:1", "CREOILLUSTRATE"),
        ("Test", "segotwvm1459.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE/HUGE"),
        ("Test", "SEGOTN15482.vcn.ds.volvo.net-PROE:1", "CREOQUEUE"),
        ("Test", "SEGOTN17435.got.volvo.net-PROE:1", "CREOQUEUE"),
        ("Test", "SEGOTN16938.vcn.ds.volvo.net-OFFICE:0", "OFFICEQUEUE"),
        ("Test", "segotn18416.vcn.ds.volvo.net-PROE:1", "CATIAATB"),
        ("TestB", "SEGOTN17435.vcn.ds.volvo.net-PROE:1", "CREOQUEUE"),
        ("TestB", "SEGOTN17436.vcn.ds.volvo.net-PROE:2", "CREOQUEUE"),
        ("TestB", "segotwvm1320.vcn.ds.volvo.net", "CATIAQUEUE/HUGE"),
        ("TestB", "segotn18416.vcn.ds.volvo.net-PROE:1", "CATIAATB"),
        ("DEVA", "segotwvm1477.vcn.ds.volvo.net-CATIAV5:1", "CATIAQUEUE/HUGE"),
        ("DEVA", "SEGOTN17435.vcn.ds.volvo.net-PROE:1", "CREOQUEUE"),
        ("DEVA", "SEGOTN16938.vcn.ds.volvo.net-OFFICE:1", "OFFICEQUEUE"),
        ("DEVA", "segotn18416.vcn.ds.volvo.net-PROE:1", "CATIAATB"),
        ("DEVB", "SEGOTN16938.vcn.ds.volvo.net-OFFICE:1", "OFFICEQUEUE"),
        ("DEVC", "SEGOTWVM1074.vcn.ds.volvo.net:1", "CATIAQUEUE"),
        ("WCU", "segotwvm1073.vcn.ds.volvo.net", "CATIAQUEUE"),
        ("WCU", "segotwvm1073.vcn.ds.volvo.net", "CATIAHUGEASM"),
        ("WCU", "segotn18416.vcn.ds.volvo.net-PROE:1", "CATIAATB"),
        ("MBM", "segotwvm1478.vcn.ds.volvo.net", "CATIAQUEUE"),
        ("Intvce", "segotwvm1121.vcn.ds.volvo.net", "CATIAQUEUE/HUGE"),
        ("ATB", "segotwvm18415.vcn.ds.volvo.net-PROE:1", "CATIAATB"),
    )
]


def _text(value, limit=255):
    return str(value or "").strip()[:limit]


def _unique(rows, key):
    result, seen = [], set()
    for row in rows:
        value = row.get(key, "").casefold()
        if value and value not in seen:
            result.append(row)
            seen.add(value)
    return result


def _unique_workers(rows):
    result, seen = [], set()
    for row in rows:
        identity = tuple(row.get(key, "").casefold() for key in ("environment", "name", "queue"))
        if row.get("name") and identity not in seen:
            result.append(row)
            seen.add(identity)
    return result


def _worker_identity(row):
    return tuple(str(row.get(key, "") or "").strip().casefold()
                 for key in ("environment", "name", "queue"))


def load_monitoring_entities():
    data = load_preferences("monitoring_entities", {
        "queues": DEFAULT_QUEUES, "workers": [], "excluded_workers": [],
    })
    saved_workers = [{"environment": _text(r.get("environment"), 100), "name": _text(r.get("name")), "queue": _text(r.get("queue"), 100)} for r in data.get("workers", []) if isinstance(r, dict)]
    excluded = {
        _worker_identity(row) for row in data.get("excluded_workers", [])
        if isinstance(row, dict)
    }
    baseline = [row for row in DEFAULT_WORKERS if _worker_identity(row) not in excluded]
    return {
        "queues": _unique(DEFAULT_QUEUES + [{"name": _text(r.get("name"), 100)} for r in data.get("queues", []) if isinstance(r, dict)], "name"),
        "workers": _unique_workers(baseline + saved_workers),
    }


def save_monitoring_entities(data):
    if not isinstance(data, dict):
        raise ValueError("Monitoring entities must be an object.")
    queues = _unique([{"name": _text(r.get("name"), 100)} for r in data.get("queues", []) if isinstance(r, dict)], "name")
    queue_names = {r["name"].casefold() for r in queues}
    workers = _unique_workers([{"environment": _text(r.get("environment"), 100), "name": _text(r.get("name")), "queue": _text(r.get("queue"), 100)} for r in data.get("workers", []) if isinstance(r, dict)])
    unknown = sorted({r["queue"] for r in workers if r["queue"] and r["queue"].casefold() not in queue_names})
    if unknown:
        raise ValueError("Add these worker queues first: " + ", ".join(unknown))
    submitted = {_worker_identity(row) for row in workers}
    excluded_workers = [row for row in DEFAULT_WORKERS
                        if _worker_identity(row) not in submitted]
    return save_preferences("monitoring_entities", {
        "queues": queues,
        "workers": workers,
        "excluded_workers": excluded_workers,
    })
