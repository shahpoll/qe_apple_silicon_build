# Do the silicon energies predict the force and pressure?

Moving the second silicon atom a little farther along $x$ raises the energy. Expanding the cell lowers it. Both signs agree with Quantum ESPRESSO's reported force of **−0.02880237 Ry/bohr** and pressure of **+21.62 kbar**. How closely do the slopes agree?

![Changes in the silicon cell energy follow the local force and pressure slopes. At two step sizes the force residuals overlap zero within print rounding. The pressure residuals are small and positive.](figures/forces.png)

The points above show changes from the central energy of −22.83832239 Ry per two-atom cell. Each black line uses the derivative reported by QE at that geometry, with no fitted parameters. The lower plots magnify the difference between a central finite difference (FD) and the corresponding QE value.

## Two checks from nine calculations

[The data](data/forces.csv) contain a common central calculation and four pairs of opposite perturbations. The [calculation driver](../scripts/physical_checks.py) counts nine self-consistent calculations and two derivative checks. Each check compares both steps with QE and with each other.

| Quantity | Step magnitude | Finite difference | Difference from QE |
|---|---:|---:|---:|
| Force on atom 2, Ry/bohr | 0.002 bohr | −0.02880250 | −0.00000013 |
| Force on atom 2, Ry/bohr | 0.001 bohr | −0.02880000 | +0.00000237 |
| Pressure, kbar | 0.10% strain | 21.6371 | +0.0171 |
| Pressure, kbar | 0.05% strain | 21.6326 | +0.0126 |

**Force.** In the two-atom primitive cell, the second atom starts 0.01 lattice constants from its ideal position in the positive $x$ direction. This gives a measurable restoring force. With the cell fixed, displace it a further $+h$ and $-h$ along $x$.

$$
F_x^{\mathrm{FD}}=-\frac{E(+h)-E(-h)}{2h}.
$$

**Pressure.** Hold the fractional coordinates fixed and scale the lattice constant $a=10.26$ bohr by $1\pm s$. Use the exact volume difference with $V_0=a^3/4$.

$$
P^{\mathrm{FD}}=-\frac{E(+s)-E(-s)}{V_0[(1+s)^3-(1-s)^3]}.
$$

The conversion is 147105.078482 kbar per Ry/bohr³. The isotropic change probes the scalar pressure. Shear and individual stress components remain untested.

## What the precision allows

The whiskers bound the effect of rounding the two printed energies and the central QE value. Each energy has eight decimal places in Ry. The largest rounding contribution to the force difference is therefore $10^{-8}/(2h)$ Ry/bohr plus half the last printed force digit. Halving the step doubles the energy contribution. For pressure, use the volume difference instead and add 0.005 kbar for the printed pressure.

Both force discrepancies fit within those bounds. Both pressure discrepancies exceed the rounding contribution, yet each is below 0.018 kbar. The prescribed tolerances were $10^{-5}$ Ry/bohr and 1 kbar. The whiskers describe printing precision alone. Agreement here tests internal consistency for these settings and says little about basis convergence or experiment.

## Reproduce the comparison

The nine QE 7.5 calculations used two MPI ranks, the [Si PBE pseudopotential](../cases/common/pp/Si.pbe-n-rrkjus_psl.1.0.0.UPF), 80 and 800 Ry wavefunction and density cutoffs, an unshifted $12^3$ mesh and a $10^{-11}$ Ry SCF threshold. The printed total energy includes the Methfessel-Paxton smearing term at 0.02 Ry. Each CSV row records the input perturbation, final printed total energy, second atom's force component, pressure and SHA-256 of the source output. The full logs are separate.

[The replay](forces.py) uses decimal arithmetic on the saved numbers. Run it from the repository root with Matplotlib for the figure. The tests use the Python standard library.

```sh
python3 -B validation/forces.py --output build/figures/forces.png
python3 -B -m unittest discover -s validation -p test_forces.py
```
