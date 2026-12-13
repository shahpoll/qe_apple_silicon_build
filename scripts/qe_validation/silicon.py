"""Numerical contracts specific to the pinned silicon workflow v2."""
from __future__ import annotations

from decimal import Decimal
import itertools
import math
from pathlib import Path
import re

from .core import NUMBER, ValidationError, finite, scalar_assertion, sha256

DOS_REFERENCE_FERMI_EV = 6.213


def _lines(path: Path) -> list[str]:
    if not path.is_file():
        raise ValidationError('ARTIFACT_MISSING', str(path))
    text = path.read_text()
    if re.search(r'\b(?:nan|inf(?:inity)?)\b', text, re.I):
        raise ValidationError('METRIC_NONFINITE', f'Nonfinite number in {path.name}')
    return [s.strip() for s in text.splitlines() if s.strip()]


def _spectrum(path: Path, start: float, step: float, rows: int, columns: int) -> list[list[str]]:
    # Retain token precision to derive pointwise PDOS sum rounding limits.
    lines = _lines(path)
    if len(lines) != rows + 1 or not lines[0].startswith('#'):
        raise ValidationError('ARTIFACT_SHAPE', f'{path.name}: expected header and {rows} rows')
    result = []
    for i, line in enumerate(lines[1:]):
        row = line.split()
        if len(row) != columns:
            raise ValidationError('ARTIFACT_SHAPE', f'{path.name}: expected {columns} columns')
        energy, *values = (finite(x, path.name) for x in row)
        if abs(energy - (start + step * i)) > 1e-7:
            raise ValidationError('GRID_MISMATCH', f'{path.name}: off-grid energy at row {i+1}')
        if min(values) < 0:
            raise ValidationError('SPECTRUM_NEGATIVE', f'{path.name}: negative density at row {i+1}')
        result.append(row)
    return result


def _dos_integral_fraction(rows: list[list[str]]) -> float:
    """Verify every printed DOS increment, including empty states above EFermi."""
    # QE 7.5 PP/src/dos.f90:232-233 uses the current bin, not a trapezoid,
    # for this Gaussian-broadened fixture. Each E12.4 value is rounded once.
    def half_unit(value):
        # Never let a coarser replacement token loosen the four-digit contract.
        exponent = min(value.as_tuple().exponent, value.adjusted() - 3 if value else -4)
        return Decimal('0.5').scaleb(exponent)

    step = Decimal('0.02')
    previous = previous_error = worst = Decimal(0)
    for index, (_, density, cumulative) in enumerate(rows, 1):
        dos, total = (Decimal(x.replace('d', 'E').replace('D', 'E')) for x in (density, cumulative))
        error = half_unit(total)
        bound = previous_error + error + step * half_unit(dos)
        difference = abs(total - previous - step * dos)
        if difference > bound:
            raise ValidationError('DOS_INTEGRAL', f'DOS and integrated DOS disagree at row {index}')
        worst = max(worst, difference / bound)
        previous, previous_error = total, error
    return finite(worst)


def dos_checks(path: Path) -> dict:
    tokens = _spectrum(path, -15, 0.02, 1751, 3)
    rows = [[finite(x) for x in row] for row in tokens]
    header = _lines(path)[0]
    match = re.search(r'EFermi\s*=\s*(' + NUMBER + r')\s*eV\s*$', header, re.I)
    if not match:
        raise ValidationError('DOS_FERMI', f'{path.name}: expected EFermi in eV')
    fermi = finite(match.group(1))
    if not rows[0][0] < fermi < rows[-1][0]:
        raise ValidationError('DOS_COVERAGE', 'DOS grid does not bracket EFermi')
    rounding_fraction = _dos_integral_fraction(tokens)
    integral = reported = 0.0
    for (a, x, ix), (b, y, iy) in zip(rows, rows[1:]):
        if iy < ix:
            raise ValidationError('DOS_INTEGRAL', 'Integrated DOS decreases')
        if a < fermi:
            width = min(b, fermi) - a
            weight = width / (b - a)
            integral += width * (x + (y-x) * weight / 2)
            reported = ix + weight * (iy - ix)
    return {'metrics': {'dos_rows': len(rows), 'dos_fermi_ev': fermi,
                        'dos_integral_rounding_fraction': rounding_fraction,
                        'occupied_dos_electrons': integral, 'reported_dos_electrons': reported},
            'assertions': [scalar_assertion('dos_fermi', fermi, DOS_REFERENCE_FERMI_EV, 0.005, units='eV'),
                           scalar_assertion('occupied_charge', integral, 8, 0.01, units='electrons/cell'),
                           scalar_assertion('reported_charge', reported, 8, 0.01, units='electrons/cell')]}


