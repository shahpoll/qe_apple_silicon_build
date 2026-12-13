# Quantum ESPRESSO on Apple Silicon

Build **Quantum ESPRESSO 7.5** from verified sources on an Apple Silicon Mac. Run a silicon calculation, check the results against reference values and keep a record of the exact software and inputs used.

[Installation](docs/INSTALL.md) · [Mac compatibility](docs/COMPATIBILITY.md) · [Silicon workflow](docs/Workflow_Basics.md) · [Validation](docs/VALIDATION.md) · [Troubleshooting](docs/Troubleshooting.md)

> **v2.0.0-rc.2 is an unpublished preview.** The core workflow passed on one M4 running macOS 26.3. Other Macs still need independent testing. The [published RC1 installer](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1) follows the [RC1 instructions](https://github.com/shahpoll/qe_apple_silicon_build/blob/v2.0.0-rc.1/docs/INSTALL.md).

## Get started from this checkout

Use a native arm64 terminal. Have Apple Command Line Tools, Python 3.12+, CMake 3.20+, Git, curl, GNU Fortran, Open MPI, OpenBLAS and double-precision FFTW3 with headers installed. Allow **at least 8 GiB free** for the build and additional space for results. Full qualification needs four MPI slots.

New Mac? Follow the [prerequisite setup](docs/INSTALL.md#prerequisites) first. If QE is already installed, [check the existing suite](docs/INSTALL.md#check-an-existing-suite) before rebuilding.

### 1. Check the toolchain

Open Terminal in the extracted repository folder. The deep check compiles and runs a small two-rank calculation using the numerical libraries.

```sh
export PATH="$PWD/bin:$PATH"
qe-apple-silicon-build doctor --deep
```

### 2. Download once, then build locally

Run each step after the preceding one passes. An interrupted download can be retried with the first command. The second command uses the verified cache and selects the new release only after core qualification passes.

```sh
qe-apple-silicon-build install --fetch-only
qe-apple-silicon-build install --offline --profile core --jobs 2 --activate
```

### 3. Confirm the selected suite

Look for **ACTIVATED** in the final installation result. Clear old QE selectors in this terminal so the manager can find the new default release. Confirm the displayed path and the two-rank result.

```sh
unset QE_BIN_PATH QE_PW_BIN
qe-apple-silicon-build smoke --ranks 2
```

Activation sets the manager's `~/.local/share/qe/current` link. Your shell may still find another `pw.x` on its PATH. Use `"$HOME/.local/share/qe/current/bin/pw.x"` for direct execution or set `--qe-bin` on manager commands. See the [command reference](docs/Command_Reference.md) for custom prefixes, updates and rollback.

## What a passing result covers

| Check | Evidence |
|---|---|
| Build | Pinned sources, compiled executables, native dependency inventory and an upstream calculation |
| Core qualification | Silicon SCF, bands, uniform NSCF, DOS, projected DOS, charge density and phonons, plus actual 1/2/4-rank runs and three repeats |
| Additional studies | Separate convergence, finite-difference and manual/PWTK comparisons for the documented fixtures |

The [validation record](docs/VALIDATION.md) describes coverage and open issues including the methane response test. Verify cutoffs, pseudopotentials and observables for your own system before using results in research.

## Find and verify a run

The default run folder is `~/.local/state/qe/runs/`. Each attempt has its own inputs, logs, numerical assertions and report. For custom storage, pass a **new directory outside this checkout** with `--out-dir`. Retain the run folder so the manager can check its evidence.

```sh
qe-apple-silicon-build status /path/to/run
```

A current passing run reports `contract_status` of `CURRENT` and `complete` of `true`. Older reports can show `recorded_complete` under their original rules. Rerun `check --profile core` against the intended suite before activating or rolling back with older evidence.

See [files and recovery](docs/INSTALL.md#files-and-recovery), the [documentation index](docs/README.md), [changelog](CHANGELOG.md) and [contributing guide](CONTRIBUTING.md).

This independent community project distributes its tooling under the [MIT license](LICENSE). Quantum ESPRESSO and its [reference fixtures](fixtures/upstream-qe75/pw_scf/UPSTREAM_LICENSE) retain their upstream licenses.
