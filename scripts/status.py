#!/usr/bin/env python3
"""Inspect campaign records, retained numerical outputs and any automatic installation."""
import argparse
import json
from pathlib import Path

from qe_validation.core import ValidationError
from qe_validation.evidence import inspect_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    try:
        report = inspect_run(args.run)
    except (ValidationError, OSError, KeyError, ValueError, TypeError, AttributeError) as error:
        report = {'run': str(args.run), 'complete': False,
                  'reason': getattr(error, 'reason', 'EVIDENCE_INVALID'), 'detail': str(error)}
    print(json.dumps(report, indent=2))
    return 0 if report['complete'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
