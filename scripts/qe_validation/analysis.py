"""Ancestry-checked datasets and direct numerical comparison of distinct runs."""
import json
import math
from pathlib import Path
import re

from .bands import band_metrics, band_spectrum, silicon_contract
from .core import (Campaign, ValidationError, compare_arrays, read_table, scalar_assertion,
                   sha256, tree_manifest)
from .evidence import checked_file, inspect_run, read, require
from .silicon import dos_checks, pdos_checks

MAX_ATOL = 1e-5
ENGINE_STAGES = ('pw_scf', 'pw_bands', 'bands_post', 'pw_nscf', 'dos', 'projwfc')


def dataset(base: Path | None) -> dict:
    if base is None:
        raise ValidationError('DATASET_REQUIRED', 'Supply --base for a fresh run with dataset.json', 'ERROR')
    file = base / 'dataset.json'
    require(file.is_file(), 'DATASET_MANIFEST_MISSING', file)
    manifest = json.loads(file.read_text())
    require(manifest.get('state') == 'PASS', 'DATASET_NOT_VALID', 'Dataset workflow is not PASS')
    actual = tree_manifest(base / 'data')
    require(actual and actual == manifest['artifacts'], 'ARTIFACT_HASH_MISMATCH',
            'Dataset artifacts changed or are incomplete')
    return manifest


def band_summary(base: Path) -> dict:
    manifest = dataset(base)
    data = base / 'data'
    metrics = band_metrics(data / 'silicon.bands.xml', data / 'silicon.bands.dat.gnu')
    fermi = dos_checks(data / 'silicon.dos')['metrics']['dos_fermi_ev']
    return {'fermi_ev': fermi, 'path_sampled_indirect_gap_ev': metrics['path_gap_ev'],
            'path_sampled_direct_gap_ev': metrics['direct_path_gap_ev'],
            'sampling': manifest['sampling'], 'band_count': metrics['bands'],
            'kpoint_count': metrics['kpoints'], 'gap_source': 'QE bands XML, levels 4 and 5'}


def verify_pwtk_executable(log: str, path: str, cid: str) -> None:
    # Tcl auto_execok returns a one-element list. PWTK prints that list,
    # including braces around e.g. "/Volumes/My Disk/QE/bin/pw.x".
    paths = re.findall(r'^[ \t]*Executable:[ \t]+(.+?)[ \t]*$', log, re.M)
    require(paths == [path] or paths == ['{' + path + '}'],
            'BINARY_MISMATCH', f'PWTK executable not confirmed for {cid}')


def stage_identities(root: Path, engine: str) -> dict:
    """Bind the QE programs and MPI layout to the six engine-driven cases."""
    cases = {case['case']: case for case in read(root, 'summary.json')['cases']}
    stages = {}
    for cid in ENGINE_STAGES:
        require(cid in cases, 'CAMPAIGN_MISMATCH', f'Missing stage {cid}')
        case = cases[cid]
        invocation = read(root, case['evidence'] + '/manifest.json')
        meta = invocation['metadata']
        require(meta.get('engine') == engine, 'ENGINE_MISMATCH', f'Incorrect engine for {cid}')
        digest, path = meta.get('qe_executable_sha256'), meta.get('qe_executable')
        require(isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest) and path,
                'BINARY_MISMATCH', f'Missing QE identity for {engine} {cid}')
        if engine == 'manual':
            require(path in (invocation.get('command') or []) and
                    invocation.get('executables', {}).get(path) == digest,
                    'BINARY_MISMATCH', f'Manual command differs from recorded QE program for {cid}')
        else:
            # The PWTK command invokes a Tcl script. Its own log records the QE path.
            log = checked_file(root, case['evidence'] + '/stdout.log').read_text(errors='replace')
            verify_pwtk_executable(log, path, cid)
        requested = meta.get('requested_ranks')
        observed = case['metrics'].get('observed_ranks')
        require(type(requested) is int and type(observed) is int and requested == observed > 0,
                'MPI_RANK_MISMATCH', f'Missing or inconsistent ranks for {engine} {cid}')
        stages[cid] = {'qe_executable_sha256': digest, 'ranks': observed}
    return stages


