"""Check QE's printed force and pressure against nine silicon energies."""

import argparse
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re

DATA = Path(__file__).resolve().parent / "data" / "forces.csv"
D = Decimal
VOLUME = D("10.26")**3 / 4
RY_BOHR3_TO_KBAR = D("147105.078482")
RY_TO_MEV = D("13605.693122994")
DISPLACEMENTS = (D("0.002"), D("0.001"))
STRAINS = (D("0.001"), D("0.0005"))


def load(path=DATA):
    """Require one observation at every signed step and one common origin."""
    expected = {(D(0), D(0))}
    expected.update((sign * h, D(0)) for h in DISPLACEMENTS for sign in (-1, 1))
    expected.update((D(0), sign * h) for h in STRAINS for sign in (-1, 1))
    records, sources = {}, set()
    with Path(path).open(encoding="ascii", newline="") as stream:
        for row in csv.DictReader(stream):
            source = row["stdout_sha256"]
            if not re.fullmatch(r"[0-9a-f]{64}", source) or source in sources:
                raise ValueError("Invalid or repeated source digest")
            sources.add(source)
            try:
                values = tuple(D(row[k]) for k in ("dx_bohr", "strain", "total_ry",
                                                   "atom2_fx_ry_bohr", "pressure_kbar"))
            except (InvalidOperation, TypeError) as exc:
                raise ValueError("Invalid decimal value") from exc
            if not all(v.is_finite() for v in values):
                raise ValueError("Nonfinite measurement")
            point = values[:2]
            if point not in expected:
                raise ValueError("Unexpected or duplicate step")
            expected.remove(point)
            records[point] = values[2:]
    if expected:
        raise ValueError("Missing silicon calculation")
    return records


def volume_change(strain):
    return VOLUME * ((1 + strain)**3 - 1)


def calculate(records):
    """Evaluate both central differences and conservative printing bounds."""
    _, force, pressure = records[0, 0]
    if abs(force) < D("0.0001"):
        raise ValueError("A nonzero displaced-atom force is required")
    results = {}
    for name, steps, analytic, unit, resolution, tolerance in (
        ("force", DISPLACEMENTS, force, D(1), D("1e-8"), D("1e-5")),
        ("pressure", STRAINS, pressure, RY_BOHR3_TO_KBAR, D("0.01"), D(1)),
    ):
        rows = []
        for h in steps:
            if name == "force":
                delta = records[h, 0][0] - records[-h, 0][0]
                span = 2 * h
            else:
                delta = records[0, h][0] - records[0, -h][0]
                span = volume_change(h) - volume_change(-h)
            derivative = -delta * unit / span
            # The two rounded energies each contribute at most half a final digit.
            bound = D("1e-8") * unit / span + resolution / 2
            rows.append(dict(step=h, derivative=derivative, difference=derivative - analytic,
                             rounding_bound=bound))
        change = abs(rows[0]["derivative"] - rows[1]["derivative"])
        if change > tolerance or any(abs(row["difference"]) > tolerance for row in rows):
            raise ValueError(f"{name} exceeds the derivative consistency tolerance")
        results[name] = dict(analytic=analytic, steps=rows, tolerance=tolerance, change=change)
    return results


