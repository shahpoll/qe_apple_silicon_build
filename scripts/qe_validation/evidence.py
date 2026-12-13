"""Read-only verification shared by status and release activation."""
from __future__ import annotations

import json
from pathlib import Path
import re

from .core import VALIDATION_REVISION, ValidationError, sha256, tree_manifest

WORKFLOWS = {'core', 'silicon-manual', 'silicon-pwtk'}


def result_files(root: Path) -> dict[str, str]:
    files = ['campaign.json', 'environment.json', 'dataset.json', 'workflow-artifacts.json',
             'convergence-contract.json', 'convergence-results.json', 'toolchain.json',
             'candidate.json', 'resources.json', 'sources.json', 'physical-contract.json', 'ownership.json',
             'catalog.json']
    return {name: sha256(root / name) for name in files if (root / name).is_file()}


def require(valid, reason, detail):
    if not valid:
        raise ValidationError(reason, str(detail), 'BLOCKED')


def checked_file(root: Path, name: str) -> Path:
    path = root / name
    require(path.is_file() and path.resolve().is_relative_to(root.resolve()) and not path.is_symlink(),
            'EVIDENCE_MISSING', path)
    return path


def read(root: Path, name: str):
    return json.loads(checked_file(root, name).read_text())


def verify_files(base: Path, hashes: dict):
    require(base.is_dir() and not base.is_symlink(), 'EVIDENCE_MISSING', base)
    for name, digest in hashes.items():
        require(sha256(checked_file(base, name)) == digest, 'EVIDENCE_HASH_MISMATCH', base / name)


def verify_outputs(root: Path, campaign: dict, summary: dict):
    """Check retained data, sources and workflow scratch against captured hashes."""
    revision = campaign.get('validation_revision')
    current = revision == VALIDATION_REVISION
    seals = summary.get('result_files', {})
    verify_files(root, seals)
    # Older archives retain the checks that were defined when they were made.
    if current or revision == 2:
        required = {'campaign.json', 'environment.json', 'ownership.json'}
        if campaign['profile'] in WORKFLOWS:
            required.update(('workflow-artifacts.json', 'dataset.json'))
        if campaign['profile'] == 'finite-difference-physical-consistency':
            required.add('physical-contract.json')
        if campaign['profile'] == 'silicon-observable-convergence':
            required.update(('convergence-contract.json', 'convergence-results.json'))
        if current and campaign['profile'] == 'upstream-selected-families':
            required.add('catalog.json')
        if current and campaign['profile'].startswith('build-'):
            required.update(('candidate.json', 'toolchain.json', 'resources.json'))
            require('suite_manifest' in campaign['expected_cases'], 'SUITE_INVENTORY', root)
        require(required <= seals.keys(), 'EVIDENCE_UNSEALED', sorted(required - seals.keys()))
        if current and campaign['profile'] == 'upstream-selected-families':
            catalog = read(root, 'catalog.json')
            require([entry['case'] for entry in catalog['cases']] == campaign['expected_cases'],
                    'CATALOG_INVENTORY', root)
        for case in summary['cases']:
            if current and campaign['profile'] == 'upstream-neb-xspectra':
                table = {'neb_reference': 'H2+H.dat', 'xspectra_response': 'xanes.dat'}.get(case['case'])
                if table:
                    require(table in case['artifacts'], 'EXAMPLE_DATA_MISSING', table)
            if case['case'] == 'linkage':
                verify_files(root / case['evidence'] / 'work',
                             {'suite-manifest.json': case['metrics'].get('suite_manifest_sha256')})
            if current and case['case'] == 'suite_manifest':
                work = root / case['evidence'] / 'work'
                verify_files(work, {'suite.json': case['metrics'].get('suite_manifest_sha256')})
                inventory = read(work, 'suite.json')
                require(isinstance(inventory, dict) and inventory and
                        len(inventory) == case['metrics'].get('programs'),
                        'SUITE_INVENTORY', 'Missing or inconsistent build inventory')
    files = campaign['source']['files']
    require(files, 'SOURCE_INVENTORY', 'No source files recorded')
    verify_files(root / 'source', files)
    if campaign['profile'] in WORKFLOWS:
        dataset = read(root, 'dataset.json')
        if current or revision == 2:
            engine = 'pwtk' if campaign['profile'] == 'silicon-pwtk' else 'manual'
            require(dataset.get('schema') == 2 and dataset.get('engine') == engine and
                    dataset.get('run_id') == read(root, 'ownership.json')['id'],
                    'DATASET_IDENTITY', root)
        data = root / 'data'
        require(dataset['state'] == 'PASS' and dataset['artifacts'], 'DATASET_INCOMPLETE', data)
        require(not data.is_symlink() and dataset['artifacts'] == tree_manifest(data),
                'DATASET_DRIFT', data)
        workflow = read(root, 'workflow-artifacts.json')
        # Absolute historical paths may refer to a different machine. Only
        # inspect the owned copy under this run, even after moving evidence.
        work = root / 'work' / 'silicon'
        require(workflow['artifacts'] and not work.parent.is_symlink(), 'WORK_INVENTORY', work)
        verify_files(work, workflow['artifacts'])
    if campaign['profile'] == 'silicon-observable-convergence':
        measurements = read(root, 'convergence-results.json')['measurements']
        for case in summary['cases']:
            if case['case'].endswith('_post'):
                name = case['case'][:-5]
                m = case['metrics']
                require(name in measurements and re.fullmatch(r'[A-Za-z0-9_-]+', name),
                        'SCAN_INCOMPLETE', name)
                for key, rel in [('bands_xml_sha256', 'tmp/silicon.save/data-file-schema.xml'),
                                 ('bands_gnu_sha256', 'silicon.bands.dat.gnu')]:
                    if key in m:
                        verify_files(root / 'work' / name, {rel: m[key]})


