# Install Quantum ESPRESSO 7.5 on Apple Silicon

This guide covers the **unpublished v2.0.0-rc.2 source preview**. Start with a copy of this checkout or a package built from it. The [published v2.0.0-rc.1 preview](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1) has [different instructions](https://github.com/shahpoll/qe_apple_silicon_build/blob/v2.0.0-rc.1/docs/INSTALL.md). Its installer does not provide the new features below. Running the RC2 installer without local arguments would request an unpublished release.

The **manager** is a small command-line tool. It builds **QE** from source on your Mac. If you already have QE 7.5, you can [check your existing suite](#check-an-existing-suite) before deciding whether to rebuild.

For a first install, check the prerequisites, then choose **one** way to run the manager. [Run from the checkout](#run-the-manager-from-source) to get started quickly, or [install a local package](#install-a-local-manager-package) to keep a standalone copy. Both paths continue at [Check the tools](#check-the-tools).

## Prerequisites

Open Terminal and check the machine, Apple developer tools and available space.

```sh
uname -m
xcode-select -p
df -h "$HOME"
```

- Use a native Apple Silicon terminal where `uname -m` prints `arm64`. If the developer tools are missing, run `xcode-select --install` and finish the installer before continuing.
- Allow **at least 8 GiB free** on the build volume, with extra room for the cache, runs and retained results. The deep check needs two MPI processes. Full core qualification needs four available MPI slots.
- Prefer a local writable APFS volume. The source cache needs hard links. Builds and installations need executable permissions and symbolic links. A drive that lets you copy ordinary files can still lack these features.
- Use Python 3.12 or later, CMake 3.20 or later, Git, curl, GNU Fortran and one Open MPI installation providing `mpicc`, `mpif90` and `mpirun`. The recommended backend uses OpenBLAS with LAPACK and double-precision FFTW3 with its development header.

### Optional setup with Homebrew

Skip this block if you have a working toolchain. If you use [Homebrew](https://brew.sh/) in a native terminal, the following commands install the dependencies and select them for this shell. Homebrew may update existing packages. The QE manager itself never runs Homebrew.

```sh
brew install python@3.13 cmake gcc open-mpi openblas fftw
export QE_PYTHON="$(brew --prefix python@3.13)/bin/python3.13"
export PATH="$(brew --prefix open-mpi)/bin:$(brew --prefix gcc)/bin:$(brew --prefix cmake)/bin:$PATH"
export QE_BLAS_LIBRARY="$(brew --prefix openblas)/lib/libopenblas.dylib"
export QE_FFTW_ROOT="$(brew --prefix fftw)"
```

With an existing toolchain, set `QE_PYTHON` to the Python executable if `python3` is unsuitable. For nonstandard locations, `QE_BLAS_LIBRARY` names a **file** and `QE_FFTW_ROOT` names the **directory** containing `include/fftw3.h` and `lib/libfftw3.dylib`. Keep using the same terminal for the remaining steps.

## Run the manager from source

In the top-level folder of this RC2 checkout, run the following commands. The first line preserves any Python choice made above. The PATH change applies to this shell.

```sh
export QE_PYTHON="${QE_PYTHON:-python3}"
"$QE_PYTHON" --version
export PATH="$PWD/bin:$PATH"
command -v qe-apple-silicon-build
qe-apple-silicon-build help
```

Check that the printed command points into this checkout. You can now [check the tools](#check-the-tools) directly.

## Install a local manager package

From the checkout root, build and test a standalone copy in a fresh folder. If you received a package, skip to [using a copied package](#use-a-copied-package).

```sh
export QE_PYTHON="${QE_PYTHON:-python3}"
preview=$(mktemp -d "$HOME/qe-preview.XXXXXXXX")
pkg="$preview/package"
"$QE_PYTHON" scripts/package_release.py --local-file --out-dir "$pkg"
(cd "$pkg" && shasum -a 256 -c SHA256SUMS)
```

Continue only if all three files report `OK`.

```sh
manifest=$("$QE_PYTHON" -c 'import pathlib, sys; print(pathlib.Path(sys.argv[1]).resolve().as_uri())' "$pkg/manager.json")
bash "$pkg/install.sh" --local-file --manifest-url "$manifest" \
  --manager-prefix "$preview/manager" --bin-dir "$preview/bin"
export PATH="$preview/bin:$PATH"
command -v qe-apple-silicon-build
```

Keep the printed path for future terminals. This example isolates the manager. QE still uses its usual installation directory unless you choose [another prefix](#keep-a-candidate-inactive-or-use-another-volume). Continue at [Check the tools](#check-the-tools).

### Use a copied package

Copy the whole package directory. The local manifest contains the original Mac's absolute archive path. On the destination Mac, check the [prerequisites](#prerequisites), replace the example path and compare `SHA256SUMS` with a trusted copy before running the installer.

```sh
pkg="/absolute/path/to/copied-package"
(cd "$pkg" && shasum -a 256 -c SHA256SUMS)
```

If all three checks report `OK`, use the archive's new location and the verified digest. These commands create a fresh manager directory, leaving any existing manager selection alone.

```sh
preview=$(mktemp -d "$HOME/qe-preview.XXXXXXXX")
archive=$("${QE_PYTHON:-python3}" -c 'import pathlib, sys; print(pathlib.Path(sys.argv[1]).resolve().as_uri())' "$pkg/qe-manager.tar.gz")
digest=$(awk '$2 == "qe-manager.tar.gz" {print $1}' "$pkg/SHA256SUMS")
bash "$pkg/install.sh" --local-file --source-url "$archive" --source-sha256 "$digest" \
  --manager-prefix "$preview/manager" --bin-dir "$preview/bin"
export PATH="$preview/bin:$PATH"
command -v qe-apple-silicon-build
```

The manager supplies the tools to build QE. The compiler stack and pinned QE sources are separate requirements.

## Check the tools

```sh
qe-apple-silicon-build doctor --deep
```

Look for `PASS`. The check compiles a small temporary program and launches two MPI processes to exercise FFTW, BLAS and LAPACK. Plain `doctor` checks tools and library identities without running the compile test. Use `--work-dir /Volumes/Work` to check free space on another mounted volume. If a check fails, follow the local setup guide printed by `doctor` or see [troubleshooting](Troubleshooting.md).

## Build and qualify QE

The defaults below install QE under `~/.local/share/qe`. Successful activation switches the selected QE version there. If you want to preserve an existing selection or have fewer than four MPI slots, follow the [inactive build instructions](#keep-a-candidate-inactive-or-use-another-volume) instead.

**1. Fetch the sources while online.** The manager verifies the QE archive and the pinned Wannier90, MBD and DevXlib revisions. Retrying the command reuses verified cache entries.

```sh
qe-apple-silicon-build install --fetch-only
```

**2. Build on this Mac.** After the fetch passes, this command uses the local cache. Two build jobs control compilation. The separate core qualification uses actual MPI runs with 1, 2 and 4 ranks and three repeated SCF calculations.

```sh
qe-apple-silicon-build install --offline --profile core --jobs 2 --activate
```

**3. Check activation before testing.** Look for `ACTIVATED` in the final installation result. A successful build stage alone can leave an inactive candidate. If activation failed, the previous `current` selection may still be in use.

```sh
unset QE_BIN_PATH QE_PW_BIN
qe-apple-silicon-build smoke --ranks 2
```

A passing smoke test confirms the reference silicon SCF calculation for the displayed binary. Continue with the [silicon workflow](Workflow_Basics.md). See [compatibility](COMPATIBILITY.md) for the tested scope.

### Keep a candidate inactive or use another volume

Omit `--activate` to build and run the upstream seed calculation without switching suites. Two MPI slots are enough for this step. The following example keeps the cache, QE releases and run records in separate directories. Replace `/Volumes/Work` with a mounted, writable volume or a directory under your home folder. Choose a new run directory each time.

```sh
work="/Volumes/Work"
qe-apple-silicon-build doctor --deep --work-dir "$work"
export QE_CACHE_DIR="$work/qe-cache"
qe-apple-silicon-build install --fetch-only
qe-apple-silicon-build install --offline --profile core --jobs 2 \
  --install-prefix "$work/qe" \
  --out-dir "$work/qe-runs/build-001"
qe-apple-silicon-build status "$work/qe-runs/build-001"
```

The final receipt lists the candidate directory. Append `/bin` and use that exact path for `--qe-bin` in the [smoke test](#check-an-existing-suite). The [command reference](Command_Reference.md) explains later qualification and activation. A two-rank smoke test cannot authorize activation.

### Prepare for offline use

Use the same `--cache-dir` or `QE_CACHE_DIR` for fetching and building. You can transfer the entire verified cache to another Mac. Preserve hidden Git metadata, object files and executable permissions. Set `QE_CACHE_DIR` to its new location and verify it there with `qe-apple-silicon-build install --offline --fetch-only`.

An alternative is to supply `--archive` and `--external-dir` together with `--offline`. The external directory must contain Git repositories named `wannier90`, `mbd` and `devxlib` with the exact pinned commits. An archive alone is insufficient on an empty cache.

## Check an existing suite

Use the full path of the folder containing `pw.x` and its companion programs. Clear stale suite selectors in this terminal before changing the target.

```sh
unset QE_BIN_PATH QE_PW_BIN
suite="/absolute/path/to/qe-7.5/bin"
qe-apple-silicon-build smoke --qe-bin "$suite" --ranks 2
qe-apple-silicon-build check --qe-bin "$suite" --profile core
```

The second command needs all four MPI slots. These commands write fresh run records and leave your active selection unchanged.

## Files and recovery

| What to keep | Default location |
|---|---|
| Installed manager command and versions | `~/.local/bin/qe-apple-silicon-build` and `~/.local/share/qe-manager/releases/` |
| Manager installation attempts | `~/.local/share/qe-manager/attempts/` |
| Verified source cache | `~/Library/Caches/qe-apple-silicon-build/` |
| QE versions and active binaries | `~/.local/share/qe/releases/` and `~/.local/share/qe/current/bin/` |
| Build and numerical run records | `~/.local/state/qe/runs/` |

**Keep the manager and QE in separate directories.** Each owns its own `releases/` and `current` link. The local examples use `$preview/manager` and `$preview/bin` for the manager and its public command. Keep `--bin-dir` outside QE releases, including paths reached through `current` or another symbolic link. Choose a separate `--install-prefix` for QE. Never point it at a manager directory, an existing unversioned suite or a folder containing other work.

If a manager installation stops, run the same installer again with the same verified archive, `--manager-prefix` and `--bin-dir`. It checks stored files before reusing them. A modified release or unrelated command is preserved and reported as a conflict. For a failed QE activation, check the [recovery steps](Troubleshooting.md#a-build-passed-but-qe-is-unavailable) before retrying.

If the active `pw.x` is missing or changed, the manager can refuse to replace `current` even during rollback. Preserve the old prefix and [recover using an explicit suite or a fresh prefix](Troubleshooting.md#the-active-pwx-is-missing-or-changed).

Keep the whole run folder together. Inspect it with `qe-apple-silicon-build status /path/to/run`. Each explicit `--out-dir` must be new and outside the checkout and manager package. Use `update` to build a fresh QE candidate. Keep the prior release and its matching qualification folder if you may need [rollback](Command_Reference.md#activation-and-rollback).
