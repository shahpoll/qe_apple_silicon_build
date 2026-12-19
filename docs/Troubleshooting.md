# Troubleshooting the RC2 preview

Start with the **first failing step**. Later stages often say `BLOCKED` because a prerequisite failed. If you are using the published RC1 manager, follow its [versioned guide](https://github.com/shahpoll/qe_apple_silicon_build/blob/v2.0.0-rc.1/docs/INSTALL.md) or switch to the [local RC2 manager](INSTALL.md).

## The command is missing or has different options

```sh
command -v qe-apple-silicon-build
"${QE_PYTHON:-python3}" --version
uname -m
```

If the command points to an older version, run `export PATH="$PWD/bin:$PATH"` from the RC2 checkout root. For an isolated local package, prepend the `bin` directory printed during installation instead. The default public command directory is `~/.local/bin`. Restore these settings when opening a fresh terminal.

| Message or symptom | Next step |
|---|---|
| RC2 release URL fails | The preview is unpublished. Run from the checkout or [install a local package](INSTALL.md#install-a-local-manager-package). If you moved it to another Mac, [use the new archive path](INSTALL.md#use-a-copied-package). |
| `DOWNLOAD_HASH_MISMATCH` or `MANAGER_RELEASE_MISMATCH` | Check that the installer, manifest, archive and checksums came from the same trusted package. Keep the failed attempt for diagnosis. |
| `PACKAGE_INCOMPLETE` or `PACKAGE_DISPATCH_FAILED` | A required file is missing or a command failed to start. Check the attempt's `dispatch.stderr.log` if present. Obtain a complete verified package or rebuild it from a complete checkout. |
| `PREFIX_CONFLICT` | Keep both `--manager-prefix` and the public `--bin-dir` outside all QE releases. Paths such as `current/bin` resolve to a particular release. Choose a separate manager directory and a command directory such as `$HOME/.local/bin`. |
| `PUBLIC_ENTRYPOINT_CONFLICT`, `ACTIVATION_CONFLICT` or `RELEASE_CONFLICT` | Inspect the existing path. Select a fresh dedicated prefix and bin directory if the path belongs to another installation or contains changes. |
| `INSTALL_LOCKED` | Wait for the active manager installation to finish. If a legacy lock remains, inspect its previous attempt before intervening. |

## The dependency check fails

Run `qe-apple-silicon-build doctor --deep`. The [prerequisites](INSTALL.md#prerequisites) list includes an optional Homebrew setup.

| Message | What to check |
|---|---|
| `PLATFORM_UNSUPPORTED` or `ARCHITECTURE_MISMATCH` | Use a native arm64 terminal, Python and compatible libraries. Check a library with `lipo -archs /path/to/library.dylib`. |
| `PREREQUISITE_MISSING`, `SDK_MISSING` or `CMAKE_VERSION` | Verify the listed command on PATH, the active Apple developer tools and CMake 3.20 or newer. |
| `BLAS_PATH_REQUIRED` or `OPENBLAS_INVALID` | Use a native `libopenblas.dylib` with BLAS and LAPACK exports. Supply the complete file path. |
| `FFTW3_MISSING` | Point `QE_FFTW_ROOT` to a directory containing both `include/fftw3.h` and `lib/libfftw3.dylib`. |
| `MPI_MISMATCH` or `MPI_COMPILER_MISMATCH` | Compare `mpirun --version`, `mpif90 --showme:version`, `mpif90 --showme:command` and `command -v gfortran`. Select one coherent Open MPI installation on PATH. |
| `C_PROBE_FAILED`, `LINK_PROBE_FAILED` or `MPI_PROBE_FAILED` | Read the compiler or launcher error printed by `doctor --deep`. Check that the terminal permits local MPI communication and can start two processes. |
| `DISK_BUDGET` | Check the output volume with `doctor --work-dir /Volumes/Work`. Choose a writable volume with more space for both build and retained evidence. |

## Fetching or building stops

- **Network or Git failure.** Run `install --fetch-only` again with the same cache after restoring connectivity. See `cases/verified_source/attempt-001/transfers.jsonl` in the fetch run when available. The manager verifies completed entries before reuse.
- **`OFFLINE_CACHE_MISS`.** The archive and external Git revisions must all be available. Warm the cache online, then test it with `install --offline --fetch-only`.
- **`CACHE_HASH_MISMATCH` or `GIT_COMMIT_MISMATCH`.** Keep the suspect cache separate. Use a fresh `--cache-dir` and verify the pins in `profiles/sources.json`.
- **`GIT_SOURCE_INVALID`.** A transferred cache needs its own Git objects and hidden metadata. Linked objects or references back to another machine's object store can prevent offline use. Recreate the cache in a new directory with `install --fetch-only`.
- **`FILESYSTEM_UNSUPPORTED`.** Use a writable local APFS volume. The cache needs hard links. Check that the build and installation directories allow executable files and symbolic links. Free space alone does not establish these capabilities.
- **`INSTALL_PROTECTED`.** Use a dedicated QE `--install-prefix` such as `$HOME/.local/share/qe`. Keep it separate from the checkout, the manager's `--manager-prefix` and other installations. Leave existing `releases` links and unrelated files untouched.
- **`OUTPUT_EXISTS` or `OUTPUT_PROTECTED`.** Omit `--out-dir` for a unique run, or select a new path outside the package.
- **Configuration or compilation failure.** Inspect `cases/configure/attempt-001/` or `cases/build/attempt-001/` in the build run. Read `stderr.log` and the first error in `stdout.log`. Use a new run directory for the next attempt.

## A build passed but QE is unavailable

```sh
qe-apple-silicon-build status /absolute/path/to/build-run
```

Read `install-result.json` and `candidate.json` in the run directory. A successful build can leave the previous QE version selected.

| Outcome | Recovery |
|---|---|
| `INACTIVE` | Use the candidate's exact `bin` path with `--qe-bin`. You can run the full core qualification and activate later. |
| `QUALIFICATION_FAILED` | Check `qualification/summary.json` and the first failed case. Resolve the cause and repeat the core check in a fresh run directory. |
| `ACTIVATION_FAILED` | Check free space and permissions. Inspect the QE prefix's `current` link and `activation-history.jsonl`. If qualification passed and the suite is unchanged, use the candidate and its original `qualification/summary.json` to [retry activation](Command_Reference.md#activation-and-rollback). |
| `ACTIVATION_LOCKED` | Another switch may be running. Wait for it to finish. If the lock persists, inspect `.activation-lock/owner.json` in the QE prefix before considering recovery. |
| `ACTIVATION_RECOVERY_REQUIRED` | Automatic restoration failed. Stop switching versions. Preserve `current`, any backup link named in the error, and the history file. Inspect the actual target before running QE. Use the exact path of a known, verified suite while resolving the storage failure. |
| `ACTIVATION_CONFLICT` or `ACTIVATION_BOUNDARY` | Confirm that the selected prefix belongs to QE, its current release and history belong there, and the candidate is a direct child of `releases/`. Preserve unrelated files. If needed, build in a fresh dedicated prefix. |
| Missing receipt or incomplete status | An interruption or full disk can prevent a result from being saved. Keep the run. Check the target of `current` and verify the displayed `pw.x` path before relying on it. Use a fresh check if evidence is incomplete. |

If you see `PATH_CONFLICT`, `PATH_AMBIGUOUS` or `ACTIVE_SUITE_MISSING`, clear old selectors with `unset QE_BIN_PATH QE_PW_BIN` and pass `--qe-bin` with the intended directory. Compare the resolved path and hash printed by the manager to your candidate.

For `ACTIVE_SUITE_BOUNDARY` or `SUITE_MANIFEST`, inspect the managed release and its original `release.json`. Do not manufacture a replacement record or redirect `current` by hand. After `BINARY_DRIFT`, `DEPENDENCY_DRIFT` or `PLATFORM_DRIFT`, rebuild and requalify. For `QUALIFICATION_OUTDATED`, run a fresh core `check` under the current validators. Only the `core` profile supports activation in this preview.

## The active pw.x is missing or changed

The manager verifies the existing `current` target before switching releases. A missing or changed `pw.x` can therefore block updates, activation and rollback with `ACTIVATION_CONFLICT`. Preserve the affected prefix, its history and run records. If another known-good suite is available, [check it by its exact release path](INSTALL.md#check-an-existing-suite).

To rebuild separately, first [verify or warm the source cache](INSTALL.md#prepare-for-offline-use). The following commands use a fresh QE prefix and require four available MPI slots. Run the smoke test only after the new installation reports `ACTIVATED`.

```sh
unset QE_BIN_PATH QE_PW_BIN
fresh=$(mktemp -d "$HOME/qe-recovery.XXXXXXXX")
qe-apple-silicon-build install --offline --profile core --jobs 2 \
  --install-prefix "$fresh" --activate
qe-apple-silicon-build smoke --qe-bin "$fresh/current/bin" --ranks 2
```

Keep the printed release path and continue passing `--qe-bin` explicitly. The default prefix still points to the old selection. With only two or three slots, use the [inactive build instructions](INSTALL.md#keep-a-candidate-inactive-or-use-another-volume) and smoke-test that candidate's exact `bin` directory.

## A numerical check fails

Open `VALIDATION_REPORT.md`, then the affected `cases/CASE/attempt-001/failure.json`, `manifest.json`, inputs and logs. Keep the original attempt and tolerances.

| Failure | Interpretation |
|---|---|
| `MPI_RANK_MISMATCH` or `MPI_RANK_UNKNOWN` | Verify the actual rank count in each output. For a comparison, both workflows need matching ranks at corresponding stages. A direct single-process test cannot replace missing MPI evidence. |
| `BINARY_MISMATCH` | Check that PWTK's launcher log reports the recorded QE executable path. Rerun both workflows using the same suite and rank count. A newer executable with the same filename can have a different hash. |
| `CONFIG_TOLERANCE` | Use the comparison defaults or tighter finite absolute tolerances between `0` and `1e-5` inclusive. |
| `EIGENVALUES_NOT_CONVERGED` or `FLOATING_POINT_EXCEPTION` | Inspect the affected stage and layout. A completion marker alone cannot establish convergence or finite results. |
| `FIXTURE_IDENTITY` or `PSEUDOPOTENTIAL_IDENTITY` | Restore the exact checked input or reference UPF. Names alone cannot establish file identity. |
| `PARENT_CALCULATION` or `BAND_COVERAGE` | Use the [managed workflow](Workflow_Basics.md) to generate the band path followed by a uniform 36-band NSCF calculation for DOS and projections. |
| `BAND_XML_MISMATCH` or `PDOS_COVERAGE` | Keep the original bands XML and plotting table together. Check for s and p projections from both atoms and the total projected DOS file. |
| `NUMERICAL_DISAGREEMENT` | Read the failing assertion and units. For PDOS, check the grid, broadening and [integrated spectral weights](Workflow_Basics.md#read-the-band-and-projected-dos-checks). |
| `RUN_IDENTITY`, `ENGINE_MISMATCH` or `PHYSICS_MISMATCH` | Compare two distinct fresh RC2 runs, one manual and one PWTK, with the same reference settings. |
| `EVIDENCE_HASH_MISMATCH` or `DATASET_DRIFT` | Locate the original complete run folder or create a fresh run. Preserve the changed evidence separately. |

Read [validation status](VALIDATION.md) for outstanding advanced-module and reference limitations.
