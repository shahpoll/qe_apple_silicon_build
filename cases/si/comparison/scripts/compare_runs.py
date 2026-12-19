#!/usr/bin/env python3
"""Forward explicit external run paths to the standard comparison command."""
from pathlib import Path
import runpy


if __name__ == "__main__":
    script = Path(__file__).resolve().parents[4] / "cases/common/scripts/compare_si_runs.py"
    runpy.run_path(str(script), run_name="__main__")
