# Quantum ESPRESSO 7.5 on Apple Silicon

Install Quantum ESPRESSO (QE) on your Mac and check the installation with a small calculation on crystalline silicon.

[First install](#first-install) · [Resume an installation](docs/INSTALL.md#resume-with-the-installed-manager) · [Silicon results](#silicon-results) · [Validation limits](docs/VALIDATION.md)

## First install

**Choose one option.** Homebrew and curl both install QE 7.5 from the same source and run the same silicon test. The difference is who sets up the tools needed to build QE.

- **[Option A. Homebrew preview](#option-a-homebrew-preview)** lets Homebrew install the tools for you. Start here if you’re setting up your Mac for the first time.
- **[Option B. curl](#option-b-curl)** uses the tools you already have. Choose this if you or your lab have set up the compilers and numerical libraries.

[Check your Mac](docs/INSTALL.md#prerequisites) for Apple’s Command Line Tools and at least 8 GiB of free space for the build. Connect to the internet, open **Terminal**, paste the entire block for your option and press Return.

### Option A. Homebrew preview

[Install Homebrew](https://brew.sh/) if you don’t have it yet. If other projects rely on Homebrew, [preview any upgrades](docs/INSTALL.md#homebrew-preview) first.

The [Homebrew package](https://github.com/shahpoll/homebrew-qe) [passed the silicon test](https://github.com/shahpoll/qe_apple_silicon_build/blob/main/docs/Homebrew_Tap.md#what-we-tested) on an M4 Mac mini with an existing QE build. A fresh build with the latest Homebrew packages still needs verification.

```sh
(
  set -e
  brew install shahpoll/qe/qe-apple-silicon-build
  unset QE_BIN_PATH QE_PW_BIN
  manager="$(brew --prefix)/opt/qe-apple-silicon-build/bin/qe-apple-silicon-build"
  "$manager" doctor
  "$manager" install --profile core --jobs 2 --activate
  "$manager" smoke --qe-bin "$HOME/.local/share/qe/current/bin" --ranks 2
)
```

**Finished with Option A?** [Check the result](#check-the-result). Skip Option B.

### Option B. curl

The `curl` command downloads the [installer](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1). You can use this option without Homebrew. [Check your existing tools](docs/INSTALL.md#curl-with-existing-tools) and [locate OpenBLAS](docs/INSTALL.md#find-your-openblas-library) before you start.

```sh
(
  set -e
  unset QE_BIN_PATH QE_PW_BIN
  export QE_PYTHON="${QE_PYTHON:-python3}"
  export QE_BLAS_LIBRARY="${QE_BLAS_LIBRARY:-/opt/homebrew/opt/openblas/lib/libopenblas.dylib}"
  installer=$(mktemp "${TMPDIR:-/tmp}/qe-install.XXXXXXXX")
  curl -fsSL --proto '=https' --proto-redir '=https' -o "$installer" \
    https://github.com/shahpoll/qe_apple_silicon_build/releases/download/v2.0.0-rc.1/install.sh
  sha256=8b9131ac64b352a656b3353e2bcf68c61def2e67d42fa1c611224c6db618b6b4
  printf '%s  %s\n' "$sha256" "$installer" | shasum -a 256 -c -
  bash "$installer"
  manager="$HOME/.local/bin/qe-apple-silicon-build"
  "$manager" doctor
  "$manager" install --profile core --jobs 2 --activate
  "$manager" smoke --qe-bin "$HOME/.local/share/qe/current/bin" --ranks 2
)
```

### Check the result

After either option, look for `PASS` and a results folder at the end of the Terminal output. The test runs `pw.x`, the QE program used to calculate the electronic structure of silicon. Both methods select `~/.local/share/qe/current/bin/pw.x`.

[Calculate silicon bands and phonons](docs/Workflow_Basics.md) · [Use QE in a new terminal](docs/INSTALL.md#select-qe-in-a-new-terminal)

If the installation stops, [check the error](docs/Troubleshooting.md) and [resume with the same option](docs/INSTALL.md#resume-with-the-installed-manager).

## Silicon results

How do you tell whether a new build gives the right answer? One check compares the force on a displaced atom with the slope of its total energy. Another asks whether repeating the same calculation through a different workflow changes any of the 1,608 band energies.

These are **saved QE 7.5 calculations on one Apple M4 Mac mini**. The band study used a larger Davidson workspace after an earlier solve reported an unconverged eigenvalue. The [study settings](validation/README.md) explain how this differs from the RC1 quick start.

### Band structure and orbital character

Silicon has a **0.572 eV indirect gap along the sampled path** in this calculation. The valence maximum lies at Γ. The lowest conduction state sampled here is 85% of the way from Γ to X. The orange markers show both extrema.

![Eight calculated bands along the silicon symmetry path, with a shared energy axis for the total density of states and silicon s and p orbital projections.](validation/figures/silicon.png)

The bands follow 201 points along a symmetry path. The density of states uses a separate uniform mesh. [How the spectra were calculated](validation/silicon.md)

### Convergence of the energy and the gap

Changing the cutoffs and mesh from 50/400 Ry and 12³ to 80/800 Ry and 16³ shifts the energy by **0.3713 meV/atom** and the sampled gap by **0.0428 meV** in magnitude. The gap reaches the chosen tolerance on a coarser mesh than the total energy.

![Six panels show energy and path gap differences as the two cutoffs and the sampling mesh are varied. Insets resolve the finer meshes.](validation/figures/convergence.png)

[Inspect the 20 calculation settings and the reference checks](validation/convergence.md)

### Does the energy slope reproduce the force?

Displacing one silicon atom gives a nonzero restoring force. At two step sizes, the central differences agree with the calculated force to within **0.0000024 Ry/bohr**. A separate change of volume checks the scalar pressure.

![Energy changes under a small displacement and an isotropic expansion. The lower panels compare numerical derivatives with the reported force and pressure.](validation/figures/forces.png)

[Check the derivatives and the effect of printed precision](validation/forces.md)

### Manual and scripted calculations

An older comparison found different densities of states. The archived projection logs show that the two calculations sampled different sets of k points. In the matched calculations, manual commands and the PWscf ToolKit (PWTK) reproduce the same DOS at all **1,751 energy points**. The lower panels show the difference without fitted rescaling.

![Archived silicon spectra disagree. Matched QE 7.5 spectra overlap and their pointwise residual vanishes at the saved precision.](validation/figures/comparison.png)

[Inspect the discrepancy and repeat the comparisons](validation/workflows.md)

### What was tested on the M4?

Two isolated source builds on the same Mac each passed 21 core checks. The self-consistent calculation returned **−22.83927198 Ry/cell** at 1, 2 and 4 MPI ranks in each installation. Those runs test reproducibility. They do not measure parallel speedup.

[Recreate the four figures](validation/README.md#replay-the-study) · [See the numerical limits](docs/VALIDATION.md) · [Inspect the MPI results](validation/data/ranks.tsv)

## Project scope

Shahriar Pollob developed this installation manager and the validation workflows for Apple Silicon. The [Quantum ESPRESSO project](https://www.quantum-espresso.org/) provides the electronic structure software. This community project is independent of its developers.

[Command reference](docs/Command_Reference.md) · [Documentation](docs/README.md) · [Contributing](CONTRIBUTING.md) · [Citation](CITATION.cff) · [MIT license for the tooling](LICENSE) · [Upstream fixture license](fixtures/upstream-qe75/pw_scf/UPSTREAM_LICENSE)
