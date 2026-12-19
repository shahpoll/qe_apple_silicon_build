"""Check and plot the compact QE 7.5 silicon convergence record."""
import argparse
import csv
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
import re

DATA = Path(__file__).resolve().parent / "data" / "convergence.csv"
RY_EV = 13.605693122994
HA_EV = 4.3597447222071e-18 / 1.602176634e-19
SCANS = {
    "cutoff": (30, 40, 50, 60, 80),
    "rho": (240, 320, 480, 640, 800),
    "kmesh": (4, 6, 8, 10, 12, 14, 16),
}
SETTINGS = {
    **{f"cutoff_{w}": (w, 8*w, 12) for w in SCANS["cutoff"]},
    **{f"rho_{r}": (60, r, 12) for r in SCANS["rho"]},
    **{f"kmesh_{n}": (60, 800, n) for n in SCANS["kmesh"]},
    "candidate_joint": (50, 400, 12),
    "reference_joint": (80, 800, 16),
    "reference_repeat": (80, 800, 16),
}


@dataclass(frozen=True)
class Point:
    energy_ry: float
    gap_ev: float
    printed_gap_ev: float


def read(path=DATA):
    points = {}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = row["case"]
            settings = tuple(int(row[k]) for k in ("ecutwfc_ry", "ecutrho_ry", "mesh_n"))
            if name in points or SETTINGS.get(name) != settings:
                raise ValueError(f"Unexpected or duplicate settings for {name}")
            if int(row["band_warnings"]) or int(row["early_scf_warnings"]) < 0:
                raise ValueError(f"Check diagonalization warnings in {name}")
            for key in ("scf_stdout_sha256", "bands_xml_sha256", "bands_gnu_sha256"):
                if not re.fullmatch("[a-f0-9]{64}", row[key]):
                    raise ValueError(f"Invalid {key} for {name}")
            energy = float(row["total_energy_ry_cell"])
            v, c = (float(row[k])*HA_EV for k in ("valence_max_ha", "conduction_min_ha"))
            vp, cp = (float(row[k]) for k in ("printed_valence_ev", "printed_conduction_ev"))
            if not all(map(isfinite, (energy, v, c, vp, cp))) or c <= v:
                raise ValueError(f"Invalid energy or gap in {name}")
            if max(abs(vp-v), abs(cp-c)) > 0.0000500001:
                raise ValueError(f"Rounded band edges disagree with XML in {name}")
            points[name] = Point(energy, c-v, cp-vp)
    if points.keys() != SETTINGS.keys():
        raise ValueError("Incomplete convergence study")
    return points


def difference(point, reference):
    """Signed changes in meV per atom (two atoms per cell) and meV."""
    return ((point.energy_ry - reference.energy_ry) * RY_EV * 1000 / 2,
            (point.gap_ev - reference.gap_ev) * 1000)


def series(points, scan):
    x = SCANS[scan]
    rows = [points[f"{scan}_{s}"] for s in x]
    energy, gap = zip(*(difference(point, rows[-1]) for point in rows))
    return x, energy, gap


def check(points):
    """Repeat the four reference comparisons and the joint comparison."""
    for name in SCANS:
        _, energy, gap = series(points, name)
        if max(abs(energy[-2]), abs(gap[-2])) > 0.5:
            raise ValueError(f"Final step outside half budget for {name}")
    for case, limit in (("reference_repeat", 0.5), ("candidate_joint", 1.0)):
        changes = difference(points[case], points["reference_joint"])
        if max(map(abs, changes)) > limit:
            raise ValueError(f"Tolerance exceeded by {case}")
    return changes


