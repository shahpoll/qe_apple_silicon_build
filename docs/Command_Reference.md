# RC2 command reference

Use `bin/qe-apple-silicon-build` from the checkout root or put the [local manager](INSTALL.md) on your PATH. Append `--help` to a subcommand to see its options. These commands refer to the unpublished RC2 source.

## Choose the right command

| Goal | Command and scope |
|---|---|
| Check dependencies | `doctor` checks tools and libraries. `doctor --deep` also compiles and runs a two-rank probe. |
| Prepare sources | `install --fetch-only` populates a verified cache. Add `--offline` to require local sources. |
| Compile QE | `install --profile core --jobs 2` creates a new inactive suite and tests an upstream SCF case. `update` uses the same process. |
| Qualify and select a new build | `install --profile core --activate` requires a passing core qualification before changing the active suite. |
| Run one silicon SCF check | `smoke --ranks 2` uses two actual MPI processes. `smoke --direct --ranks 1` is a separate diagnostic. |
| Qualify an existing suite | `check --profile core` or `validate --profile core` runs the full core campaign. `check --profile smoke` has narrower coverage. |
| Produce or compare datasets | Use `workflow --engine manual`, `workflow --engine pwtk` and `compare` as shown in the [silicon guide](Workflow_Basics.md). |
| Check numerical sensitivity | `convergence` tests silicon energy and path-gap budgets. `physical` checks force and stress consistency. |
| Inspect a run | `status RUN_DIRECTORY` checks the retained campaign records, including installation results for new builds. |

### Paths and options

| Setting | Use |
|---|---|
| `--qe-bin DIR` | Folder containing the selected QE programs. An explicit selection must agree with any `QE_BIN_PATH` or `QE_PW_BIN` set in the shell. |
| `--out-dir DIR` | New output directory outside the manager source tree. If omitted, numerical runs use unique folders under `QE_RUNS_DIR` or `~/.local/state/qe/runs/`. |
| `--install-prefix DIR` | Root of the versioned QE suites, normally `~/.local/share/qe`. Use a dedicated directory that is separate from the manager. |
| `--manager-prefix DIR` and `--bin-dir DIR` | Options for `install.sh` only. The manager's own releases live under the first directory and its public command goes in the second. Defaults are `~/.local/share/qe-manager` and `~/.local/bin`. |
| `--cache-dir DIR` | Persistent source cache. Defaults to `QE_CACHE_DIR` or `~/Library/Caches/qe-apple-silicon-build`. |
| `--backend openblas` | Default numerical backend. Point `--blas-library` or `QE_BLAS_LIBRARY` to its dylib. `--fftw-root` or `QE_FFTW_ROOT` selects the FFTW prefix. The alternative `accelerate` backend still requires FFTW. |
| `--jobs N` | Concurrent build jobs, at most eight and no more than the detected CPU count. MPI ranks are chosen separately. |
| `--download-timeout`, `--configure-timeout`, `--build-timeout` | Time limits in seconds for the respective stages. `--retries` allows 0–5 additional source transfer attempts. |
| `compare --band-atol` and `--spectral-atol` | Absolute tolerances for band energies in eV and the values in spectral tables. Each defaults to `1e-5`. Use a finite value from `0` to `1e-5` inclusive. |

Without an explicit selection or environment override, the manager checks the default active suite first. If there is no active selection, it considers `~/opt/qe-7.5/bin` and `pw.x` on PATH. Ambiguous choices require an explicit path. Use `unset QE_BIN_PATH QE_PW_BIN` before targeting a different suite.

For a custom QE prefix, select its `current/bin` explicitly after activation. To test an inactive build, pass the full `releases/CANDIDATE/bin` path. For manual/PWTK comparisons use the same binaries and MPI rank count in both runs.

## Activation and rollback

To qualify a stored, inactive core release, substitute the real prefix and candidate directory printed by the installation. Choose a new directory for the check.

```sh
unset QE_BIN_PATH QE_PW_BIN
prefix="$HOME/.local/share/qe"
release="$prefix/releases/REPLACE_WITH_CANDIDATE_NAME"
report="$HOME/qe-recheck-001"
qe-apple-silicon-build check --profile core --qe-bin "$release/bin" \
  --rank-sweep 1,2,4 --pipeline-ranks 2 --repeat-count 3 --out-dir "$report"
qe-apple-silicon-build status "$report"
```

Only proceed after the report is complete and passing. Use the actual release directory directly under `releases/` and the original `summary.json` from its current core check. If an automatic qualification passed but activation failed, set `report` to the existing build run's `qualification` directory after [checking the failure](Troubleshooting.md#a-build-passed-but-qe-is-unavailable). The following command changes the QE prefix's `current` link.

```sh
qe-apple-silicon-build activate --install-prefix "$prefix" \
  --release "$release" --qualification "$report/summary.json"
qe-apple-silicon-build smoke --qe-bin "$prefix/current/bin" --ranks 2
```

To switch back, substitute the earlier release and its own passing core report. For automatically qualified builds, the report is in the build run's `qualification/summary.json`. The top-level build summary covers a different set of checks.

```sh
qe-apple-silicon-build rollback --install-prefix "$prefix" \
  --release "$prefix/releases/REPLACE_WITH_PRIOR_NAME" \
  --qualification "/absolute/path/to/prior-check/summary.json"
```

Both commands recheck qualification identity, retained evidence, binaries, dependencies and platform. Rebuild and requalify after a dependency or platform change. Rollback changes the selected QE release only. Only `core` releases can be activated or rolled back in this preview. The `workstation` profile remains an inactive build option.

## Additional studies

`examples`, `davidson` and `upstream` require a matching QE source directory through `--source`. The latter two also require `--pseudo-cache` with the exact reference files. Use their individual `--help` output and consult the [validation limits](VALIDATION.md) before interpreting the results.

The separate `scripts/run_qe.sh` wrapper runs in your current calculation directory. It accepts `QE_RANKS`, `QE_BINDING`, `QE_MPI_LAUNCHER`, `QE_TIMEOUT` and `QE_RUNS_DIR`. It fixes numerical-library threads to one and rejects `QE_CPUSET`. Its result covers process execution and actual MPI ranks only.
