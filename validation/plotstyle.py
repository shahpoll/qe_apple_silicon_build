"""Common figure style for the QE 7.5 silicon checks."""
import matplotlib as mpl
from matplotlib.ticker import AutoMinorLocator

BLUE = "#174C86"
RUST = "#AF3E19"
TEAL = "#007764"
INK = "#161B21"
GRAY = "#5D6875"
PURPLE = "#755186"
DPI = 260

def apply():
    mpl.rcParams.update({
        "font.family": "STIXGeneral", "mathtext.fontset": "stix",
        "font.size": 10.0, "text.color": INK, "axes.labelcolor": INK,
        "axes.edgecolor": INK, "axes.linewidth": 0.75, "axes.labelsize": 10.5,
        "axes.labelpad": 2.8, "axes.grid": False, "axes.unicode_minus": True,
        "axes.spines.top": True, "axes.spines.right": True,
        "xtick.top": True, "ytick.right": True,
        "xtick.direction": "in", "ytick.direction": "in",
        "xtick.labelsize": 9.5, "ytick.labelsize": 9.5,
        "xtick.color": INK, "ytick.color": INK,
        "xtick.major.width": 0.75, "ytick.major.width": 0.75,
        "xtick.minor.width": 0.5, "ytick.minor.width": 0.5,
        "xtick.major.size": 3.5, "ytick.major.size": 3.5,
        "xtick.minor.size": 1.9, "ytick.minor.size": 1.9,
        "xtick.major.pad": 3, "ytick.major.pad": 3,
        "legend.frameon": False, "legend.fontsize": 8.5,
        "legend.handlelength": 1.9, "legend.handletextpad": 0.5,
        "legend.labelspacing": 0.25, "legend.borderaxespad": 0.4,
        "lines.linewidth": 1.1, "lines.markersize": 4.8,
        "svg.hashsalt": "QE75", "svg.fonttype": "path", "pdf.fonttype": 42,
        "savefig.dpi": DPI, "savefig.facecolor": "white",
    })

def panel(ax, letter, x=0.04, y=0.96):
    return ax.text(x, y, f"({letter})", transform=ax.transAxes,
                   ha="left", va="top", weight="bold", fontsize=11)

def minor(ax, x=2, y=2):
    if x:
        ax.xaxis.set_minor_locator(AutoMinorLocator(x))
    if y:
        ax.yaxis.set_minor_locator(AutoMinorLocator(y))
