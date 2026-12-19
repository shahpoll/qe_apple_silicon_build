# Validation status and known limits

**The core silicon workflow has passed on one physical Mac.** Broader module qualification and an independent installation remain open. See [Mac compatibility](COMPATIBILITY.md) for the environment and the second-device test.

## How to interpret current results

Validation revision 3 checks the retained inputs and outputs before reporting success and again on inspection. Earlier captures, including revision 2 development runs, need a fresh check for activation. The v2 silicon fixture and the validation revision are separate identifiers. `status` reports earlier records as `HISTORICAL` and unknown revisions as `UNSUPPORTED`. A past success can have `recorded_complete: true` with `complete: false` and exit code 2. Only a fresh, complete core qualification tied to the selected release can authorize activation. Status verification requires the retained run folder, including workflow scratch.

Build reports bind the program count to the retained `suite.json` inventory by SHA-256. Activation requires the eight core programs, their resolved dependencies and the platform recorded during qualification to agree with the build. Activation also verifies that the full release manifest is unchanged since the core check and inspects the live binaries. Keep the original build records, qualification folder and release manifest together.

For BFGS `relax` and `vc-relax`, the electronic convergence message and geometry end marker are insufficient. The log must confirm ionic convergence. Exhausting the step budget fails the check even when QE exits successfully. Damped minimization uses its own convergence marker. The NEB and XSpectra examples keep the measured tables alongside the corresponding case logs.

A manual/PWTK pair must use distinct run IDs, the same executable digests, and matching requested and observed MPI ranks at all six engine stages. PWTK uses a fresh temporary home to isolate local overrides. The comparison checks 201 × 8 sorted XML levels with a default absolute tolerance of 0.000010 eV. Plotting tables have lower precision.

For the pinned broadened silicon spectra, integration to 6.213 eV is checked against 7.9870 total and 7.9161 projected electrons, each within 0.020 electrons. The bounds account for printed precision. They are fixture-specific and should not be transferred to other materials or broadening parameters. For selected upstream tests, ambiguous pseudopotentials without a unique reference identity remain blocked.

## RC2 development checks on 12 December 2026

These tests used a prepared Apple M4 running native macOS 26.3 and OpenBLAS. The archived October executable and newly built suites were tested separately. Counts refer to cases within each run.

| Test | Observed result | What was exercised |
|---|---|---|
| Prepared toolchain | Passed | Compiled and ran a Fortran probe on two MPI ranks using FFTW3, BLAS and LAPACK |
| Two isolated installations | 5/5 build stages and 21/21 core checks each | Existing verified inputs in one home and a cold network fetch in another. Both built offline, activated and passed a two-rank smoke test. |
| Silicon SCF | −22.83927198 Ry/cell | 1, 2 and 4 observed MPI ranks. The Fermi energy was 6.4346 eV. |
| Silicon workflow | 12/12 PWTK stages and 4/4 comparison checks on each build | Distinct manual and PWTK datasets with matching physics. Includes bands, DOS and projected DOS. |
| Finite differences | 11/11 | Force and stress consistency on the first rebuilt suite |
| Convergence rerun | 62/62 | Revised band fixture on the previously built 7.5 suite, including all 20 band calculations |

The [v2 silicon fixture](../profiles/silicon-workflow.json) uses a Davidson workspace of four for the eight-band path. The workflow checks all 201 k points and uses XML eigenvalues for gap decisions. It rejects final band or NSCF diagonalization warnings, incomplete spectra, empty force constants and nonfinite phonon modes. A warning during an earlier SCF iteration is assessed separately from the final solve.

The 50/400 Ry, 12³ candidate differed from the 80/800 Ry, 16³ reference by **+0.3713 meV/atom** in total energy and **−0.0428 meV** in path-sampled gap. Both absolute differences are below the respective 1 meV/atom and 1 meV budgets. Rounded plotting files had obscured the gap difference. These checks concern the stated model and sampled path. They do not establish experimental accuracy.

### Methane response

The original single-polarization QE 7.5 Lanczos fixture previously printed NaNs. In the single-axis path, the upstream source allocates one polarization slice but passes a count of three operators into the projection routine. This is a plausible explanation for unreliable extra components. The exact cause requires an instrumented upstream build. The manager now blocks this case and its dependent spectrum while retaining the SCF stage and the original record.