def draw(points):
    import matplotlib.pyplot as plt
    if __package__:
        from . import plotstyle as style
    else:
        import plotstyle as style

    style.apply()
    fig, axes = plt.subplots(2, 3, sharex="col", figsize=(7.35, 4.35))
    fig.subplots_adjust(left=.105, right=.984, top=.86, bottom=.13, wspace=.287, hspace=.126)
    titles = ("Coupled cutoffs", "Density cutoff", "SCF mesh")
    setup = (r"$E_\rho=8E_{\rm w},\quad N=12$",
             r"$E_{\rm w}=60$ Ry,  $N=12$",
             r"$E_{\rm w}=60$ Ry,  $E_\rho=800$ Ry")
    labels = (r"Wavefunction cutoff $E_{\rm w}$ (Ry)",
              r"Density cutoff $E_\rho$ (Ry)", r"Mesh size $N$  ($N\times N\times N$)")
    xlims = ((26, 84), (190, 850), (3, 17))
    ylims = (((-.13, 2.12), (-.004, .064), (-6, 97)),
             ((-.153, .057), (-.057, .011), (-18.2, 1.8)))
    ticks = (((0, .5, 1, 1.5, 2), (0, .02, .04, .06), (0, 20, 40, 60, 80)),
             ((-.12, -.08, -.04, 0, .04), (-.05, -.04, -.03, -.02, -.01, 0), (-16, -12, -8, -4, 0)))

    def trace(ax, x, y, row, small=False):
        color = (style.BLUE, style.RUST)[row]
        ax.axhline(0, color=style.GRAY, lw=.56, zorder=0)
        ax.plot(x, y, marker=("o", "s")[row], ms=3.1 if small else 4.5,
                lw=.9 if small else 1.08, color=color, mew=.85,
                mfc="white" if row else color, zorder=3)

    def budget(ax, y):
        ax.axhline(y, lw=.85, color=style.GRAY, ls=(0, (4, 2.5)), zorder=1)

    for j, name in enumerate(SCANS):
        x, energy, gap = series(points, name)
        top, bottom = axes[:, j]
        top.text(.5, 1.24, f"({'abc'[j]})  {titles[j]}", transform=top.transAxes,
                 va="center", ha="center", fontsize=11.3, weight="bold")
        top.text(.5, 1.084, setup[j], transform=top.transAxes, ha="center",
                 va="center", fontsize=9.3)
        top.set(xticks=x, xlim=xlims[j])
        bottom.set_xlabel(labels[j])
        if name == "rho":
            bottom.tick_params(axis="x", labelsize=8.6)
        for i, (ax, values) in enumerate(((top, energy), (bottom, gap))):
            ax.set(yticks=ticks[i][j], ylim=ylims[i][j])
            style.minor(ax, x=None)
            trace(ax, x, values, i)
            if j != 2:
                continue
            # The coarse mesh sets the scale. Enlarge the same five fine meshes.
            area = [.385, .39 if i == 0 else .157, .55, .50]
            zoom = ax.inset_axes(area)
            trace(zoom, x[2:], values[2:], i, small=True)
            zoom.set(xticks=[8, 12, 16], xlim=(7.2, 16.8),
                     ylim=(-.16, 2.25) if i == 0 else (-1.12, .12),
                     yticks=[0, 1, 2] if i == 0 else [-1, -.5, 0])
            zoom.tick_params(length=2.3, labelsize=8, pad=2)
            for spine in zoom.spines.values():
                spine.set_linewidth(.62)
            budget(zoom, 1 if i == 0 else -1)
    budget(axes[0, 0], 1)
    axes[0, 0].text(.94, .57, "1 meV/atom", transform=axes[0, 0].transAxes,
                    ha="right", fontsize=8.5, color=style.GRAY)
    axes[0, 0].set_ylabel(r"$\Delta E$ (meV/atom)")
    axes[1, 0].set_ylabel(r"$\Delta E_{\rm g,path}$ (meV)")
    fig.align_ylabels(axes[:, 0])
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    points = read()
    energy, gap = check(points)
    print(f"Joint difference {energy:+.4f} meV/atom, path gap {gap:+.4f} meV")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = draw(points)
    try:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        fig.savefig(args.output)
    finally:
        plt.close(fig)


if __name__ == "__main__":
    main()
