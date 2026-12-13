# A first silicon calculation

These commands use the [RC2 manager](INSTALL.md) and a QE 7.5 suite. Run them in the same terminal. If you chose a different installation directory, substitute its exact `bin` path below. You can also test an inactive candidate this way.

## 1. Identify the suite and run a smoke test

```sh
unset QE_PW_BIN
export QE_BIN_PATH="$HOME/.local/share/qe/current/bin"
runs=$(mktemp -d "$HOME/qe-silicon.XXXXXXXX")
echo "$runs"
qe-apple-silicon-build smoke --qe-bin "$QE_BIN_PATH" --ranks 2 --out-dir "$runs/smoke"
qe-apple-silicon-build status "$runs/smoke"
```

Look for the resolved `pw.x` path, a passing silicon self-consistent field (SCF) calculation and `"complete": true`. A failed command leaves its evidence in place. Use [troubleshooting](Troubleshooting.md) before trying again in a new folder.

## 2. Produce fresh bands, spectra, charge and phonons

```sh
qe-apple-silicon-build workflow --engine manual --qe-bin "$QE_BIN_PATH" \
  --ranks 2 --out-dir "$runs/manual"
qe-apple-silicon-build status "$runs/manual"
```

Here `manual` means the manager calls QE directly. The manager chooses the inputs and handles the order of calculations.

1. SCF determines a charge density. The bands calculation then samples a 201-point path. The manager saves the XML eigenvalues before another calculation can overwrite them.
2. A separate non-self-consistent (NSCF) calculation uses a uniform 12×12×12 mesh and 36 bands. It supplies the data for the density of states (DOS), projected DOS and charge analysis. A band path would sample the wrong distribution of points for the DOS.
3. A separate fixed-occupation SCF feeds the phonon calculations. The workflow checks six modes for the two-atom cell, force constants and the reconstructed Γ frequencies.

The complete run includes `dataset.json`, `data/`, `cases/` and `work/`. Keep them together. Open `VALIDATION_REPORT.md` for the case list and `summary.json` for measured values and tolerances.

### Read the band and projected DOS checks

- **Bands.** The manager reads all eight eigenvalues at each of 201 k points from `data/silicon.bands.xml`. It checks the rounded `bands.x` plotting table against the XML. Levels 4 and 5 give the sampled indirect gap and the smallest direct gap. Other k points may contain extrema.
- **Projected DOS (PDOS).** The manager checks the s and p projections for both atoms and their sums at each energy. It also integrates the total and projected columns of `silicon.pdos_tot` up to 6.213 eV. With this fixture's 0.02 Ry broadening, the reference areas are 7.9870 and 7.9161 electrons per cell respectively, each within 0.020. Atomic projections can capture less than the full spectral weight. These values apply to this silicon test only.

## 3. Compare with PWTK if available

PWTK is optional. You need a local PWTK script and compatible Tcl interpreter. From the checkout, `bash scripts/setup/fetch_pwtk.sh --destination "$runs/pwtk-source"` requests the pinned PWTK 3.2 archive and prints its extracted directory on success. Confirm the actual paths of `pwtk` and `tclsh` before replacing the examples below.

```sh
pwtk_script="/absolute/path/to/pwtk-3.2/pwtk"
tcl_shell="/absolute/path/to/tclsh8.6"
qe-apple-silicon-build workflow --engine pwtk --qe-bin "$QE_BIN_PATH" \
  --pwtk "$pwtk_script" --tclsh "$tcl_shell" --ranks 2 --out-dir "$runs/pwtk"
qe-apple-silicon-build status "$runs/pwtk"
```

PWTK drives the first six stages through projected DOS. Both workflows use the same direct QE steps for the remaining charge and phonon checks. Keep the same QE suite and MPI ranks for both runs. After both runs are complete, compare their **run folders**.

```sh
qe-apple-silicon-build compare --manual "$runs/manual" --pwtk "$runs/pwtk" \
  --out-dir "$runs/comparison"
qe-apple-silicon-build status "$runs/comparison"
```

The comparison requires two distinct runs with the correct engines, matching settings and intact evidence. For each of the first six stages it checks executable hashes and requested and observed MPI ranks. It compares **all 1,608 XML energies**, both path gaps and the DOS and PDOS tables on matching grids without fitting a scale factor. Copied tables lack the run records needed for these checks. Because both engines use the same QE programs, agreement checks the workflow itself.

## 4. Explore convergence separately

This longer calculation asks whether a candidate cutoff and mesh meet specific error budgets for the energy per atom and sampled gap. It creates 20 sets of SCF, bands and postprocessing outputs. Allow extra disk space.

```sh
qe-apple-silicon-build convergence --qe-bin "$QE_BIN_PATH" --ranks 2 \
  --candidate 50,400,12 --energy-target-mev-atom 1 --gap-target-mev 1 \
  --out-dir "$runs/convergence"
```

The three settings are wavefunction cutoff in Ry, charge-density cutoff in Ry and the mesh size along each direction. The joint reference uses 80/800 Ry and a 16×16×16 mesh. Inspect `convergence-contract.json` and `convergence-results.json`. Choose new budgets and convergence studies for other materials and observables.
