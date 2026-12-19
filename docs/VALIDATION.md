# Validation status and known limits

The [RC1 preview](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1) builds Quantum ESPRESSO 7.5 from source. The core numerical checks passed on a prepared Apple M4 Mac mini with 16 GiB of memory, macOS 26.3 and OpenBLAS. Other machines and toolchains require their own checks.

[Silicon figures and data](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/validation/README.md) · [Run the public workflow](Workflow_Basics.md) · [Check a failure](Troubleshooting.md)

## What the core checks establish

| Measurement | Observed result | Scope |
|---|---|---|
| Build inventory | 107 programs produced | The executable count alone says nothing about numerical accuracy. |
| Core calculation suite | 21 checks passed | Silicon, upstream SCF reference, 1, 2 and 4 MPI ranks, three repeats |
| Silicon SCF | −22.83927198 Ry per two-atom cell | Smeared SCF reference with a Fermi energy of 6.4346 eV |
| Manual and PWTK workflows | Four comparisons passed | Settings, bands, DOS and projected DOS, without fitted rescaling |
| Displaced atom and cell volume | 11 checks passed | Nine energy samples, a force comparison and an isotropic pressure comparison |
| Cutoffs and mesh | 0.3713 meV/atom difference | 50/400 Ry on 12³ versus 80/800 Ry on 16³ |

The original device environment used GCC and gfortran 15.2, Open MPI 5.0.8 and CMake 4.1.2. Electronic and phonon solvers used the requested ranks. The supported postprocessors ran on one managed MPI rank. The [device record](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/docs/implementation-status-2026-10-15.md) identifies the individual campaigns.

## Reading the band results

The original RC1 checks accepted a completed band calculation with a `c_bands` warning. The same warning appears in all 20 bands steps of the original OpenBLAS convergence scan. Its recorded count of 62 passing checks describes that validator. Treat the band values from those runs as provisional. In a new calculation inspect the final diagonalization messages before quoting a gap.

The [illustrated study](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/validation/README.md) uses separate QE 7.5 runs with a larger Davidson workspace for the bands step. The repeat finishes without those band warnings. It uses XML eigenvalues for the gap comparisons. The two isolated builds in that study share a single physical Mac. Their agreement establishes reproducibility on the tested setup.

## What remains unresolved

* **Portability.** In a separate [hosted development test](https://github.com/shahpoll/qe_apple_silicon_build/actions/runs/49106822455), macOS 15 and 26 runners both compiled QE. The upstream silicon check reported invalid-operation and division-by-zero flags. Both candidates failed numerical qualification before the separate smoke test. The cause remains open. This test does not describe a fresh RC1 installation.
* **Advanced calculations.** The selected upstream catalog on one fresh build recorded 33 passes, 17 blocked cases and one failure. The methane Lanczos response contained NaN, blocking its spectrum. Other failures to qualify include missing exact pseudopotentials for several USPP, PAW, metal and response references. A matching filename alone cannot establish identity.
* **Parallel layout.** A two-rank BANDS postprocessing run raised a severe floating-point flag. The successful one-rank profile does not extend to that layout.
* **Backend comparison.** The raw acoustic frequencies exceeded the fixed 0.01 cm⁻¹ tolerance. A separate comparison of Γ modes with the acoustic sum rule applied passed. The original failure stands.
* **Model scope.** The trajectory examples do not establish timestep or energy-drift convergence. General Wannier90 integration, wider material coverage and independent device testing remain open.

An older convergence study also failed reinspection for severe IEEE flags in 60 execution cases. The OpenBLAS repeat addressed that particular failure. The band warning above is a separate issue.

## Inspect your own installation

Each run keeps its inputs, executable identity, command, outputs and assertions in `~/.local/state/qe/runs/` or a new external directory. The [command reference](Command_Reference.md) explains `status`. A passing GitHub tooling test exercises the installer and validators. Successful installation on a particular Mac requires a local build and calculation.

The stored numerical tables support the comparisons shown in the study. Complete host logs and wavefunctions are outside the manager package. Before using a different material, choose the target observable and test its sensitivity to cutoffs, sampling, empty bands, broadening and any model-specific parameters.
