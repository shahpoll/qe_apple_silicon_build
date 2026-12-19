#!/usr/bin/env python3
"""Compare distinct successful core runs with recorded OpenBLAS and Accelerate linkage."""
import argparse
from pathlib import Path
import re

from qe_validation.analysis import dataset, stage_identities
from qe_validation.bands import silicon_contract
from qe_validation.core import Campaign, scalar_assertion, sha256
from qe_validation.evidence import checked_file, inspect_run, read, require


BUDGETS = {'total_energy_ry': 1e-7, 'fermi_ev': 1e-4,
           'integrated_charge_electrons': 1e-5, 'dos_fermi_ev': 1e-4}
PRODUCERS = {'pw_scf': 'pw.x', 'pw_bands': 'pw.x', 'pw_nscf': 'pw.x', 'pw_scf_ph': 'pw.x',
             'upstream_seed': 'pw.x', 'dos': 'dos.x', 'pp_charge': 'pp.x', 'ph_gamma': 'ph.x',
             'ph_grid': 'ph.x', 'q2r_ifc': 'q2r.x', 'matdyn_gamma': 'matdyn.x',
             'bands_post': 'bands.x', 'projwfc': 'projwfc.x'}


def backend_name(binary: dict) -> str:
    """Classify direct imports, independent of labels or installation paths."""
    matches = set()
    for dep in binary.get('dependencies', []):
        name = dep['install_name']
        if re.fullmatch(r'libopenblas(?:\.\d+)*\.dylib', Path(name).name):
            matches.add('openblas')
        elif '/Accelerate.framework/' in name and Path(name).name == 'Accelerate':
            matches.add('accelerate')
    require(len(matches) == 1, 'BACKEND_UNVERIFIED', 'Missing or ambiguous direct numerical backend')
    return matches.pop()


def producer_identities(root: Path, cases: dict, inventory: dict) -> tuple[str, dict]:
    """Bind every numerical stage, including phonon parents, to the sealed inventory."""
    require(PRODUCERS.keys() <= cases.keys(), 'COVERAGE_MISMATCH', 'Missing core calculation stages')
    backends, hashes = set(), {}
    for cid, case in cases.items():
        if cid in ('linkage', 'reference_and_peer_agreement'):
            require(not (BUDGETS.keys() | {'frequencies_cm1'}) & case['metrics'].keys(),
                    'COVERAGE_MISMATCH', f'Unexpected numerical producer {cid}')
            continue
        program = 'pw.x' if re.fullmatch(r'scf_(rank|repeat)_\d+', cid) else PRODUCERS.get(cid)
        require(program in inventory, 'BACKEND_UNVERIFIED', f'Missing linkage for {cid}')
        inspected = inventory[program]
        path = inspected.get('executable')
        binary = inspected.get('closure', {}).get(path, {})
        digest = binary.get('sha256')
        invocation = read(root, case['evidence'] + '/manifest.json')
        require(isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest)
                and path in (invocation.get('command') or [])
                and invocation.get('executables', {}).get(path) == digest,
                'BINARY_MISMATCH', f'Inspected {program} differs from the invocation for {cid}')
        if program not in hashes:
            hashes[program] = digest
            backends.add(backend_name(binary))
    require(len(backends) == 1, 'BACKEND_MISMATCH', 'Mixed numerical backends within a single suite')
    return backends.pop(), hashes


def core_run(root: Path) -> tuple[dict, dict, dict]:
    report = inspect_run(root)
    require(report['profile'] == 'core' and report['complete'], 'PREREQUISITE_FAILED',
            'Both inputs must be complete core campaigns with intact evidence')
    data = dataset(root)
    require(data.get('schema') == 2 and data.get('engine') == 'manual' and
            data.get('settings', {}).get('fixture') == silicon_contract()['id'],
            'PHYSICS_MISMATCH', 'Use current manual core datasets')
    require(data.get('run_id') and data['run_id'] == read(root, 'ownership.json')['id'],
            'RUN_IDENTITY', 'Missing or inconsistent run identity')
    cases = {c['case']: c for c in read(root, 'summary.json')['cases']}
    link = cases.get('linkage', {})
    digest = link.get('metrics', {}).get('suite_manifest_sha256')
    require(digest, 'BACKEND_UNVERIFIED', 'Rerun core check to capture the linkage inventory hash')
    name = link['evidence'] + '/work/suite-manifest.json'
    require(sha256(checked_file(root, name)) == digest, 'BACKEND_UNVERIFIED', 'Linkage inventory changed')
    stage_identities(root, 'manual')
    backend, hashes = producer_identities(root, cases, read(root, name))
    identity = {'run_id': data['run_id'], 'backend': backend, 'producer_sha256': hashes,
                'pw_sha256': hashes['pw.x'], 'summary_sha256': sha256(root / 'summary.json'),
                'suite_manifest_sha256': digest}
    return identity, data['settings'], {k: v['metrics'] for k, v in cases.items()}


def compare(left: Path, right: Path) -> dict:
    require(left.resolve() != right.resolve(), 'RUN_IDENTITY', 'Cannot compare a run with itself')
    a, settings_a, x = core_run(left)
    b, settings_b, y = core_run(right)
    require(a['run_id'] != b['run_id'], 'RUN_IDENTITY', 'Use two independent run directories')
    require(a['backend'] != b['backend'] and
            all(digest != b['producer_sha256'][program] for program, digest in a['producer_sha256'].items()),
            'BACKEND_MISMATCH', 'Require distinct OpenBLAS and Accelerate builds')
    require(settings_a == settings_b, 'PHYSICS_MISMATCH', 'Core workflow settings differ')
    require(x.keys() == y.keys(), 'COVERAGE_MISMATCH', 'Backend case inventories differ')
    assertions = []
    for case, l in x.items():
        r = y[case]
        require(l.get('observed_ranks') == r.get('observed_ranks'), 'MPI_RANK_MISMATCH', case)
        for key, budget in BUDGETS.items():
            require((key in l) == (key in r), 'METRIC_COVERAGE', f'{case}.{key}')
            if key in l:
                assertions.append(scalar_assertion(f'{case}.{key}', r[key], l[key], budget))
        if 'frequencies_cm1' in l or 'frequencies_cm1' in r:
            u, v = l.get('frequencies_cm1', []), r.get('frequencies_cm1', [])
            require(len(u) == len(v) == 6 and l.get('asr') == r.get('asr'),
                    'ARTIFACT_SHAPE', f'Phonon dimensions or ASR differ for {case}')
            assertions.extend(scalar_assertion(f'{case}.mode[{i}]', actual, ref, 0.01, units='cm^-1')
                              for i, (ref, actual) in enumerate(zip(u, v)))
    require(assertions, 'METRIC_COVERAGE', 'No comparable numerical measurements')
    return {'assertions': assertions,
            'metrics': {'left': a, 'right': b, 'compared_observables': len(assertions),
                        'scope': 'Matched core fixtures with distinct direct BLAS linkage for each program'}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('--left', '--right', '--out-dir'):
        parser.add_argument(option, type=Path, required=True)
    args = parser.parse_args(argv)
    campaign = Campaign(args.out_dir, ['cross_backend'], profile='cross-backend-core-reference')
    try:
        campaign.case('cross_backend', None, validator=lambda *_: compare(args.left, args.right),
                      metadata={'left': str(args.left.resolve()), 'right': str(args.right.resolve())})
    finally:
        rc = campaign.finish()
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
