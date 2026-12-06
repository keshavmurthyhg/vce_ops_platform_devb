"""
release_manager/module/ignore_rules.py
==========================================
CRUD wrappers for the admin-created "environment-specific line" rules (see
common/utils/env_ignore.py) — thin pass-through to keep the routes file
free of storage details.
"""

from common.utils import env_ignore


def list_rules():
    return env_ignore.load_custom_rules()


def add_rule(rel_path, line_text, actor):
    if not rel_path or not line_text or not line_text.strip():
        raise ValueError("path and line_text are required.")
    return env_ignore.add_custom_rule(rel_path, line_text, actor)


def delete_rule(rule_id):
    return env_ignore.delete_custom_rule(rule_id)