A **separate XYZ diagnostic** on the first rebuilt suite completed 200 iterations per direction. Over 3,501 frequencies the largest absolute discrepancy in the X response against the bundled spectrum was below 0.000026, within the diagnostic limit of 0.003. This result leaves the single-axis path unqualified. No upstream Fortran source was patched.

## Historical device study

These results are from **15 October 2026**, not a fresh test of every later OS or toolchain. The device was an Apple M4 with 16 GiB RAM, native arm64 macOS 26.3 (25D125), GCC/gfortran 15.2, OpenMPI 5.0.8, and CMake 4.1.2. The recommended numerical backend was an explicitly selected OpenBLAS library.

| Check | Recorded outcome | Scope |
|---|---|---|
| Clean source build | 107 generated executables | Presence and dependency inventory |
| Core campaign | 21 passed | Silicon workflow, upstream SCF seed, actual MPI ranks 1/2/4, three repeats |
| Convergence study | 62 passed | Declared cutoff/density/mesh study and stronger repeated references |
| Force/stress consistency | 11 passed | Nonzero displacement and two finite-difference step sizes |
| Manual/PWTK comparison | Four gates passed | Same canonical inputs and raw grids, without fitted normalization |
| Selected upstream catalog | 33 passed, 17 blocked, one failed | Finite module-specific references; incomplete coverage |

The silicon regression gave −22.83927198 Ry/cell and an SCF Fermi energy of 6.4346 eV. The 50/400 Ry, 12³ candidate differed from the 80/800 Ry, 16³ reference by 0.3713 meV/atom, within its predeclared 1 meV/atom budget. These values are reproducibility checks for that fixture. They are not universal cutoff recommendations or experimental validation.

PW and PH use the requested pipeline ranks. Postprocessors use **one managed MPI rank** in the tested core profile. Other layouts require their own qualification. Path-sampled Kohn–Sham gaps are labeled accordingly; they are not measured fundamental gaps.

## Remaining limits from the October study

- **Methane Lanczos** failed in October. The December diagnostic and the guard above preserve that distinction.
- **Missing exact references:** several USPP/PAW/metal and dependent response cases require historical pseudopotentials with exact benchmark hashes. Current files with the same names were not substituted. Davidson reference qualification is also blocked by missing exact files.
- **Execution-layout sensitivity:** two-rank BANDS raised a severe floating-point flag. The managed one-rank postprocessing profile passed; the two-rank layout remains unqualified.
- **Backend comparison:** raw acoustic-mode differences exceeded the fixed 0.01 cm⁻¹ budget. A separate comparison of explicitly ASR-corrected Gamma modes passed that same budget. The raw comparison remains failed.
- **Advanced scope:** CP trajectory references do not establish timestep or energy-drift convergence. Full Wannier90 integration, arbitrary materials/options, and comprehensive independent review remain unfinished.

An earlier convergence report accepted outputs before the severe-IEEE policy was enforced. Reinspection rejected 60 flagged execution cases and blocked their agreement gates. A separate strict OpenBLAS rerun passed all 62 cases with unchanged numerical budgets. The older report is retained as superseded evidence.

## How to interpret a result

A build proves that programs were produced. A launch proves they started. A completed calculation, converged calculation, reference agreement, and adequacy for a scientific question are additional claims with separate checks. Successful plotting is not numerical qualification.

Every campaign freezes its expected cases and records actual ranks, finite metrics, tolerances, inputs, command identity, and raw output. Missing prerequisites or failed parents remain blocked. A serial retry cannot satisfy an MPI requirement, and a failed tolerance is not widened to obtain a pass.

The GitHub **Checks** workflow tests the installer, parsers, paths, and failure handling. It does not build a complete QE suite or establish physical correctness. Full device numerical CI is a separate manual workflow requiring prepared hardware and tools.

## Evidence and historical records

New users get their own evidence under `~/.local/state/qe/runs/` or an explicit fresh `--out-dir`. Raw October build/calculation logs and source snapshots are retained separately on the maintainer's device; they are **not included in the manager download**. The [dated implementation record](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/docs/implementation-status-2026-10-15.md) lists the local evidence names. Maintainer-only historical plans are linked from the [documentation index](README.md).

Before production science, choose the model and observables, then converge the relevant cutoffs, sampling, empty bands, smearing, broadening, or dynamics settings. A passing silicon example does not make a different material or feature combination qualified.
