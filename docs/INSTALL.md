# Install Quantum ESPRESSO 7.5 on Apple Silicon

**Choose one installation method.** Both options install the same [RC1 manager](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1). This is the program that builds Quantum ESPRESSO (QE) 7.5 on your Mac and checks it using silicon. Homebrew can also install the tools needed to build QE. The curl option uses tools already on your Mac.

| Your starting point | Next step |
|---|---|
| I need the tools to build QE | [Option A. Homebrew preview](#homebrew-preview) |
| The tools are already installed on my Mac | [Option B. curl](#curl-with-existing-tools) |
| The manager installed but the build stopped | [Resume with the installed manager](#resume-with-the-installed-manager) |
| QE is already installed and active | [Use QE in a new terminal](#select-qe-in-a-new-terminal) or [run the silicon example](Workflow_Basics.md) |

## Prerequisites

Both options need an Apple Silicon Mac, an internet connection and Apple’s Command Line Tools. Keep at least **8 GiB free** after installing the build tools, plus space for your own calculations.

**New to Terminal?** Press Command + Space, type `Terminal` and press Return. Paste the three lines below and press Return. They check your Mac without changing it.

```sh
uname -m
xcode-select -p
df -h "$HOME"
```

Look for `arm64` on the first line. The second command should print a folder path. If it fails, run `xcode-select --install` and finish the installation dialog. The last command shows free space in the `Avail` column.

The checks run up to four processes at once using MPI, the software that lets them work together. Allow four local MPI slots even when compilation uses only two jobs. This matters on machines with limits set by a lab or a job scheduler.

## Homebrew preview

**Option A.** [Homebrew](https://brew.sh/) installs software on macOS. This project’s [Homebrew package](https://github.com/shahpoll/homebrew-qe) supplies the RC1 manager, Python 3.13, CMake, GCC with GNU Fortran, Open MPI, OpenBLAS and FFTW. Homebrew may upgrade shared tools. Preview any planned package changes before installing.

```sh
brew install --dry-run shahpoll/qe/qe-apple-silicon-build
```

For a first installation, use the [Homebrew block in the README](../README.md#option-a-homebrew-preview). The first command installs the manager and dependencies. The remaining commands check the tools, compile QE and test the selected suite. If you already ran `brew install`, [continue with the Homebrew manager](#homebrew-manager).

The wrapper uses Homebrew’s Python and libraries by default. It honours existing `QE_PYTHON`, `QE_BLAS_LIBRARY` and `FFTW3_PATH` settings. [Check for overrides](Troubleshooting.md#check-tools-and-libraries) if it finds an unexpected version. Upgrading the formula updates the manager. Rebuild and check QE if its linked libraries change.

## curl with existing tools

**Option B.** Use `curl`, the download tool included with macOS, if your compilers and libraries are already installed. The curl installer leaves those tools in place. Check the native executables in the terminal you will use for the build.

```sh
export QE_PYTHON="${QE_PYTHON:-python3}"
"$QE_PYTHON" -c 'import platform, sys; print(platform.machine(), sys.version)'
for tool in curl git cmake clang otool gfortran mpicc mpif90 mpirun
do
  command -v "$tool" || echo "Missing $tool"
done
```

Python should also report `arm64`. Install missing components separately and make sure the executable directories are on `PATH`.

- **[Python](https://www.python.org/downloads/macos/) and [CMake](https://cmake.org/download/).** Use Python 3.12 or newer and CMake 3.20 or newer. Check `cmake --version`. To select an installed Python 3.13, for example, run `export QE_PYTHON="$(command -v python3.13)"` and repeat the Python check.
- **[GNU Fortran](https://gcc.gnu.org/fortran/) and [Open MPI](https://docs.open-mpi.org/en/main/installing-open-mpi/index.html).** Use `mpicc`, `mpif90` and `mpirun` from the same Open MPI installation. Check `mpif90 --showme:command` against your chosen GNU Fortran compiler. The launcher must support local MPI jobs.
- **FFTW.** The default build uses double-precision FFTW 3. If CMake cannot find it, set `FFTW3_PATH` to the installation prefix containing `lib/libfftw3.dylib` and `include/fftw3.h`. RC1 does not check FFTW during `doctor`.
- **[OpenBLAS](https://github.com/OpenMathLib/OpenBLAS).** Use a native dynamic library with BLAS and LAPACK. The next step finds the file that RC1 needs.

### Find your OpenBLAS library

If you already set `QE_BLAS_LIBRARY`, keep it. Otherwise, the following command lists common locations without invoking a package manager.

```sh
printf 'Current setting  %s\n' "${QE_BLAS_LIBRARY:-unset}"
for lib in /opt/homebrew/opt/openblas/lib/libopenblas.dylib \
           /opt/local/lib/libopenblas.dylib /usr/local/lib/libopenblas.dylib \
           "$HOME/.local/lib/libopenblas.dylib"
do
  if [ -f "$lib" ]
  then
    printf '%s\n' "$lib"
  fi
done
```

If your library lives elsewhere, search its installation directory with `find /path/to/prefix -name 'libopenblas*.dylib'`. If you find no copy, install OpenBLAS before continuing. Set the variable to the **absolute file path** you found. The example preserves a nonempty setting and otherwise selects the first path. Substitute your actual library if it is elsewhere.

```sh
export QE_BLAS_LIBRARY="${QE_BLAS_LIBRARY:-/opt/homebrew/opt/openblas/lib/libopenblas.dylib}"
lipo -archs "$QE_BLAS_LIBRARY"
```

Confirm that `arm64` appears in the output. RC1 reads the exported variable for both `doctor` and `install`. Passing `--blas-library` to a single command applies only to that command.

For a first installation, run the [curl block in the README](../README.md#option-b-curl) in this same terminal. Its shell settings are temporary. After a successful run, the installed manager and QE suite remain on disk.

## Resume with the installed manager

Use the option you chose for installation. The location of the manager depends on that choice. Run **one** block below, then keep that Terminal window open for the next step.

### Homebrew manager

```sh
manager="$(brew --prefix)/opt/qe-apple-silicon-build/bin/qe-apple-silicon-build"
"$manager" help
```

If help lists `doctor` and `install`, continue to [build and qualify QE](#build-and-qualify-qe) or [select an active suite](#select-qe-in-a-new-terminal). The Homebrew wrapper supplies the library paths.

### curl manager

If the installer printed `Installed manager` or `RELEASE_EXISTS`, check the existing installation before downloading anything else. Repeat the [Python and OpenBLAS setup](#curl-with-existing-tools) in a new terminal. The following commands assume the default locations.

```sh
manager="$HOME/.local/bin/qe-apple-silicon-build"
readlink "$HOME/.local/share/qe-manager/current"
"$manager" help
```

The default RC1 manager link points to `releases/9a0060f021213d0e791ce4226767884573d8aca0067edf0aee0b8b4c903b7386`, the archive's SHA256 directory. If the link or command is missing, inspect the latest `result.json` under `~/.local/share/qe-manager/attempts/`. An existing archive alone does not confirm the command was linked. If the link selects a different release, check its own instructions.

### Build and qualify QE

After choosing a manager above, skip this step if the intended QE suite is [already active](#select-qe-in-a-new-terminal). Otherwise run this block to start a fresh build and check it. The commands stop at the first failure.

```sh
unset QE_BIN_PATH QE_PW_BIN
"$manager" doctor &&
  "$manager" install --profile core --jobs 2 --activate &&
  "$manager" smoke --qe-bin "$HOME/.local/share/qe/current/bin" --ranks 2
```

`doctor` checks tool availability, architecture, developer tools, the library path and disk space. Compilation and numerical tests check whether those components work together. If you use another volume for builds, point `doctor --work-dir` at that volume.

RC1 defaults to the larger `workstation` profile. Specify `--profile core` for automatic activation. The manager first runs five build checks, including an upstream silicon calculation. Once these pass, `--activate` requests the 21 core checks before switching `current`. The final two-rank silicon test checks the selected suite. Keep the printed output directories for the build and the test.

To inspect a candidate before switching, omit `--activate`. Use its reported `bin` directory with `check --profile core --qe-bin ...`. For a custom location, supply `--install-prefix` for the QE releases and `--out-dir` for a new build directory outside the manager. The [command reference](Command_Reference.md) gives the activation arguments.

## Select QE in a new terminal

Set `manager` using the [Homebrew](#homebrew-manager) or [curl](#curl-manager) block above in this terminal. The commands below put that manager and the active suite first on `PATH` for this session. A custom QE installation needs its own suite path.

```sh
unset QE_PW_BIN
export QE_BIN_PATH="$HOME/.local/share/qe/current/bin"
if [ -x "$manager" ] && [ -x "$QE_BIN_PATH/pw.x" ]; then
  export PATH="$(dirname "$manager"):$QE_BIN_PATH:$PATH"
  command -v qe-apple-silicon-build
  command -v pw.x
  "$manager" smoke --qe-bin "$QE_BIN_PATH" --ranks 2
else
  echo "Check the manager path and the selected QE suite."
fi
```

Check that both paths match the intended installation and that the smoke test reports `PASS`. Use the [silicon workflow](Workflow_Basics.md) for bands, spectra and phonons.

## Files and recovery

| Contents | Default location |
|---|---|
| Homebrew manager command | `$(brew --prefix)/opt/qe-apple-silicon-build/bin/qe-apple-silicon-build` |
| curl manager command | `~/.local/bin/qe-apple-silicon-build` |
| curl manager releases and installer attempts | `~/.local/share/qe-manager/releases/` and `~/.local/share/qe-manager/attempts/` |
| QE releases and selected suite | `~/.local/share/qe/releases/` and `~/.local/share/qe/current/` |
| Build and calculation records | `~/.local/state/qe/runs/` |

Both routes share the default QE releases, active suite and run records. Removing the Homebrew manager leaves those directories in place. Removing libraries that QE uses can break an existing build.

Use `"$manager" status RUN_DIRECTORY` with a printed output directory. A build and its nested `qualification/` have separate reports. Inspect both if the new release was never selected. Preserve each full directory, including `campaign.json`, `summary.json`, `VALIDATION_REPORT.md` and the per-case inputs and logs. See [troubleshooting](Troubleshooting.md) for common failures.

A retry needs a fresh output directory. `update` creates another QE candidate. `rollback` rechecks the previous release and its matching qualification against the installed libraries and operating system. It cannot restore an older system library.

## Verify downloaded assets yourself

The [Homebrew formula](https://github.com/shahpoll/homebrew-qe/blob/main/Formula/qe-apple-silicon-build.rb) pins the SHA256 of the same RC1 manager archive. For a separate check of the curl release, download `install.sh`, `manager.json`, `qe-manager.tar.gz` and `SHA256SUMS` from the [same RC1 release](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1) into an empty folder. From that folder run `shasum -a 256 -c SHA256SUMS`. All three named files should report `OK`. The checksums rely on the release publisher.

### Install the manager from local files

If you already verified those files and have no installed manager, you can use the local archive instead of the quick start's download step. Run this in the folder containing all four files, then [build QE](#resume-with-the-installed-manager).

```sh
archive_url=$("${QE_PYTHON:-python3}" -c 'from pathlib import Path; print(Path("qe-manager.tar.gz").resolve().as_uri())')
bash install.sh --local-file --source-url "$archive_url" \
  --source-sha256 9a0060f021213d0e791ce4226767884573d8aca0067edf0aee0b8b4c903b7386
```

To change where the manager lives, add `--manager-prefix` and `--bin-dir` to the installer command. These options are separate from the QE installation prefix. A local manager archive covers the manager only. The RC1 build can still require network access to download QE and its external dependencies.
