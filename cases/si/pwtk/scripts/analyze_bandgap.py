#!/usr/bin/env python3
"""Analyze an external pwtk dataset with the standard QE helper."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from analysis_cli import analyze
    analyze("pwtk", "analyze_si_bandgap")
