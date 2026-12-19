# Numerical checks on Apple Silicon

The silicon study asks three questions. Does a denser basis or mesh change the result? Does the total energy predict the force? Can two workflows reproduce the same electronic spectrum?

| Study | Evidence | Observation |
|---|---|---|
| [Band edges and orbital character](silicon.md) | 201 k points, eight bands and a separate uniform mesh | The sampled indirect gap is 0.572 eV. |
| [Cutoffs and Brillouin-zone sampling](convergence.md) | 20 sets of parameters, including a repeated reference | The candidate differs from the higher-cutoff, denser reference by 0.3713 meV per atom. |
| [Force and pressure](forces.md) | Nine total energies and two step sizes per derivative | The largest force discrepancy is 0.00000237 Ry/bohr. |
| [Manual commands and PWTK](workflows.md) | 1,608 eigenvalues, 1,751 DOS rows and 433 projection rows per workflow | All compared entries agree at the saved precision. |

![Silicon bands along the symmetry path and orbital projections computed from uniform sampling.](figures/silicon.png)

## Which calculations are these?

The [public installer](../docs/INSTALL.md) is the RC1 preview. These examples use **Quantum ESPRESSO 7.5** and include separate numerical studies performed during development. The study tables do not certify a new installation.

* **Spectra and repeated builds.** Two isolated source builds used the same physical Apple M4 Mac mini, 16 GiB of memory, native arm64 macOS 26.3 and OpenBLAS. The first used verified local sources. The second started with an empty source cache. Each produced 107 executables and passed 21 core checks. The independent manual and PWTK runs for the first build provide the [plotted samples](data/). The second build is represented by its rank measurements and comparison records.
* **Convergence.** The scan ran on a previously built QE 7.5 suite. In this scan and in the spectrum study, the bands calculation used `diagonalization='david'` and `diago_david_ndim=4`. These settings increase the Davidson workspace. An earlier calculation using the [RC1 input](../inputs/Si.bands.in) reported an unconverged eigenvalue even though the workflow completed. The band figures use the repeat without that warning. The comparison uses XML eigenvalues before rounding.
* **Forces.** A separate displaced-cell experiment used 80/800 Ry cutoffs, a 12³ mesh, two MPI ranks and an electronic convergence threshold of $10^{-11}$ Ry. This check uses self-consistent energies and derivatives. It does not require a band-path calculation.

## Repeated silicon calculations

| Observed MPI ranks | First build (Ry/cell) | Second build (Ry/cell) |
|---:|---:|---:|
| 1 | −22.83927198 | −22.83927198 |
| 2 | −22.83927198 | −22.83927198 |
| 4 | −22.83927198 | −22.83927198 |

Three additional two-rank runs on each build gave the same printed energy. See the [12 SCF records](data/ranks.tsv) and [workflow checks](data/workflow.json). These measurements test repeatability on the same computer. They give no speedup estimate or independent hardware validation.

## Replay the study

From the repository root, use Python 3.13 and the plotting dependencies. This reads the saved tables, checks their SHA-256 digests and the legacy DOS inputs, runs the numerical tests, and draws all four figures into `build/figures/`. It leaves the published plots intact. No QE installation or network connection is needed after installing the Python packages.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r validation/requirements.txt
.venv/bin/python -B validation/replay.py
```

For a fresh electronic calculation, follow the [RC1 workflow guide](../docs/Workflow_Basics.md). The RC1 defaults differ from the study in the bands solver settings. A direct repeat of the study requires the settings above and preservation of the band XML before generating the uniform-mesh data.

## Data and limits

The [checksum list](SHA256SUMS) covers the numerical exports, two archived spectra and the silicon pseudopotential. The [workflow record](data/workflow.json) identifies the original files by their hashes. Large save directories and complete host logs are omitted. The plots verify differences, derivatives, grids and weights available from the tables. Convergence for another material, another observable or another software stack requires fresh calculations.

[Known limitations and failed checks](../docs/VALIDATION.md) · [Original silicon examples](../cases/si/README.md) · [Project overview](../README.md)
