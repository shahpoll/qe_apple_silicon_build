#!/usr/bin/env python3
import argparse
from pathlib import Path
from qe_validation.analysis import MAX_ATOL, compare_runs
p=argparse.ArgumentParser(description='Compare matching fresh datasets with fixed grid/physics/tolerance contracts')
p.add_argument('--manual',type=Path,required=True);p.add_argument('--pwtk',type=Path,required=True);p.add_argument('--out-dir',type=Path)
for option in ('--spectral-atol', '--band-atol'):
    p.add_argument(option, type=float, default=MAX_ATOL,
                   help=f'Absolute tolerance from 0 to {MAX_ATOL} (default {MAX_ATOL})')
a=p.parse_args()
raise SystemExit(compare_runs(a.manual,a.pwtk,a.out_dir,a.spectral_atol,a.band_atol))
