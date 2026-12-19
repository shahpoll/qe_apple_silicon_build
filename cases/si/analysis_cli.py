"""Use saved workflow data for the case-local shortcuts. Never write to the archive."""
import argparse
from importlib import import_module
from pathlib import Path
import sys


def analyze(engine, module):
    cli = argparse.ArgumentParser(description=f"Analyze an external {engine} calculation")
    cli.add_argument("--base", type=Path, required=True, help=f"Fresh {engine} workflow directory")
    run = cli.parse_args().base.resolve()
    root = Path(__file__).resolve().parents[2]
    if run.is_relative_to(root/"cases") or not (run/"dataset.json").is_file():
        cli.error("Supply a completed external workflow. See docs/Workflow_Basics.md.")
    sys.path[:0] = [str(root/"scripts"), str(root/"cases/common/scripts")]
    from qe_validation.analysis import dataset
    from qe_validation.core import ValidationError
    try:
        if dataset(run).get("engine") != engine:
            cli.error(f"Expected a {engine} workflow directory")
        import_module(module).main(run)
    except ValidationError as exc:
        cli.error(str(exc))
