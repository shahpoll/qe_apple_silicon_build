# Run a silicon calculation with RC1

For a quick look at the results, open the [archived validation figures and tables](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/validation/README.md). Viewing those figures or redrawing them from saved values requires no QE calculation.

The commands below run **new electronic-structure calculations** on your Mac. They use the [RC1 manager and selected QE 7.5 suite](INSTALL.md#select-qe-in-a-new-terminal). The smoke test runs a single silicon calculation. The full example starts from a fresh charge density and computes bands, spectra and phonons.

## 1. Select the suite and start a fresh run

Use **only the block that matches your installation**. It tells Terminal where to find the manager and the plotting scripts. The silicon calculation is the same for either option. Keep this window open for the remaining steps.

**Option A. Installed with Homebrew**

```sh
prefix="$(brew --prefix)/opt/qe-apple-silicon-build"
manager="$prefix/bin/qe-apple-silicon-build"
plots="$prefix/libexec/cases/common/scripts"
```

**Option B. Installed with curl**

```sh
manager="$HOME/.local/bin/qe-apple-silicon-build"
plots="$HOME/.local/share/qe-manager/current/cases/common/scripts"
```

**Continue here after either option.** Restore any custom `QE_PYTHON` setting you used. If you installed QE in a different location, adjust `suite` below. Confirm that `"$manager" help` lists `smoke` and `workflow`, then prepare a new run directory.

```sh
unset QE_PW_BIN QE_BIN_PATH
suite="$HOME/.local/share/qe/current/bin"
runs=$(mktemp -d "$HOME/qe-silicon.XXXXXXXX")
printf 'Run directory  %s\n' "$runs"
```

Keep the printed path. Each calculation creates a new subdirectory there. Stop if creating the parent directory failed. To test an inactive candidate, set `suite` to that candidate's exact `bin` directory before continuing.

```sh
"$manager" smoke --qe-bin "$suite" --ranks 2 --out-dir "$runs/smoke"
"$manager" status "$runs/smoke"
```

Look for `PASS` and `"complete": true`. The manager checks the observed MPI rank count, electron count, total energy and Fermi energy against the silicon reference. Open `smoke/summary.json` for the measured values and tolerances. If a command fails, [inspect its record](#inspect-a-failed-run) before continuing.

## 2. Calculate bands, spectra and phonons

```sh
"$manager" workflow --engine manual --qe-bin "$suite" \
  --ranks 2 --out-dir "$runs/manual"
"$manager" status "$runs/manual"
```

Here `manual` means the manager calls QE directly. The example runs 12 stages. The electronic and phonon solvers use the two requested MPI ranks. The postprocessors use one managed rank each.

| Calculation | What to inspect in `manual/` |
|---|---|
| Self-consistent field (SCF) on an 8 × 8 × 8 grid | `cases/pw_scf/` records the starting electronic density calculation. |
| Bands along a high-symmetry path | `data/silicon.bands.dat.gnu` contains the energies along that path. |
| A uniform 12 × 12 × 12 non-self-consistent calculation with 36 bands | `data/silicon.dos` and `data/silicon.pdos_tot` give the total and projected densities of states. |
| Charge density | `data/silicon_rho.cube` is the exported grid. The integrated charge check targets eight electrons per cell. |
| Separate fixed-occupation SCF, phonons and force constants | `cases/ph_gamma/`, `cases/ph_grid/`, `cases/q2r_ifc/` and `cases/matdyn_gamma/` record the vibrational calculations. |

The band path samples selected directions. The density of states counts states across the Brillouin zone, so the workflow uses a uniform grid for the spectra. The SCF and DOS Fermi energies use different sampling and have separate references. A band gap read from the path can miss extrema elsewhere in the Brillouin zone.

### Plot your completed run

The optional plotting scripts read the verified dataset under `manual/data/` and write images under `manual/plots/`. The commands use the `plots` path from step 1. Choose a Python interpreter with NumPy and Matplotlib. Set `PLOT_PYTHON` if that interpreter differs from `python3`. Both installation methods can run the numerical checks without these packages.

```sh
plot_python="${PLOT_PYTHON:-python3}"
"$plot_python" "$plots/plot_si_bands.py" --base "$runs/manual"
"$plot_python" "$plots/plot_si_dos.py" --base "$runs/manual"
"$plot_python" "$plots/plot_si_pdos.py" --base "$runs/manual"
```

Always pass the completed run directory as `--base`. Check plot titles for directory names before sharing. For the separate, archived convergence and force results, use the [validation examples](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/validation/README.md).

## 3. Compare an optional PWTK run

If you have PWTK and a compatible Tcl interpreter, replace the two example paths below. Use the same QE suite and rank count as in step 2. The PWTK script drives the first six stages through projected DOS. The remaining stages use direct QE calls.

```sh
pwtk="/path/to/pwtk-3.2/pwtk"
tcl="/path/to/tclsh8.6"
"$manager" workflow --engine pwtk --qe-bin "$suite" --ranks 2 \
  --pwtk "$pwtk" --tclsh "$tcl" --out-dir "$runs/pwtk"
"$manager" status "$runs/pwtk"
```

Once both runs pass, compare their two distinct output directories.

```sh
"$manager" compare --manual "$runs/manual" --pwtk "$runs/pwtk" \
  --out-dir "$runs/comparison"
"$manager" status "$runs/comparison"
```

RC1 checks the dataset hashes and recorded settings, then compares the exported band, DOS and projected DOS tables. Check the engine labels in each `dataset.json` and inspect the launch records to confirm that the two runs used the intended executables. Agreement tests consistency between workflows that share the same underlying QE programs.

## 4. Test numerical sensitivity

These optional commands each start a separate study and require additional time and storage. Run either one after the smoke test.

**Force and pressure.** Compare the force on a displaced silicon atom with central differences of the total energy at steps of 0.002 and 0.001 bohr. A second check compares the pressure with energy differences under isotropic strain. Inspect `physical/physical-contract.json` and `physical/summary.json`.

```sh
"$manager" physical --qe-bin "$suite" --ranks 2 --out-dir "$runs/physical"
"$manager" status "$runs/physical"
```

**Convergence.** Compare 50 Ry for wavefunctions, 400 Ry for the density and a 12 × 12 × 12 mesh with a reference at 80 Ry, 800 Ry and 16 × 16 × 16. The full study includes 20 sets of SCF, bands and postprocessing calculations. Its limits are 1 meV per atom in total energy and 1 meV in the sampled gap.

```sh
"$manager" convergence --qe-bin "$suite" --ranks 2 \
  --candidate 50,400,12 --energy-target-mev-atom 1 --gap-target-mev 1 \
  --out-dir "$runs/convergence"
"$manager" status "$runs/convergence"
```

Read `convergence-contract.json` for settings and `convergence-results.json` for measurements. RC1 derives the sampled gap from the exported band table. Its printed precision can hide small differences. Choose convergence tests and tolerances for the material and observable you intend to study.

## Inspect a failed run

Read the first failed case in `VALIDATION_REPORT.md`. Check its `cases/<case>/attempt-001/` directory for `failure.json`, the input and the standard output and error logs. Later cases may be blocked because that step failed. See [troubleshooting](Troubleshooting.md) for the next check.

Keep the entire run directory, including the `work/` directory and case records. A new attempt needs a fresh output directory. To review an existing run later, use `status` with its full path. This reads the saved evidence without launching QE.