def plot(records, results, output):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    import plotstyle as style

    style.apply()
    fig = Figure(figsize=(7.2, 4.0))
    FigureCanvasAgg(fig)
    grid = fig.add_gridspec(2, 2, height_ratios=(2.3, 1), left=.09, bottom=.118,
                            right=.98, top=.918, hspace=.68, wspace=.34)
    base = records[0, 0][0]
    for col, name in enumerate(("force", "pressure")):
        main = fig.add_subplot(grid[0, col])
        detail = fig.add_subplot(grid[1, col])
        value = results[name]["analytic"]
        if name == "force":
            samples = [(dx * 1000, row[0]) for (dx, s), row in records.items() if s == 0]
            slope = -value * RY_TO_MEV / 1000
            color, marker = style.BLUE, "o"
            title = "Force on Si atom 2"
            annotation = rf"$F_x = {value}$ Ry/bohr"
            coord = r"Displacement, $\Delta x$ ($10^{-3}$ bohr)"
            axis = r"$F_x^{\rm FD}-F_x^{\rm QE}$ ($10^{-6}$ Ry/bohr)"
            scale, step_labels = 10**6, ["0.002", "0.001"]
            main.set(xlim=(-2.35, 2.35), xticks=range(-2, 3), ylim=(-1, 1),
                     yticks=[-0.8, -0.4, 0, 0.4, 0.8])
            detail.set(xlim=(-5, 9), xticks=range(-4, 9, 2), ylabel=r"$h$ (bohr)")
        else:
            samples = [(volume_change(s), row[0]) for (dx, s), row in records.items() if dx == 0]
            slope = -value * RY_TO_MEV / RY_BOHR3_TO_KBAR
            color, marker = style.RUST, "s"
            title = "Isotropic pressure"
            annotation = rf"$P = {value}$ kbar"
            coord = r"Volume change, $\Delta V$ (bohr$^3$)"
            axis = r"$P^{\rm FD}-P^{\rm QE}$ ($10^{-3}$ kbar)"
            scale, step_labels = 1000, ["0.10", "0.05"]
            main.set(xlim=(-.95, .95), xticks=[-.8, -.4, 0, .4, .8], ylim=(-2.22, 2.22),
                     yticks=range(-2, 3))
            detail.set(xlim=(-3, 26), xticks=range(0, 26, 5), ylabel=r"Strain (%)")

        observed = sorted(samples)
        positions = [float(x) for x, _ in observed]
        energies = [float((e - base) * RY_TO_MEV) for _, e in observed]
        main.plot(positions, [float(x * slope) for x, _ in observed], color=style.INK, lw=1.1,
                  label="QE slope")
        main.plot(positions, energies, ls="none", color=color, marker=marker, markersize=6,
                  markeredgecolor="white", markeredgewidth=.65, label="SCF energy")
        main.set(xlabel=coord, ylabel=r"$\Delta E$ (meV/cell)")
        main.set_title(title, fontsize=11.2, pad=6)
        style.panel(main, "ab"[col], x=0, y=1.111)
        main.text(.05 if col == 0 else .95, .92, annotation, transform=main.transAxes,
                  ha="left" if col == 0 else "right", va="top", fontsize=9.6, color=color)
        main.legend(loc="lower right" if col == 0 else "lower left")
        style.minor(main)

        detail.axvline(0, color=style.GRAY, ls="--", lw=.9)
        for y, row in zip((1, 0), results[name]["steps"]):
            detail.errorbar(float(row["difference"] * scale), y,
                            xerr=float(row["rounding_bound"] * scale), capsize=3.6,
                            color=color, marker=marker, markersize=5, elinewidth=1.1)
        detail.set(ylim=(-.65, 1.65), yticks=[1, 0], yticklabels=step_labels, xlabel=axis)
        detail.tick_params(axis="y", length=0)
        style.minor(detail, y=0)
    fig.text(.535, .339, "Finite differences minus QE values. Whiskers show the bounds from printed precision.",
             fontsize=9.6, ha="center", color=style.GRAY)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=style.DPI)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write the comparison figure")
    args = parser.parse_args()
    records = load()
    results = calculate(records)
    for name, result in results.items():
        unit = "Ry/bohr" if name == "force" else "kbar"
        print(f"{name}   QE {result['analytic']} {unit}")
        for row in result["steps"]:
            print(f"  step {row['step']}   FD {row['derivative']:.8f}   "
                  f"FD minus QE {row['difference']:+.8f}   printing bound {row['rounding_bound']:.9f}")
    if args.output:
        plot(records, results, args.output)


if __name__ == "__main__":
    main()
