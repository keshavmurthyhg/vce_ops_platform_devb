"""Central locations for generated, non-promotable module artifacts.

This is a runtime dependency of scheduled digest generation and must be
included whenever notification or digest code is promoted.
"""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = PROJECT_ROOT / "outputs"


def module_output_dir(module_name: str, *categories: str) -> Path:
    """Return ``outputs/<module>/<category...>`` beneath the project root."""
    return OUTPUT_ROOT.joinpath(module_name, *categories)
