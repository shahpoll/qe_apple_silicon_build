# Supported entrypoints

Use [the manager](../bin/qe-apple-silicon-build) to run `doctor`, `install`, `update`, `check`, `smoke`, `workflow`, `convergence`, `upstream`, `activate`, `rollback` and `status`. It resolves symlinks before locating the package. [Numerical checks](qe_validation/) use the Python standard library.

## Manager distribution

- **[Homebrew preview](../docs/INSTALL.md#homebrew-preview)**. The [external tap](https://github.com/shahpoll/homebrew-qe) packages the same RC1 manager and supplies its toolchain. Its wrapper selects Open MPI, GCC and CMake and provides defaults for `QE_PYTHON`, `QE_BLAS_LIBRARY` and `FFTW3_PATH`. The formula and its tests live in the tap.
- **[curl](../docs/INSTALL.md#curl-with-existing-tools)**. [install.sh](../install.sh) verifies the manager archive against the versioned release manifest. [package_release.py](package_release.py) creates a local archive for review. Publication is separate.

## Check the installed command

If both managers are present, select the intended executable explicitly. For Homebrew, run the following in Terminal.

```sh
manager="$(brew --prefix)/opt/qe-apple-silicon-build/bin/qe-apple-silicon-build"
"$manager" install --help
"$manager" doctor
```

For curl, use `manager="$HOME/.local/bin/qe-apple-silicon-build"` with the default installation. Both routes build QE separately. Source helpers verify pins and refuse to overwrite existing source trees. Builds and calculations keep their logs and failures outside the package.

After qualification, [select QE in a new terminal](../docs/INSTALL.md#select-qe-in-a-new-terminal). See [troubleshooting](../docs/Troubleshooting.md) if a manager is shadowed or a shared dependency changes.