def verify_summary(root: Path, manifest: dict, summary: dict) -> dict:
    """Apply the same checks before writing a passing result and on later inspection."""
    expected = manifest['expected_cases']
    require(expected and len(expected) == len(set(expected)) and
            all(re.fullmatch(r'[A-Za-z0-9_.-]+', cid) and cid not in {'.','..'} for cid in expected),
            'CASE_INVENTORY', 'Missing, duplicate or invalid case IDs')
    cases = summary.get('cases', [])
    by_id = {case['case']: case for case in cases}
    report = {'run': str(root), 'profile': manifest['profile'], 'complete': False, 'cases': []}
    for cid in expected:
        name = f'cases/{cid}/case-result.json'
        if not (root/name).is_file():
            report['cases'].append({'case': cid, 'state': 'INTERRUPTED_OR_NOT_RUN'})
            continue
        case = read(root, name)
        try:
            require(case['case'] == cid and case['evidence'] == f"cases/{cid}/{case['attempt']}" and
                    re.fullmatch(r'attempt-\d+', case['attempt']), 'CASE_BOUNDARY', cid)
            attempt = root / case['evidence']
            require(attempt.resolve().is_relative_to(root) and
                    read(attempt, 'result.json') == case == by_id.get(cid), 'CASE_DRIFT', cid)
            require('manifest.json' in case['artifacts'], 'MANIFEST_MISSING', cid)
            verify_files(attempt, case['artifacts'])
            invocation = read(attempt, 'manifest.json')
            require(invocation['case'] == cid and invocation['attempt'] == case['attempt'],
                    'CASE_DRIFT', cid)
            if case['state'] == 'PASS':
                require(all(a.get('passed') is True for a in case['assertions']),
                        'ASSERTION_FAILED', cid)
                if invocation.get('command'):
                    require({'stdout.log', 'stderr.log'} <= case['artifacts'].keys(),
                            'LOG_MISSING', cid)
            report['cases'].append({'case': cid, 'state': case['state'], 'reasons': case['reasons']})
        except ValidationError as error:
            report['cases'].append({'case': cid, 'state': 'EVIDENCE_INVALID', 'reason': error.reason})
    complete = (summary.get('state') == 'PASS' and len(cases) == len(expected) and
                summary.get('expected_count') == len(expected) and
                summary.get('counts', {}).get('PASS') == len(expected) and
                all(case['state'] == 'PASS' for case in report['cases']))
    if complete:
        verify_outputs(root, manifest, summary)
    report['complete'] = complete
    if 'evidence_error' in summary:
        report['evidence_error'] = summary['evidence_error']
    return report


def inspect_run(root: Path, *, include_install=True) -> dict:
    root = root.resolve()
    manifest = read(root, 'campaign.json')
    summary = read(root, 'summary.json') if (root/'summary.json').is_file() else {}
    report = verify_summary(root, manifest, summary)
    complete = report['complete']
    revision = manifest.get('validation_revision')
    current = revision == VALIDATION_REVISION
    if include_install and manifest['profile'].startswith('build-'):
        # A build can pass before automatic qualification or activation fails.
        candidate = read(root, 'candidate.json')
        if (root / 'install-result.json').exists():
            receipt = read(root, 'install-result.json')
            report['installation'] = receipt
            complete &= (receipt['state'] == 'PASS' and receipt['candidate'] == candidate['path']
                         and receipt['exit_code'] == 0 and receipt['activation'] ==
                         ('ACTIVATED' if candidate.get('activation_requested') else 'INACTIVE'))
            if candidate.get('activation_requested'):
                if complete:
                    activation = read(root, 'activation.json')
                    complete = (receipt['activation'] == 'ACTIVATED' and activation['state'] == 'PASS'
                                and activation['candidate'] == candidate['path']
                                and read(root/'qualification', 'campaign.json')['suite'] == str(Path(candidate['path'])/'bin')
                                and activation['qualification_sha256'] == sha256(root/'qualification/summary.json')
                                and inspect_run(root/'qualification', include_install=False)[
                                    'complete' if current else 'recorded_complete'])
        elif 'activation_requested' in candidate:
            complete = False
            report['installation'] = {'state': 'INTERRUPTED_OR_NOT_RUN'}
        else:
            report['installation'] = {'state': 'LEGACY_BUILD_ONLY'}
    report['recorded_complete'] = bool(complete)
    report['validation_revision'] = revision
    report['contract_status'] = ('CURRENT' if current else 'HISTORICAL'
                                 if revision in (None, 1, 2) else 'UNSUPPORTED')
    report['complete'] = bool(complete and current)
    if not current:
        report['note'] = 'Recorded results only. Rerun with current validators before qualification.'
    return report
