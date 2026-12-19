# Install Quantum ESPRESSO 7.5 on Apple Silicon

The [RC1 release](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1) contains a small command-line manager. The manager downloads the QE source, compiles it on your Mac and checks the new programs before selecting them for use.

| Your starting point | Next step |
|---|---|
| This is your first installation | Check the [prerequisites](#prerequisites), then use the [README quick start](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/README.md). |
| The manager installed but the build stopped | [Resume with the installed manager](#resume-with-the-installed-manager). |
| The quick start finished successfully | [Select QE in a new terminal](#select-qe-in-a-new-terminal) or [run the silicon example](Workflow_Basics.md). |

## Prerequisites

Use a native Apple Silicon terminal with internet access. Reserve at least **8 GiB** on the build volume and extra space for calculation records. The core checks need four available MPI slots even when compilation uses only two jobs.

Run these checks in Terminal. They leave your installed software unchanged.

```sh
uname -m
xcode-select -p
df -h "$HOME"
export QE_PYTHON="${QE_PYTHON:-python3}"
"$QE_PYTHON" -c 'import platform, sys; print(platform.machine(), sys.version)'
for tool in curl git cmake clang otool gfortran mpicc mpif90 mpirun
do
  command -v "$tool" || echo "Missing $tool"
done
```

Both the shell and the Python interpreter should report `arm64`. The manager uses the native tools already installed on your system. Install missing components separately and make sure their executable directories are on `PATH`.

- **Apple developer tools.** If `xcode-select -p` fails, run `xcode-select --install` and finish the installation dialog.
- **[Python](https://www.python.org/downloads/macos/) and [CMake](https://cmake.org/download/).** Use Python 3.12 or newer and CMake 3.20 or newer. Check `cmake --version`. To select an installed Python 3.13, for example, run `export QE_PYTHON="$(command -v python3.13)"` and repeat the Python check.
- **[GNU Fortran](https://gcc.gnu.org/fortran/) and [Open MPI](https://docs.open-mpi.org/en/main/installing-open-mpi/index.html).** Use `mpicc`, `mpif90` and `mpirun` from the same Open MPI installation. Check `mpif90 --showme:command` against your chosen GNU Fortran compiler. The launcher must support local MPI jobs.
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

For a first installation, run the [quick start](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/README.md) in this same terminal. Its shell settings are temporary. After a successful run, the installed manager and QE suite remain on disk.

## Resume with the installed manager

If the installer printed `Installed manager` or `RELEASE_EXISTS`, check the existing installation before downloading anything else. The following commands assume the default locations. Repeat the Python and OpenBLAS selections above if you opened a new terminal.

```sh
manager="$HOME/.local/bin/qe-apple-silicon-build"
readlink "$HOME/.local/share/qe-manager/current"
"$manager" help
```

The default RC1 manager link points to `releases/9a0060f021213d0e791ce4226767884573d8aca0067edf0aee0b8b4c903b7386`, the archive's SHA256 directory. If the link or command is missing, inspect the latest `result.json` under `~/.local/share/qe-manager/attempts/`. An existing archive alone does not confirm the command was linked. If the link selects a different release, check its own instructions.

### Build and qualify QE

Once the RC1 command works, **skip the installer download**. If the intended QE suite is already active, go to [select QE](#select-qe-in-a-new-terminal). Otherwise, clear any previous suite selection before the new build. Run the commands in order and stop at the first failure.

```sh
unset QE_BIN_PATH QE_PW_BIN
"$manager" doctor &&
  "$manager" install --profile core --jobs 2 --activate
```

`doctor` checks tool availability, architecture, developer tools, the library path and disk space. Compilation and numerical tests check whether those components work together. If you use another volume for builds, point `doctor --work-dir` at that volume.

RC1 defaults to the larger `workstation` profile. Specify `--profile core` for automatic activation. The manager first runs five build checks, including an upstream silicon calculation. Once these pass, `--activate` requests the 21 core checks before switching `current`. Keep both output directory names. A passing build alone leaves qualification unresolved.

To inspect a candidate before switching, omit `--activate`. Use its reported `bin` directory with `check --profile core --qe-bin ...`. For a custom location, supply `--install-prefix` for the QE releases and `--out-dir` for a new build directory outside the manager. The [command reference](Command_Reference.md) gives the activation arguments.

## Select QE in a new terminal

These settings select the default active suite in your current shell. Restore `QE_PYTHON` first if you use a different interpreter. Adding the two directories to `PATH` makes both the manager and `pw.x` available by name.

```sh
unset QE_PW_BIN
export QE_BIN_PATH="$HOME/.local/share/qe/current/bin"
export PATH="$HOME/.local/bin:$QE_BIN_PATH:$PATH"
command -v qe-apple-silicon-build
command -v pw.x
qe-apple-silicon-build smoke --qe-bin "$QE_BIN_PATH" --ranks 2
```

Check that the paths match the intended installation and that the smoke test reports `PASS`. Use the [silicon workflow](Workflow_Basics.md) for bands, spectra and phonons.

## Files and recovery

| Contents | Default location |
|---|---|
| Installed manager command | `~/.local/bin/qe-apple-silicon-build` |
| Manager releases and installer attempts | `~/.local/share/qe-manager/releases/` and `~/.local/share/qe-manager/attempts/` |
| QE releases and selected suite | `~/.local/share/qe/releases/` and `~/.local/share/qe/current/` |
| Build and calculation records | `~/.local/state/qe/runs/` |

Use `qe-apple-silicon-build status RUN_DIRECTORY` with a printed output directory. A build and its nested `qualification/` have separate reports. Inspect both if the new release was never selected. Preserve each full directory, including `campaign.json`, `summary.json`, `VALIDATION_REPORT.md` and the per-case inputs and logs. See [troubleshooting](Troubleshooting.md) for common failures.

A retry needs a fresh output directory. `update` creates another QE candidate. `rollback` rechecks the previous release and its matching qualification against the installed libraries and operating system. It cannot restore an older system library.

## Verify downloaded assets yourself

For a separate integrity check, download `install.sh`, `manager.json`, `qe-manager.tar.gz` and `SHA256SUMS` from the [same RC1 release](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1) into an empty folder. From that folder run `shasum -a 256 -c SHA256SUMS`. All three named files should report `OK`. The checksums rely on the release publisher.

### Install the manager from local files

If you already verified those files and have no installed manager, you can use the local archive instead of the quick start's download step. Run this in the folder containing all four files, then [build QE](#resume-with-the-installed-manager).

```sh
archive_url=$("${QE_PYTHON:-python3}" -c 'from pathlib import Path; print(Path("qe-manager.tar.gz").resolve().as_uri())')
bash install.sh --local-file --source-url "$archive_url" \
  --source-sha256 9a0060f021213d0e791ce4226767884573d8aca0067edf0aee0b8b4c903b7386
```

To change where the manager lives, add `--manager-prefix` and `--bin-dir` to the installer command. These options are separate from the QE installation prefix. A local manager archive covers the manager only. The RC1 build can still require network access to download QE and its external dependencies.
