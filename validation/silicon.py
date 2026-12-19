"""Replay silicon band, DOS and workflow comparisons from the saved QE 7.5 tables."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

if __package__:
    from .plotstyle import BLUE, RUST, INK, GRAY, TEAL, apply, minor, panel
else:
    from plotstyle import BLUE, RUST, INK, GRAY, TEAL, apply, minor, panel

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
ARCHIVE = HERE.parent / "cases/si"
HA_EV = 27.211386245988
VERTICES = np.array([[0, 0, 0], [-1, 0, 0], [-1, .5, 0], [-.75, .75, 0],
                     [0, 0, 0], [-.5, .5, .5]])
STAGES = {"pw_scf": 2, "pw_bands": 2, "bands_post": 1, "pw_nscf": 2, "dos": 1, "projwfc": 1}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(engine):
    def table(quantity, shape):
        path = DATA / f"{engine}-{quantity}.tsv"
        a = np.loadtxt(path, skiprows=1)
        require(a.shape == shape and np.isfinite(a).all(), f"Invalid {path.name}")
        return a
    return {"bands": table("bands", (201, 11)), "dos": table("dos", (1751, 3)),
            "pdos": table("pdos", (433, 15))}


def extrema(table):
    """The neutral two-atom silicon cell has eight electrons and four filled bands."""
    k, e = table[:, :3], table[:, 3:] * HA_EV
    expected = np.concatenate([np.linspace(start, stop, 40, endpoint=False)
                               for start, stop in zip(VERTICES, VERTICES[1:])] + [VERTICES[-1:]])
    require(np.allclose(k, expected, atol=1e-11, rtol=0), "Unexpected k path or ordering")
    require(np.isfinite(e).all() and np.all(np.diff(e, axis=1) >= 0), "Invalid spectrum")
    distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(k, axis=0), axis=1))]
    valence, conduction = e[:, 3], e[:, 4]
    iv, ic = valence.argmax(), conduction.argmin()
    return dict(distance=distance, energy=e, iv=iv, ic=ic, vbm=valence[iv],
                gap=conduction[ic]-valence[iv], direct=np.min(conduction-valence))


def projections(a):
    """Sum the two Si sites on the native projwfc.x grid, including all p components."""
    require(np.allclose(np.diff(a[:, 0]), .05, atol=1e-10, rtol=0), "Projection grid changed")
    for j in (3, 9):
        require(np.max(abs(a[:, j]-a[:, j+1])) <= .0011 and
                np.max(abs(a[:, j+2]-a[:, j+3:j+6].sum(axis=1))) <= .0021,
                "Inconsistent magnetic channels")
    s, p = a[:, 3]+a[:, 9], a[:, 5]+a[:, 11]
    require(np.max(abs(s+p-a[:, 2])) < .006, "Projected sum outside print tolerance")
    return s, p


def area(a, col, stop=6.213):
    """Trapezoids through the printed DOS reference, with a final fractional bin."""
    x = a[:, 0]
    i = np.searchsorted(x, stop)
    require(0 < i < len(x), "Integration limit outside grid")
    y = np.r_[a[:i, col], np.interp(stop, x, a[:, col])]
    return np.dot(.5*(y[1:]+y[:-1]), np.diff(np.r_[x[:i], stop]))


def residual(a, b, coordinates):
    require(a.shape == b.shape and np.array_equal(a[:, :coordinates], b[:, :coordinates]),
            "Mismatched sample coordinates")
    return a[:, coordinates:] - b[:, coordinates:]


def rank_check():
    with (DATA/"ranks.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for build in ("1", "2"):
        batch = [r for r in rows if r["build"] == build]
        require([int(r["observed_ranks"]) for r in batch] == [1, 2, 4, 2, 2, 2],
                "Rank or repeat count changed")
        require({float(r["energy_Ry_cell"]) for r in batch} == {-22.83927198} and
                {float(r["fermi_eV"]) for r in batch} == {6.4346}, "SCF results disagree")
    require(len(rows) == 12, "Unexpected SCF records")
    return rows


def verify_record():
    records = json.loads((DATA/"workflow.json").read_text())
    settings = records["settings"]
    upf = HERE.parent/"cases/common/pp/Si.pbe-n-rrkjus_psl.1.0.0.UPF"
    require(hashlib.sha256(upf.read_bytes()).hexdigest() == settings["pseudopotential_sha256"],
            "Different pseudopotential")
    require(settings["scf_mesh"] == [8]*3 and settings["nscf_mesh"] == [12]*3
            and settings["nbnd"] == 36 and settings["bands_solver"]["diago_david_ndim"] == 4,
            "Unexpected study settings")
    for i in [1, 2]:
        b = records[f"build_{i}"]
        require(b["programs"] == 107 and b["installed_checks"] == 5, "Build record incomplete")
        require(b["manual"]["dataset_sha256"] != b["pwtk"]["dataset_sha256"], "Same run")
        for engine, n in [("manual", 21), ("pwtk", 12)]:
            r = b[engine]
            require(r["checks"] == n and r["stage_ranks"] == STAGES, "Stage coverage changed")
        for key, n in [("bands", 2), ("dos", 1), ("pdos", 5)]:
            require(b["raw_comparison"][key] == [0.]*n, "Archived differences changed")
    rank_check()


def study():
    verify_record()
    man, pwtk = read("manual"), read("pwtk")
    bands = extrema(man["bands"])
    s, p = projections(man["pdos"])
    projections(pwtk["pdos"])
    integrals = [area(man["pdos"], col) for col in (1, 2)]
    require(np.allclose(integrals, [7.987, 7.9161], atol=.020, rtol=0), "Area outside budget")
    differences = {k: residual(man[k], pwtk[k], 3 if k == "bands" else 1)
                   for k in man}
    require(all(np.all(v == 0) for v in differences.values()), "Nonzero workflow residual")
    old = [np.loadtxt(ARCHIVE/engine/"data/silicon.dos") for engine in ("manual", "pwtk")]
    mismatch = residual(*old, 1)[:, 0]
    require(abs(abs(mismatch).max()-5.6258) < 1e-8, "Archived discrepancy changed")
    return dict(bands=bands, pdos=man["pdos"], s=s, p=p, integrated=integrals,
                pairs=[(*old, mismatch), (man["dos"], pwtk["dos"], differences["dos"][:, 0])])


def spectrum(data, output):
    b = data["bands"]
    x = b["distance"]
    e = b["energy"]-b["vbm"]
    g = b["gap"]
    fig, (ax, pdos) = plt.subplots(1, 2, figsize=(7.36, 4.21), sharey=True,
                                   gridspec_kw=dict(width_ratios=(2.2, 1)))
    fig.subplots_adjust(left=.084, right=.98, top=.901, bottom=.13, wspace=.048)
    for sub, tag, title in [(ax, "a", "Silicon band structure"), (pdos, "b", "Orbital character")]:
        panel(sub, tag, .003, 1.073)
        sub.set_title(title, fontsize=11, pad=7)
        sub.axhspan(0, g, color="#eef2f5", lw=0, zorder=0)
        sub.axhline(0, color=GRAY, ls=(0, (4, 3)), lw=.69, zorder=1)
    for location in x[40:-1:40]:
        ax.axvline(location, lw=.5, color="#a8b1ba", zorder=0)
    ax.plot(x, e[:, :4], color=BLUE, lw=1.01)
    ax.plot(x, e[:, 4:], color=TEAL, lw=1.01)
    ax.set(xlim=(x[0], x[-1]), ylim=(-12.65, 8.35), yticks=np.arange(-12, 9, 2))
    ax.set_ylabel(r"$E-E_{\rm VBM}$ (eV)")
    ax.set_xticks(x[::40], [r"$\Gamma$", "X", "W", "K", r"$\Gamma$", "L"], fontsize=11)
    ax.tick_params(axis="x", length=0, pad=6)
    minor(ax, x=0)
    gamma = 160  # The repeated Gamma point leaves the first segment unobstructed.
    require(abs(e[gamma, 3]) < 1e-6, "Marked Gamma point is not a valence maximum")
    ax.plot([x[b["ic"]], x[gamma]], [g, 0], "o", color=RUST, mec="white", mew=.6,
            zorder=5, ms=5.2)
    ax.hlines(g, x[b["ic"]], x[gamma], lw=.65, color=RUST, ls=(0, (3, 2)))
    ax.annotate(f"{g:.3f} eV", xy=(1.50, g), xytext=(1.50, 1.53), ha="center",
                va="center", fontsize=10, color=RUST,
                arrowprops=dict(arrowstyle="-", lw=.75, color=RUST, shrinkA=1, shrinkB=1))
    raw = data["pdos"]
    y = raw[:, 0]-b["vbm"]
    pdos.plot(raw[:, 1], y, lw=.95, color=INK, label="Total")
    pdos.plot(data["s"], y, lw=1.04, color=BLUE, label=r"Si $s$")
    pdos.plot(data["p"], y, lw=1.05, color=RUST, label=r"Si $p$")
    pdos.set_xlim(0, 1.91)
    pdos.set_xticks([0, .5, 1, 1.5], ["0", "0.5", "1", "1.5"])
    pdos.set_xlabel("DOS (states/eV per cell)")
    minor(pdos, x=5)
    pdos.legend(loc="lower right", bbox_to_anchor=(.982, .018), fontsize=9, handlelength=1.65)
    fig.savefig(output)
    plt.close(fig)


def agreement(data, output):
    fig, axes = plt.subplots(2, 2, sharex=True, sharey="row", figsize=(7.4, 4.00),
                             gridspec_kw={"height_ratios": (2.1, 1)})
    fig.subplots_adjust(left=.092, right=.98, top=.897, bottom=.145, wspace=.081, hspace=.082)
    for j, title in enumerate(["Archived runs  ·  QE 7.4.1", "Matched runs  ·  QE 7.5"]):
        a, b, delta = data["pairs"][j]
        ax, res = axes[:, j]
        # All archived DOS tables use the same absolute energy grid.
        x = a[:, 0]
        ax.set_title(title, pad=8, fontsize=11)
        panel(ax, "ab"[j], .01, 1.142)
        ax.plot(x, a[:, 1], color=BLUE, lw=1.05, label="Manual")
        ax.plot(x, b[:, 1], color=RUST, lw=1., ls=(0, (3, 2)), label="PWTK")
        ax.set(ylim=(-.22, 6.55), yticks=[0, 2, 4, 6])
        ax.legend(loc="upper right", ncol=2, columnspacing=.98, bbox_to_anchor=(.99, .99))
        res.axhline(0, lw=.64, ls="--", color=GRAY)
        res.plot(x, delta, color=TEAL, lw=.9)
        res.set(xlim=(-3, 3), ylim=(-6.4, 4.1), yticks=[-6, -3, 0, 3],
                xlabel=r"$E$ (eV)", xticks=np.arange(-3, 4))
        res.text(.96, .15, r"$\max\,|\Delta D|$ = "+f"{np.max(abs(delta)):.4f}", color=TEAL,
                 transform=res.transAxes, ha="right", va="center", fontsize=9.4)
        minor(ax, 5)
        minor(res, 5, 3)
    axes[0, 0].set_ylabel("DOS (states/eV)")
    axes[1, 0].set_ylabel(r"$\Delta D$ (states/eV)")
    fig.savefig(output)
    plt.close(fig)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output-dir", type=Path, default=HERE.parent/"build/figures")
    folder = cli.parse_args().output_dir
    folder.mkdir(parents=True, exist_ok=True)
    apply()
    record = study()
    spectrum(record, folder/"silicon.png")
    agreement(record, folder/"comparison.png")
    print("Path gap (eV)", record["bands"]["gap"])
    print("Projected spectrum integrals", list(map(float, record["integrated"])))
    print("Max DOS differences (states/eV)", [float(np.max(abs(x[2]))) for x in record["pairs"]])
