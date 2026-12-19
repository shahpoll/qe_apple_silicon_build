# How dense a mesh does silicon need?

At a plane-wave cutoff of **50 Ry**, a charge-density cutoff of **400 Ry** and a **12 × 12 × 12** mesh, silicon's calculated total energy differs from the joint reference by **+0.3713 meV per atom**. The indirect gap along the sampled path differs by **−0.0428 meV**. Both fall within the chosen tolerances of 1 meV per atom and 1 meV, respectively.

![Total energy and sampled gap relative to each scan endpoint. The largest changes occur on the coarsest meshes. Insets show meshes from 8 to 16 points per direction.](figures/convergence.png)

Each column subtracts its own rightmost point. The vertical scales differ. Lines join calculated points and dashed lines mark the relevant 1 meV limits where shown. The insets enlarge the same five fine meshes. The first scan increases both cutoffs together, keeping the density cutoff at eight times the wavefunction cutoff.

In the mesh scan, raising $N$ from 8 to 10 reduces the energy difference from 2.00 to 0.40 meV per atom. The gap was already within 1 meV at $N=8$. A single observable would have given an incomplete answer.

## Is the reference stable?

For each scan, the last step must change each observable by at most half its tolerance. The same test applies to the repeated joint reference. The final comparison changes both cutoffs and the mesh together.

| First setting minus second | Total energy (meV/atom) | Path gap (meV) |
|:---|---:|---:|
| 60/480 vs 80/640 Ry at $N=12$ | +0.1418 | +0.0105 |
| 60/640 vs 60/800 Ry at $N=12$ | +0.0016 | −0.0002 |
| $N=14$ vs 16 at 60/800 Ry | +0.0209 | −0.0161 |
| Repeat vs reference at 80/800 Ry and $N=16$ | 0.0000 | 0.0000 |
| **50/400 Ry, $N=12$ vs 80/800 Ry, $N=16$** | **+0.3713** | **−0.0428** |

These are differences from finite references. A stable final step alone cannot bound the error relative to an infinite basis or an infinitely dense mesh.

## What was calculated?

Quantum ESPRESSO 7.5 ran on a previously built OpenBLAS suite. The two-atom primitive cell of diamond-structure Si used PBE, a lattice constant of 10.26 bohr, the [silicon pseudopotential](../cases/common/pp/Si.pbe-n-rrkjus_psl.1.0.0.UPF) and Methfessel-Paxton smearing of 0.02 Ry. The unshifted $N^3$ mesh determines the self-consistent density at a threshold of $10^{-8}$ Ry. The electronic calculations used two MPI ranks and postprocessing used one. The reported total energy includes the smearing contribution.

The band calculation uses a separate 201-point path through Γ, X, W, K, Γ and L. For each of eight spin-degenerate levels at each point, the XML stores the eigenvalue in Hartree. Four bands are occupied by electron counting. The two extrema can occur at different points on the path $\mathcal{P}$.

$$
E_{\mathrm{g,path}}=\min_{k\in\mathcal{P}}\epsilon_{5k}-\max_{k\in\mathcal{P}}\epsilon_{4k}.
$$

This is a sampled Kohn-Sham gap. Extrema elsewhere in the Brillouin zone remain possible.

This study sets `diagonalization='david'` and `diago_david_ndim=4` in the band step. The latter is the Davidson workspace multiplier. The [public RC1 band input](../inputs/Si.bands.in) leaves it at the default. The earlier study produced unconverged-eigenvalue warnings in all 20 band calculations. All 20 band solves here finished without those warnings. Four self-consistent calculations reported an intermediate warning and then converged in a later iteration. The older [QE 7.4.1 examples](../cases/si/convergence/README.md) are separate.

## Check the differences

The [20-row table](data/convergence.csv) stores the cell energies from the self-consistent output, the XML extrema, their values in the plotting tables, warning counts and SHA-256 hashes for the SCF logs, band XML and plotting tables. The original study comprised 20 sets of three steps (self-consistency, bands and postprocessing) and two comparison checks. The [script](convergence.py) repeats the comparisons from the compact data. Reconstructing the extrema requires the full spectra.

The energy difference uses 13.605693122994 eV per Ry and two atoms per cell. The printed cell energies have eight decimal places in Ry. One last digit amounts to about 0.000068 meV per atom. The candidate and reference path gaps from XML are 0.57280361 and 0.57284641 eV. Subtracting the band edges printed to four decimal places in eV gives 0.5728 eV for **both**. Extra digits retain numerical differences within this calculation. They do not establish experimental accuracy.

Run the comparison from the repository root with Matplotlib for the figure. The tests use the Python standard library.

```sh
python3 -B validation/convergence.py --output build/figures/convergence.png
python3 -B -m unittest discover -s validation -p test_convergence.py
```