def _sum_fraction(total: str, parts: list[str]) -> float:
    # A printed number has at most half a last-place unit of rounding error.
    values = [Decimal(x.replace('d', 'E').replace('D', 'E')) for x in [total, *parts]]
    bound = sum(Decimal('0.5').scaleb(x.as_tuple().exponent) for x in values)
    return finite(abs(sum(values[1:]) - values[0]) / bound)


def _occupied_area(rows: list[list[float]], column: int) -> float:
    """Trapezoidal integral including the partial bin ending at the fixture EFermi."""
    areas = []
    for a, b in zip(rows, rows[1:]):
        if a[0] >= DOS_REFERENCE_FERMI_EV:
            break
        width = min(b[0], DOS_REFERENCE_FERMI_EV) - a[0]
        fraction = width / (b[0] - a[0])
        areas.append(width * (a[column] + fraction * (b[column] - a[column]) / 2))
    return finite(math.fsum(areas))


def pdos_checks(work: Path) -> dict:
    files = {f'silicon.pdos_atm#{i}(Si)_wfc#{orbital}': cols for i in (1, 2)
             for orbital, cols in [('1(s)', 3), ('2(p)', 5)]}
    if {p.name for p in work.glob('silicon.pdos_atm*')} != set(files):
        raise ValidationError('PDOS_COVERAGE', 'Both s and p projections for both Si atoms required')
    # QE clips the grid to the actual broadened spectrum for this fixture.
    total = _spectrum(work / 'silicon.pdos_tot', -6.571, 0.05, 433, 3)
    orbitals = [_spectrum(work / name, -6.571, 0.05, 433, cols) for name, cols in files.items()]
    if any(not any(finite(r[j]) > 0 for r in table)
           for table in [total, *orbitals] for j in range(1, len(table[0]))):
        raise ValidationError('PDOS_COVERAGE', 'Empty spectrum or projection')
    projected = max(_sum_fraction(r[2], [p[i][1] for p in orbitals]) for i, r in enumerate(total))
    resolved = max(_sum_fraction(r[1], r[2:]) for table in orbitals for r in table)
    # The v2 OpenBLAS regression uses 0.02 Ry broadening and a 0.05 eV grid.
    # Projection is incomplete, so neither integral is constrained to exactly 8.
    # Integrating half a printed unit in the last place for each reference
    # sample gives 0.01965 and 0.01942 electrons. Freeze the rounded-up bound
    # rather than letting a candidate with fewer printed digits relax it.
    rows = [[finite(x) for x in row] for row in total]
    occupied, weight = (_occupied_area(rows, j) for j in (1, 2))
    return {'metrics': {'pdos_rows': len(total), 'orbital_files': len(files),
                        'pdos_integration_limit_ev': DOS_REFERENCE_FERMI_EV,
                        'occupied_broadened_dos_electrons': occupied,
                        'occupied_projected_electrons': weight},
            'assertions': [scalar_assertion('projected_sum_rounding_fraction', projected, 0, 1),
                           scalar_assertion('orbital_sum_rounding_fraction', resolved, 0, 1),
                           scalar_assertion('occupied_broadened_dos', occupied, 7.9870, 0.020,
                                            units='electrons/cell'),
                           scalar_assertion('occupied_projected', weight, 7.9161, 0.020,
                                            units='electrons/cell')]}


def _mode_checks(values: list[float], corrected: bool) -> dict:
    # Recorded OpenBLAS regression values. The raw modes and the simple-ASR
    # modes have different references, both using the same 0.01 cm^-1 budget.
    reference = [0.0] * 3 + [514.7799] * 3 if corrected else [-14.583015] * 3 + [514.573250] * 3
    if len(values) != 6:
        raise ValidationError('MODE_COVERAGE', 'Expected six modes for two Si atoms')
    return {'metrics': {'frequencies_cm1': values, 'asr': 'simple' if corrected else 'raw'},
            'assertions': [scalar_assertion(f'gamma_mode_{i}', x, ref, 0.01, units='cm^-1')
                           for i, (x, ref) in enumerate(zip(values, reference), 1)]}