def check_pair(manual: Path, other: Path, a: dict, b: dict) -> dict:
    require(manual.resolve() != other.resolve(), 'RUN_IDENTITY', 'Cannot compare a run with itself')
    require(a.get('engine') == 'manual' and b.get('engine') == 'pwtk',
            'ENGINE_MISMATCH', 'Expected manual and PWTK datasets, in that order')
    require(a.get('run_id') and b.get('run_id') and a['run_id'] != b['run_id'],
            'RUN_IDENTITY', 'Use two distinct v2 workflow runs with recorded run IDs')
    require(a.get('schema') == b.get('schema') == 2 and a.get('settings') == b.get('settings') and
            a.get('settings', {}).get('fixture') == silicon_contract()['id'],
            'PHYSICS_MISMATCH', 'Workflow revision, inputs, UPF, grids, bands, or broadening differ')
    evidence = {}
    for root, manifest, allowed in [(manual, a, {'core', 'silicon-manual'}), (other, b, {'silicon-pwtk'})]:
        require(read(root, 'ownership.json')['id'] == manifest['run_id'],
                'RUN_IDENTITY', 'Dataset and campaign ownership identifiers differ')
        report = inspect_run(root)
        require(report['complete'] and report['profile'] in allowed, 'CAMPAIGN_MISMATCH',
                f'Missing or inconsistent {manifest["engine"]} workflow evidence')
        evidence[manifest['engine']] = {'run_id': manifest['run_id'],
                                        'stages': stage_identities(root, manifest['engine']),
                                        'dataset_sha256': sha256(root / 'dataset.json'),
                                        'summary_sha256': sha256(root / 'summary.json')}
    for cid in ENGINE_STAGES:
        left, right = (evidence[e]['stages'][cid] for e in ('manual', 'pwtk'))
        require(left['qe_executable_sha256'] == right['qe_executable_sha256'],
                'BINARY_MISMATCH', f'Use the same QE executable for {cid}')
        require(left['ranks'] == right['ranks'], 'MPI_RANK_MISMATCH', f'Use the same ranks for {cid}')
    return {'metrics': evidence}


def compare_bands(a: Path, b: Path, atol: float) -> dict:
    # Each plotting table is checked against its own XML to print precision.
    # Comparing rounded values between engines could hide or invent differences.
    (left, x), (right, y) = (band_spectrum(d / 'silicon.bands.xml', d / 'silicon.bands.dat.gnu')
                            for d in (a, b))
    keys = ('path_gap_ev', 'direct_path_gap_ev')
    return {'metrics': {'xml_levels_compared': left['bands'] * left['kpoints']},
            'assertions': [
                dict(compare_arrays(x, y, atol=atol), name='max_xml_level_difference_ev', units='eV'),
                dict(compare_arrays([[0, left[k]] for k in keys], [[0, right[k]] for k in keys],
                                    atol=atol), name='max_xml_gap_difference_ev', units='eV')]}


def compare_dos(a: Path, b: Path, atol: float) -> dict:
    # EFermi is in the comment header and is absent from the numerical table.
    left, right = dos_checks(a), dos_checks(b)
    assertions = [dict(item, name=engine + '.' + item['name'])
                  for engine, checks in [('manual', left), ('pwtk', right)]
                  for item in checks['assertions']]
    assertions.append(scalar_assertion('dos_fermi_pair', right['metrics']['dos_fermi_ev'],
                                       left['metrics']['dos_fermi_ev'], atol, units='eV'))
    assertions.append(dict(compare_arrays(read_table(a), read_table(b), atol=atol), name='silicon.dos'))
    return {'assertions': assertions}


def compare_runs(manual: Path, other: Path, out_dir: Path | None, spectral_atol: float = MAX_ATOL,
                 band_atol: float = MAX_ATOL) -> int:
    campaign = Campaign(out_dir, ['settings', 'bands', 'dos', 'pdos'], profile='dataset-comparison')
    try:
        def settings(log, work):
            for value in (spectral_atol, band_atol):
                if not math.isfinite(value) or not 0 <= value <= MAX_ATOL:
                    raise ValidationError('CONFIG_TOLERANCE',
                                          f'Use comparison tolerances between 0 and {MAX_ATOL}', 'ERROR')
            return check_pair(manual, other, dataset(manual), dataset(other))

        result = campaign.case('settings', None, validator=settings)
        blocked = 'Distinct matching workflows are required' if result['state'] != 'PASS' else None

        def bands(log, work):
            return compare_bands(manual / 'data', other / 'data', band_atol)

        def dos(log, work):
            return compare_dos(manual / 'data/silicon.dos', other / 'data/silicon.dos', spectral_atol)

        def pdos(log, work):
            names = [{p.name for p in (base / 'data').glob('silicon.pdos_*')}
                     for base in (manual, other)]
            require(names[0] and names[0] == names[1], 'PDOS_COVERAGE', 'Different PDOS file sets')
            # Recheck retained v2 tables even if the earlier run predates these bounds.
            assertions = []
            for engine, base in [('manual', manual), ('pwtk', other)]:
                checks = pdos_checks(base / 'data')
                assertions.extend(dict(a, name=engine + '.' + a['name']) for a in checks['assertions'])
            for name in sorted(names[0]):
                rows = [read_table(base / 'data' / name) for base in (manual, other)]
                assertions.append(dict(compare_arrays(*rows, atol=spectral_atol), name=name))
            return {'assertions': assertions}

        campaign.case('bands', None, validator=bands, blocked=blocked)
        campaign.case('dos', None, validator=dos, blocked=blocked)
        campaign.case('pdos', None, validator=pdos, blocked=blocked)
    finally:
        rc = campaign.finish()
    return rc
