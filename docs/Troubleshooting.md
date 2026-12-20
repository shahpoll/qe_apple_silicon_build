# Troubleshooting

## Check which manager runs

Run `type -a qe-apple-silicon-build` to list matches. A curl installation in `~/.local/bin` can shadow Homebrew. Choose **one** path in this terminal.

For the [Homebrew preview](INSTALL.md#homebrew-preview) from the [external tap](https://github.com/shahpoll/homebrew-qe), use the stable formula path.

```sh
manager="$(brew --prefix)/opt/qe-apple-silicon-build/bin/qe-apple-silicon-build"
```

For the [curl installation](INSTALL.md#curl-manager), use the default path or your custom location.

```sh
manager="$HOME/.local/bin/qe-apple-silicon-build"
```

Run `"$manager" install --help` to check that the command reaches its scripts, then `"$manager" doctor`. If `pw.x` points elsewhere, [select QE in this terminal](INSTALL.md#select-qe-in-a-new-terminal).

## Check tools and libraries

The Homebrew wrapper puts its Open MPI, GCC and CMake tools first. Existing `QE_PYTHON`, `QE_BLAS_LIBRARY` and `FFTW3_PATH` settings override its defaults. To try the formula defaults without changing your shell settings, run `(unset QE_PYTHON QE_BLAS_LIBRARY FFTW3_PATH; "$manager" doctor)` with the Homebrew manager selected.

| Symptom | Check |
|---|---|
| `PREREQUISITE_MISSING` | Verify the [native tools](INSTALL.md#curl-with-existing-tools). Use one Open MPI installation for `mpicc`, `mpif90` and `mpirun`. |
| `BLAS_PATH_REQUIRED` | Set `QE_BLAS_LIBRARY` to the absolute path of the native `libopenblas.dylib` file. |
| CMake cannot find FFTW3 | Set `FFTW3_PATH` to a prefix containing `include/fftw3.h` and `lib/libfftw3.dylib`. RC1’s `doctor` skips FFTW. |

## Diagnose a failed run

Use `"$manager" status RUN_DIRECTORY` on the build. If it reached qualification, check its nested `qualification/` separately. Preserve `VALIDATION_REPORT.md`, `summary.json`, the failing case's `failure.json`, inputs and raw stdout and stderr.

| Symptom | Next step |
|---|---|
| `PATH_SELECTION` or `PATH_CONFLICT` | Check that the chosen `bin` contains `pw.x`. Run `unset QE_BIN_PATH QE_PW_BIN` before a new build or an explicit `--qe-bin`. |
| `OUTPUT_EXISTS` or `OUTPUT_PROTECTED` | Choose a fresh directory outside the package. Keep earlier attempts intact. |
| MPI socket or binding error | Inspect launcher logs and host permissions. The default is `--bind-to none`. A serial diagnostic leaves MPI unverified. |
| `DEPENDENCY_DRIFT` or `PLATFORM_DRIFT` | Rebuild and qualify after library or OS changes. Rollback cannot restore shared libraries or macOS. |
| `QUALIFICATION_SCOPE` | Use `--profile core --activate` for core activation. Workstation releases require full coverage and independent review beyond seed or core reports. |

## Check the scientific result

| Symptom | Next step |
|---|---|
| `PSEUDOPOTENTIAL_IDENTITY` | Recover the exact authenticated reference UPF. Verify its checksum even if the filename matches. |
| `FLOATING_POINT_EXCEPTION` | Preserve the flag and investigate that build and rank layout. Core postprocessing uses one MPI rank. Two-rank BANDS remains unqualified on the tested Mac. |
| `OPTIMIZATION_NOT_CONVERGED` | Verify explicit BFGS or damped-minimization convergence of the ions or cell in addition to electronic convergence. |
| Missing DOS or PDOS data | Follow the [silicon workflow](Workflow_Basics.md). Run bands first, then uniform NSCF with 36 bands before DOS and PDOS. |

SCF and DOS use different sampling and separate Fermi-energy references. Keep the specified grids and normalization. See [validation limits](VALIDATION.md) for unresolved backend and reference issues.
