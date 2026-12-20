# Command reference

For the standard installation, choose [Homebrew preview](../README.md#option-a-homebrew-preview) or [curl](../README.md#option-b-curl). For help with a command, use `"$manager" COMMAND --help` after [selecting the manager](INSTALL.md#resume-with-the-installed-manager). From a checkout use `bin/qe-apple-silicon-build COMMAND --help`.

## Inspect a build before activation

The following steps keep a new core build inactive until you explicitly select it. Use one terminal. Set `manager` for your installation above. The Homebrew wrapper selects OpenBLAS automatically. With curl, [export your library path](INSTALL.md#find-your-openblas-library) first.

```sh
unset QE_BIN_PATH QE_PW_BIN
prefix="$HOME/.local/share/qe"
"$manager" doctor &&
  "$manager" install --profile core --install-prefix "$prefix" --jobs 2
```

After a successful build, replace `RELEASE_NAME` with the directory name printed after `Candidate retained inactive`. This is the directory containing `release.json`. Use a fresh directory for the checks.

```sh
release="$prefix/releases/RELEASE_NAME"
runs=$(mktemp -d "$HOME/qe-check.XXXXXXXX") &&
  "$manager" check --profile core --qe-bin "$release/bin" --out-dir "$runs/core" &&
  "$manager" status "$runs/core"
```

Review the report and confirm `"complete": true`. If you want to switch to this release, use the matching qualification report and then run a two-rank silicon test.

```sh
"$manager" activate --install-prefix "$prefix" --release "$release" \
  --qualification "$runs/core/summary.json" &&
  "$manager" smoke --qe-bin "$prefix/current/bin" --ranks 2 --out-dir "$runs/smoke"
```

## Other commands

`update` makes a new inactive release using the same build path. `rollback` takes the same explicit arguments as `activate` and rechecks the target's dependencies and qualification. A core report cannot activate a workstation release.

`workflow`, `compare`, `convergence`, `physical`, `examples`, `davidson` and `upstream` expose the numerical studies. Inspect their help for exact required references and arguments. They do not certify arbitrary user inputs.

The runtime wrapper uses `QE_BIN_PATH`, `QE_RANKS`, `QE_BINDING`, `QE_MPI_LAUNCHER`, `QE_TIMEOUT` and `QE_RUNS_DIR`. It fixes numerical-library thread counts to one and never retries or substitutes serial execution. `QE_CPUSET` is unsupported and rejected. Wrapper PASS covers execution and observed ranks only.
