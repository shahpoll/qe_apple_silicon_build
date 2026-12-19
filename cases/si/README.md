# Archived silicon calculations

For new calculations, use the [workflow guide](../../docs/Workflow_Basics.md). For the current study, open the [QE 7.5 figures and tables](../../validation/README.md).

The directories here preserve the original QE 7.4.1 manual, PWTK and convergence examples. The raw tables, nine plots and logs belong to those earlier runs. They do not validate the current release. The local paths in the logs identify the original run environment.

## Why the spectra differ

The old [comparison summary](comparison/data/si_comparison.txt) and [worklog](pwtk/WORKLOG.md) attributed a mismatch to normalization. The raw DOS curves differ in shape. The projection logs also show that the manual and PWTK calculations used different wavefunction sets. [Inspect the corrected comparison](../../validation/workflows.md) for the evidence and the separate matched runs.

The [cutoff and mesh scans](convergence/README.md) use their own parameters and scan endpoints. Keep them separate from the [joint convergence check](../../validation/convergence.md).

## Running a workflow

The case-local Python shortcuts require an explicit external run. For the plot and gap shortcuts pass `--base /path/to/run`. For the comparison pass `--manual`, `--pwtk` and a fresh `--out-dir`. Use the manager's `workflow` and `compare` commands with fresh external run directories. The current data checks require a valid `dataset.json`, which these archived calculations predate. Redraw the current figures with [the replay script](../../validation/replay.py).
