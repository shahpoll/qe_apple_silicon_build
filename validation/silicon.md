# Where are the silicon band edges?

The lowest conduction energy sampled here occurs between Γ and X. The maximum occupied energy occurs at Γ. The band structure and the density of states (DOS) share a vertical energy scale referenced to the valence-band maximum.

![The blue occupied and green empty bands are shown beside the total density of states and the Si s and p projections. The marked path gap is 0.572 eV.](figures/silicon.png)

## A path for the bands

The primitive cell contains two Si atoms at fractional positions (0, 0, 0) and (¼, ¼, ¼) with a conventional cubic lattice constant of 10.26 bohr. The [PBE pseudopotential](../cases/common/pp/Si.pbe-n-rrkjus_psl.1.0.0.UPF) gives eight valence electrons. For this nonmagnetic semiconductor the lower four bands are filled.

The geometry and path follow the [band input](../inputs/Si.bands.in). For this study the bands step used `diagonalization='david'` and `diago_david_ndim=4`. At each of the 201 positions the [table](data/manual-bands.tsv) gives the Cartesian coordinates in units of $2\pi/a$ and eight XML eigenvalues in Hartree. The horizontal coordinate is cumulative distance along the path. Each of the five segments has 40 intervals.

| Quantity | Rule | Result |
|---|---|---:|
| Valence maximum | Largest fourth eigenvalue | 6.212614 eV |
| Sampled conduction minimum | Smallest fifth eigenvalue | 6.784553 eV |
| Sampled indirect gap | Difference of the two extrema | 0.571938 eV |
| Smallest direct gap on the path | Minimum of the fifth minus the fourth at the same k point | 2.562437 eV |

Energies are differenced before rounding. The markers use the second occurrence of Γ and the 35th point including the start of the path. The first and second Γ positions describe the same wavevector. The plot shows a window of the eight calculated bands. The shaded interval marks the path gap. Neither a search over the full Brillouin zone nor an optical measurement is implied.

## A mesh for the density of states

The [charge density](../inputs/Si.scf.in) uses an 8 × 8 × 8 mesh with 30 Ry and 240 Ry cutoffs. A separate [non-self-consistent calculation](../inputs/Si.nscf.in) uses 36 bands on a 12 × 12 × 12 mesh. The band path cannot stand in for this volume sampling.

All curves in panel b come from the same [projection output](data/manual-pdos.tsv) at 0.02 Ry broadening. The total DOS is the total column from `projwfc.x`. The $s$ and $p$ curves sum the corresponding local densities on both Si sites. They need not exhaust the total DOS. The integrated total and projected weights through the printed 6.213 eV reference are 7.987 and 7.916 states per cell. The projection file uses a 0.05 eV step. The [separate DOS comparison](workflows.md) uses `dos.x` with a different broadening and energy grid.

The 6.4346 eV Fermi energy in the [SCF reproducibility check](data/ranks.tsv) comes from the smeared self-consistent calculation. The 6.213 eV DOS reference and the band maximum have separate definitions. No curve has been shifted to match experiment.

[Data and replay](README.md) · [Cutoff study](convergence.md) · [Analysis code](silicon.py)
