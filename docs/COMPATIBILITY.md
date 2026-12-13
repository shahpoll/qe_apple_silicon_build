# Mac compatibility

The manager builds Quantum ESPRESSO 7.5 on the target Mac. The executables link to installed numerical and compiler libraries. **Transfer the source checkout or verified manager package and build locally.** Copying the compiled `bin` folder by itself can leave library references pointing to a different toolchain.

## Evidence as of 13 December 2026

| Target | Evidence for the RC2 preview |
|---|---|
| Apple M4, 16 GiB, macOS 26.3, native arm64 | Two isolated homes on the same prepared Mac. Both source builds produced 107 programs, passed 21 core checks, activated and passed a two-rank smoke calculation. |
| Other Apple Silicon devices | Independent install report pending. The same compiler and library combination is a starting point for testing. |
| Hosted arm64 macOS 15 and 26 | Opt-in [clean-build workflow](../.github/workflows/hosted-install.yml) prepared. No hosted RC2 result recorded. |
| Apple Silicon without developer tools | Install the [prerequisites](INSTALL.md#prerequisites) first. The manager does not install system dependencies. |
| Intel Mac or translated x86_64 shell | Outside the native arm64 build path. |

The recorded toolchain used Python 3.13.7, CMake 4.1.2, GNU Fortran 15.2.0, Open MPI 5.0.8, OpenBLAS 0.3.30 and FFTW 3.3.10. These are observed versions. Other combinations need their own deep check and calculation. The [validation record](VALIDATION.md) describes the numerical scope.

One build used existing verified sources. The other fetched the QE archive and all three pinned dependencies into an empty cache over the public network, then built offline. Both used the same installed compiler, libraries, hardware and OS. This tests installation isolation and recovery on a prepared machine. Fresh system setup and another physical device remain open.

The [release checklist](Release_Checklist.md) explains how a maintainer can request hosted checks before merging a same-repository pull request. Keep physical-device results separate from hosted jobs.

## Test a second Mac

1. Record the checkout or package hash. Start from the [installation guide](INSTALL.md) in a native terminal. Note any extra setup, changes to PATH and approximate setup time.
2. Run `doctor --deep` and fetch sources into an empty cache with `install --fetch-only --cache-dir "$HOME/qe-test-cache"`. Choose a fresh name if that path is already in use.
3. Reuse that cache for an [inactive build](INSTALL.md#build-and-qualify-qe) with `--offline --cache-dir "$HOME/qe-test-cache"` in a dedicated prefix. Keep the final candidate path and installation result.
4. Smoke-test the candidate's exact `bin` directory on two ranks. With four available slots, also run the [full core check](INSTALL.md#check-an-existing-suite) and inspect both run directories with `status`. On a smaller runner report the two-rank result separately.
5. Keep a [compatibility report](../.github/ISSUE_TEMPLATE/mac-compatibility.md) with actual results, the first failed stage and any manual intervention. Remove usernames, private paths, hostnames and credentials before sharing.

The manual [prepared-device workflow](../.github/workflows/migration-check.yml) runs this sequence in temporary directories with four available MPI slots. Its scope ends at an inactive qualified candidate. Test activation and rollback separately in a disposable prefix.
