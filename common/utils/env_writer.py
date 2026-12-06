import os

ENV_PATH = ".env"


def update_env_values(updates):
    """Update KEY=value lines in .env in place, preserving comments, blank
    lines, and ordering. Keys not already present are appended. Creates the
    file if it doesn't exist. `updates` values that are falsy/empty are
    skipped so a blank form field never clears an existing secret."""
    updates = {k: v for k, v in (updates or {}).items() if v}
    if not updates:
        return

    lines = []
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()

    remaining = dict(updates)
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in remaining:
            lines[i] = f"{key}={remaining.pop(key)}\n"

    if remaining:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        for key, value in remaining.items():
            lines.append(f"{key}={value}\n")

    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.writelines(lines)
