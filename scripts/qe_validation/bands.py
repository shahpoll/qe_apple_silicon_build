"""Checks for the pinned, nonmagnetic two-atom silicon path in QE 7.5."""
from __future__ import annotations

import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from .core import ROOT, ValidationError, finite, read_bands, sha256

# QE 7.5 Modules/constants.f90. Schema eigenvalues are in Hartree.
HARTREE_EV = 4.3597447222071e-18 / 1.602176634e-19
# Cartesian reciprocal coordinates (2 pi/a) of inputs/Si.bands.in, ibrav=2.
VERTICES = ((0, 0, 0), (-1, 0, 0), (-1, .5, 0), (-.75, .75, 0),
            (0, 0, 0), (-.5, .5, .5))
INTERVALS = 40
NKS = INTERVALS * (len(VERTICES) - 1) + 1
NBND = 8


def silicon_contract() -> dict:
    contract = json.loads((ROOT / 'profiles/silicon-workflow.json').read_text())
    for rel, digest in contract['files'].items():
        path = ROOT / rel
        if not path.is_file() or sha256(path) != digest:
            raise ValidationError('FIXTURE_IDENTITY', f'Canonical workflow input changed: {rel}', 'ERROR')
    return contract


def silicon_path():
    for start, end in zip(VERTICES, VERTICES[1:]):
        for i in range(INTERVALS):
            yield tuple(a + i * (b - a) / INTERVALS for a, b in zip(start, end))
    yield VERTICES[-1]


def band_metrics(xml: Path, gnu: Path) -> dict:
    """Keep the full array out of each campaign's JSON summary."""
    return band_spectrum(xml, gnu)[0]


def band_spectrum(xml: Path, gnu: Path) -> tuple[dict, list[list[float]]]:
    """Return metrics and rows of path distance and sorted full-precision XML levels."""
    if not xml.is_file() or not gnu.is_file():
        raise ValidationError('ARTIFACT_MISSING', 'Both bands XML and the bands.x table are required')
    try:
        doc = ET.parse(xml)
    except ET.ParseError as exc:
        raise ValidationError('BAND_XML', str(exc)) from exc
    if doc.findtext('./input/control_variables/calculation') != 'bands':
        raise ValidationError('PARENT_CALCULATION', 'Expected bands XML before NSCF')
    bs = doc.find('./output/band_structure')
    if (bs is None or bs.findtext('nbnd') != str(NBND) or bs.findtext('nks') != str(NKS)
            or finite(bs.findtext('nelec')) != 8
            or any(bs.findtext(k) != 'false' for k in ('lsda', 'noncolin', 'spinorbit'))):
        raise ValidationError('BAND_COVERAGE', 'Expected nonmagnetic Si, 8 electrons, 8 bands and 201 k points')
    points = bs.findall('ks_energies')
    grid, bands = read_bands(gnu)
    if len(points) != NKS or len(grid) != NKS or len(bands) != NBND:
        raise ValidationError('BAND_COVERAGE', 'Missing or extra band or k point')

    valence, conduction, rows = [], [], []
    previous, distance = VERTICES[0], 0.0
    # The GNU file prints 4 decimals and can order levels by symmetry.
    half_step = 0.5e-4 + 1e-10
    for i, (point, expected) in enumerate(zip(points, silicon_path())):
        xyz = [finite(x) for x in point.findtext('k_point', '').split()]
        distance += math.dist(previous, expected)
        previous = expected
        if (len(xyz) != 3 or math.dist(xyz, expected) > 1e-9
                or abs(grid[i] - distance) > half_step):
            raise ValidationError('GRID_MISMATCH', f'Unexpected silicon path at k point {i+1}')
        node = point.find('eigenvalues')
        if node is None or node.get('size') != str(NBND) or not node.text:
            raise ValidationError('BAND_COVERAGE', f'Missing levels at k point {i+1}')
        levels = sorted(finite(finite(v) * HARTREE_EV) for v in node.text.split())
        printed = sorted(b[i] for b in bands)
        if len(levels) != NBND or any(abs(a-b) > half_step for a,b in zip(levels, printed)):
            raise ValidationError('BAND_XML_MISMATCH', f'bands.x and XML disagree at k point {i+1}')
        rows.append([distance, *levels])
        # Eight electrons fill four spin-degenerate bands. Avoid classifying
        # states using a smeared SCF chemical potential or rounded DOS EFermi.
        valence.append(levels[3])
        conduction.append(levels[4])
    gap = min(conduction) - max(valence)
    if gap <= 0:
        raise ValidationError('BAND_COVERAGE', 'Expected a positive silicon path gap')
    return {'bands': NBND, 'kpoints': NKS, 'path_gap_ev': gap,
            'direct_path_gap_ev': min(c-v for c,v in zip(conduction, valence)),
            'bands_xml_sha256': sha256(xml), 'bands_gnu_sha256': sha256(gnu)}, rows
