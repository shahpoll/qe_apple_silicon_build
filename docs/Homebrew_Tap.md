# Homebrew preview for Apple Silicon

The [Homebrew tap](https://github.com/shahpoll/homebrew-qe) packages the same [RC1 manager](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1) as the curl installer. Homebrew supplies the build tools and libraries. The manager compiles Quantum ESPRESSO 7.5 in your home directory and checks it before activation.

[First installation](../README.md#option-a-homebrew-preview) · [Resume an installation](INSTALL.md#homebrew-manager) · [Use existing tools with curl](../README.md#option-b-curl)

## Check the installed formula

Use the full formula name for the first installation. The aliases `qe` and `qe-macos` point to the same manager. Neither alias installs a prebuilt `pw.x`.

```sh
brew list --versions qe-apple-silicon-build
brew test shahpoll/qe/qe-apple-silicon-build
```

The [formula test](https://github.com/shahpoll/homebrew-qe/blob/main/Formula/qe-apple-silicon-build.rb) checks the installed commands, rejection of a missing QE directory and the checksums of the silicon input and pseudopotential. To run a calculation, [select your active suite](INSTALL.md#select-qe-in-a-new-terminal).

## What we tested

On an Apple M4 Mac mini, we installed, removed and reinstalled the manager in an isolated Homebrew directory using copies of the existing dependencies. The formula passed `brew test`, `brew audit --strict` and `brew style`.

Two silicon calculations with the packaged manager and an existing QE 7.5 build each used two MPI ranks. Both matched the reference energy of **−22.83927198 Ry per cell**, Fermi energy of **6.4346 eV** and electron count of **8**. A clean QE build with the latest Homebrew dependencies remains unverified. See the [validation limits](VALIDATION.md) for the separate core calculations.

## Upgrades and removal

The manager and QE have separate lifetimes. `brew upgrade shahpoll/qe/qe-apple-silicon-build` updates the manager. `brew uninstall shahpoll/qe/qe-apple-silicon-build` leaves the QE releases and run records in your home directory. If shared libraries change, [check the linked dependencies](Troubleshooting.md#diagnose-a-failed-run) before using an older build.
