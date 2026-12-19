"""Check the compact evidence and redraw the four figures without launching QE."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def verify():
    sources = set((HERE/"data").glob("*"))
    sources.update(ROOT/"cases"/"si"/engine/"data"/"silicon.dos"
                   for engine in ("manual", "pwtk"))
    sources.add(ROOT/"cases/common/pp/Si.pbe-n-rrkjus_psl.1.0.0.UPF")
    for line in (HERE/"SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        path = ROOT/name
        if path not in sources or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected or changed input {name}")
        sources.remove(path)
    if sources:
        raise ValueError(f"Missing checksums for {sources}")


def run(*args):
    subprocess.run([sys.executable, "-B", *args], cwd=ROOT, check=True,
                   env=dict(os.environ, MPLBACKEND="Agg", PYTHONDONTWRITEBYTECODE="1"))


if __name__ == "__main__":
    verify()
    run("-m", "unittest", "discover", "-s", "validation")
    run("validation/silicon.py", "--output-dir", "build/figures")
    for name in ("convergence", "forces"):
        run(f"validation/{name}.py", "--output", f"build/figures/{name}.png")
    print("Verified numerical inputs and regenerated four figures in build/figures.")