def phonon_checks(log: str) -> dict:
    rows = re.findall(r'^\s*freq\s*\(\s*(\d+)\s*\)\s*=\s*(\S+)\s*\[THz\]'
                      r'\s*=\s*(\S+)\s*\[cm-1\]\s*$', log, re.M)
    if [n for n, _, _ in rows] != list('123456'):
        raise ValidationError('MODE_COVERAGE', 'Expected six indexed phonon frequencies')
    if not re.search('convergence has been achieved', log, re.I):
        raise ValidationError('PH_NOT_CONVERGED', 'Missing linear-response convergence marker')
    for _, thz, wavenumber in rows:
        if abs(finite(thz) - finite(wavenumber) * 0.0299792458) > 1e-6:
            raise ValidationError('MODE_UNITS', 'Inconsistent THz and inverse-centimeter values')
    return _mode_checks([finite(row[2]) for row in rows], False)


def matdyn_checks(path: Path) -> dict:
    lines = _lines(path)
    if (len(lines) < 3 or not re.fullmatch(r'&plot\s+nbnd\s*=\s*6\s*,\s*nks\s*=\s*1\s*/', lines[0], re.I)
            or [finite(x) for x in lines[1].split()] != [0.0] * 4):
        raise ValidationError('ARTIFACT_SHAPE', 'Expected six frequencies at one Gamma point')
    result = _mode_checks([finite(x) for line in lines[2:] for x in line.split()], True)
    result['metrics']['frequency_artifact_sha256'] = sha256(path)
    return result


def force_constant_checks(path: Path) -> dict:
    """Parse the pinned 1x1x1 two-atom q2r format including its dielectric block."""
    lines = _lines(path)
    if len(lines) != 17 + 2*36:
        raise ValidationError('ARTIFACT_SHAPE', 'Expected 36 ordered force-constant components')

    def row(i, count):
        tokens = lines[i].split()
        if len(tokens) != count:
            raise ValidationError('ARTIFACT_SHAPE', f'Invalid force-constant row {i+1}')
        return [finite(x) for x in tokens]

    species = re.fullmatch(r"1\s+'Si\s*'\s+(\S+)", lines[1])
    if (row(0, 9) != [1, 2, 2, 10.26, 0, 0, 0, 0, 0]
            or not species or finite(species.group(1)) <= 0
            or row(2, 5) != [1, 1, 0, 0, 0] or row(3, 5) != [2, 1, -.25, .25, .25]
            or lines[4].split()[0] != 'T' or len(lines[4].split()) != 2
            or finite(lines[4].split()[1]) <= 0 or row(8, 1) != [1] or row(12, 1) != [2]
            or row(16, 3) != [1, 1, 1]):
        raise ValidationError('FORCE_CONSTANT_HEADER', 'Unexpected q2r lattice, species or grid')
    for i in (5, 6, 7, 9, 10, 11, 13, 14, 15):
        row(i, 3)

    # For this cubic Gamma fixture each diagonal Cartesian block is identical
    # and off-diagonal components vanish. These are raw (pre-matdyn ASR) IFCs.
    errors = []
    for n, indices in enumerate(itertools.product((1, 2, 3), (1, 2, 3), (1, 2), (1, 2))):
        i, j, a, b = indices
        key = row(17 + 2*n, 4)
        data = row(18 + 2*n, 4)
        if tuple(key) != indices or data[:3] != [1, 1, 1]:
            raise ValidationError('FORCE_CONSTANT_INDEX', f'Missing or misplaced component {indices}')
        reference = (0.28119742 if a == b else -0.28164948) if i == j else 0.0
        errors.append(abs(data[3] - reference))
    return {'metrics': {'ifc_components': len(errors), 'ifc_sha256': sha256(path)},
            'assertions': [scalar_assertion('max_abs_ifc_error', max(errors), 0, 1e-5, units='Ry/bohr^2')]}
