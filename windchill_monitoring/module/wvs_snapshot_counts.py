"""Store full grid totals with the timestamp of the partial row snapshot."""
import json
import os
import tempfile


def save_counts(history_path, captured_at, counts):
    path = history_path + '.counts.json'
    fd, temporary = tempfile.mkstemp(dir=os.path.dirname(path) or '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump({'captured_at': captured_at, 'counts': counts}, stream)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_counts(history_path, captured_at):
    try:
        with open(history_path + '.counts.json', encoding='utf-8') as stream:
            snapshot = json.load(stream)
        if captured_at and snapshot.get('captured_at') == captured_at:
            return {key: value for key, value in snapshot.get('counts', {}).items()
                    if key in ('ready', 'executing', 'failed_approx')
                    and type(value) is int and value >= 0}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {}


def load_snapshot(history_path):
    """Return the latest WVS snapshot metadata, including empty snapshots."""
    try:
        with open(history_path + '.counts.json', encoding='utf-8') as stream:
            snapshot = json.load(stream)
        captured_at = snapshot.get('captured_at')
        counts = {key: value for key, value in snapshot.get('counts', {}).items()
                  if key in ('ready', 'executing', 'failed_approx')
                  and type(value) is int and value >= 0}
        if isinstance(captured_at, str) and captured_at:
            return {'captured_at': captured_at, 'counts': counts}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {}
