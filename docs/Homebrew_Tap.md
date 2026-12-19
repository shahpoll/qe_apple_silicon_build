# Installing with existing tools

Use the [versioned curl installer](../README.md#first-install) for the current manager. The older Homebrew tap targets an earlier release and is outside this installation route.

An OpenBLAS library already installed by a package manager can be used if it matches the rest of the native toolchain. [Find the library file](INSTALL.md#find-your-openblas-library) and set `QE_BLAS_LIBRARY`. The installer does not invoke a package manager or upgrade shared dependencies.
