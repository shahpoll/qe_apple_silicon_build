# Can two workflows reproduce the same spectrum?

Manual commands and the PWscf ToolKit (PWTK) follow different routes to the same silicon calculation. A useful comparison checks the inputs, the parent wavefunctions and the actual samples before subtracting the outputs.

![DOS and residuals on a common energy grid for two pairs of runs. The archived runs disagree. The matched pair has a zero residual at stored precision.](figures/comparison.png)

The top panels show an excerpt of the two DOS tables on their original energy axes. Below each pair, $\Delta D(E)=D_{\mathrm{manual}}(E)-D_{\mathrm{PWTK}}(E)$. The maximum is taken over **all 1,751 points**, from −15 to 20 eV. The residuals use the original scale. There is no normalization, interpolation or energy alignment. Each panel compares two runs of the same version. The change in agreement cannot be attributed to upgrading QE alone.

## What went wrong in the archive?

The older [manual DOS](../cases/si/manual/data/silicon.dos) and [PWTK DOS](../cases/si/pwtk/data/silicon.dos) disagree by up to **5.6258 states/eV**. A constant scale factor cannot reconcile them.

| Raw energy (eV) | Manual (states/eV) | PWTK (states/eV) |
|---:|---:|---:|
| −1.600 | 0.2242 | 5.8500 |
| +11.600 | 0.9452 | 1.0690 |

For the projected DOS, the [manual log](../cases/si/manual/logs/si_projwfc.txt) reports 36 bands at 72 representative k points. The [PWTK log](../cases/si/pwtk/logs/si_projwfc.txt) reports eight bands along a 201-point path. The archived files do not establish the complete ancestry of every output. The log discrepancy is sufficient to reject a like-for-like projection comparison. It does not prove which parent file produced every total DOS value.

## What changed in the controlled comparison?

Both workflows used the same QE 7.5 programs, pseudopotential, cutoffs, sampling and broadening within each build. The band run used a larger Davidson workspace than the RC1 default. The path eigenvalues were saved separately before the 36-band uniform mesh calculation supplied the DOS and projection steps. Each run has its own dataset digest in the [workflow record](data/workflow.json).

| First build | Direct calculation | PWTK | Largest difference |
|---|---|---|---:|
| Eight XML energies at 201 k points | [Bands](data/manual-bands.tsv) | [Bands](data/pwtk-bands.tsv) | 0 eV |
| DOS at 1,751 energies | [DOS](data/manual-dos.tsv) | [DOS](data/pwtk-dos.tsv) | 0 states/eV |
| Projection tables at 433 energies | [PDOS](data/manual-pdos.tsv) | [PDOS](data/pwtk-pdos.tsv) | 0 states/eV |

The zeros describe equality at recorded precision. The [replay](silicon.py) compares the two first-build exports directly. The second build has separate recorded comparison summaries and file digests. Its full spectra are omitted. Repeating a workflow cannot establish the physical accuracy of a functional or pseudopotential.

The DOS here comes from `dos.x` with a 0.02 eV grid and 0.001470 Ry broadening. The [band figure](silicon.md) uses the more broadly smeared `projwfc.x` total alongside its orbital projections. No smoothing was added to either figure.

[Study overview](README.md) · [Run the public RC1 workflow](../docs/Workflow_Basics.md)
