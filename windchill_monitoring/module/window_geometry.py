"""Preserve browser window geometry across multi-stage scraper runs."""

import time


_SAVED_RECTS = {}


def remember_window_rect(driver, key):
    """Remember the current rectangle once, before a scraper maximizes it."""
    if key in _SAVED_RECTS:
        return _SAVED_RECTS[key]
    rect = dict(driver.get_window_rect())
    _SAVED_RECTS[key] = rect
    return rect


def restore_window_rect(driver, key, settle_seconds=0.5):
    """Restore and forget the exact rectangle saved for ``key``."""
    rect = _SAVED_RECTS.pop(key, None)
    if not rect:
        return False
    driver.set_window_rect(
        x=rect["x"],
        y=rect["y"],
        width=rect["width"],
        height=rect["height"],
    )
    if settle_seconds:
        time.sleep(settle_seconds)
    return True
