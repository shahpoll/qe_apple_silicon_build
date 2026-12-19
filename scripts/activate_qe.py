#!/usr/bin/env python3
"""Activate or roll back only an identified, numerically qualified release."""
import argparse
import json
import sys
from pathlib import Path

from qe_validation.install import activate
from qe_validation.core import ValidationError

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--install-prefix', type=Path, required=True)
parser.add_argument('--release', type=Path, required=True)
parser.add_argument('--qualification', type=Path, required=True)
args = parser.parse_args()
try:
    history = activate(args.install_prefix, args.release.absolute(), args.qualification.absolute())
    print(json.dumps(history, indent=2))
except (ValidationError, OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
    print(json.dumps({'state': getattr(error, 'state', 'ERROR'),
                      'reason': getattr(error, 'reason', 'ACTIVATION_INPUT'),
                      'detail': str(error)}), file=sys.stderr)
    raise SystemExit(2)
