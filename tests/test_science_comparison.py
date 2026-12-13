"""Negative controls for workflow identity and backend comparisons without launching QE."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import compare_backends
from qe_validation import analysis, campaign, core
from qe_validation.evidence import read

OPENBLAS = '/opt/homebrew/opt/openblas/lib/libopenblas.0.dylib'
ACCELERATE = '/System/Library/Frameworks/Accelerate.framework/Versions/A/Accelerate'


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.left, self.right = self.root / 'left', self.root / 'right'

    def fixture(self, root, engine='manual', digest='a'*64, *, backend=None, pw_ranks=2):
        """Provide the subset of records consumed after general integrity verification."""
        (root / 'data').mkdir(parents=True, exist_ok=True)
        (root / 'data/sample').write_text('fixture')
        dataset = {'schema': 2, 'state': 'PASS', 'engine': engine, 'run_id': root.name,
                   'settings': {'fixture': analysis.silicon_contract()['id']},
                   'artifacts': core.tree_manifest(root / 'data')}
        core.write_json(root / 'ownership.json', {'id': root.name})
        core.write_json(root / 'dataset.json', dataset)
        cases = []
        producers = dict(compare_backends.PRODUCERS, scf_rank_2='pw.x', scf_repeat_0='pw.x')
        for cid, program in producers.items():
            ranks = pw_ranks if cid.startswith('pw_') else 1
            executable = '/bin/' + program
            path = 'cases/' + cid + '/attempt-001'
            (root / path).mkdir(parents=True, exist_ok=True)
            meta = {'engine': engine, 'requested_ranks': ranks, 'qe_executable': executable,
                    'qe_executable_sha256': digest}
            invocation = {'metadata': meta, 'executables': {executable: digest}, 'command': [executable]}
            core.write_json(root / path / 'manifest.json', invocation)
            (root / path / 'stdout.log').write_text(f'  Executable: {executable}\n')
            metrics = {'observed_ranks': ranks}
            if cid == 'pw_scf':
                metrics['total_energy_ry'] = -22.0
            if program in ('ph.x', 'matdyn.x'):
                metrics.update(frequencies_cm1=[0, 0, 0, 515, 515, 515],
                               asr='simple' if program == 'matdyn.x' else 'raw')
            cases.append({'case': cid, 'evidence': path, 'metrics': metrics})
        if backend:
            path = 'cases/linkage/attempt-001'
            inventory = root / path / 'work/suite-manifest.json'
            inventory.parent.mkdir(parents=True, exist_ok=True)
            links = {}
            for program in producers.values():
                executable = '/bin/' + program
                binary = {'sha256': digest, 'dependencies': [{'install_name': backend}]}
                links[program] = {'executable': executable, 'closure': {executable: binary}}
            core.write_json(inventory, links)
            cases.append({'case': 'linkage', 'evidence': path,
                          'metrics': {'suite_manifest_sha256': core.sha256(inventory)}})
        core.write_json(root / 'summary.json', {'cases': cases})
        return dataset

    def reject(self, reason, function, *args):
        with self.assertRaises(core.ValidationError) as caught:
            function(*args)
        self.assertEqual(caught.exception.reason, reason)

    def test_compare_requires_matching_binaries_and_observed_ranks(self):
        def status(root):
            return {'profile': 'core' if root == self.left else 'silicon-pwtk', 'complete': True}
        self.enterContext(patch.object(analysis, 'inspect_run', side_effect=status))
        left = self.fixture(self.left)
        right = self.fixture(self.right, 'pwtk')
        args = (self.left, self.right, left, right)
        self.assertIn('metrics', analysis.check_pair(*args))
        self.fixture(self.right, 'pwtk', digest='b'*64)
        self.reject('BINARY_MISMATCH', analysis.check_pair, *args)
        self.fixture(self.right, 'pwtk', pw_ranks=4)
        self.reject('MPI_RANK_MISMATCH', analysis.check_pair, *args)
        self.fixture(self.right, 'pwtk')
        name = 'cases/projwfc/attempt-001/manifest.json'
        manifest = read(self.right, name)
        manifest['metadata']['requested_ranks'] = 2
        core.write_json(self.right / name, manifest)
        self.reject('MPI_RANK_MISMATCH', analysis.check_pair, *args)
        del manifest['metadata']['qe_executable_sha256']
        core.write_json(self.right / name, manifest)
        self.reject('BINARY_MISMATCH', analysis.check_pair, *args)
        self.fixture(self.right, 'pwtk')
        (self.right / 'cases/dos/attempt-001/stdout.log').write_text('Executable: /another/dos.x\n')
        self.reject('BINARY_MISMATCH', analysis.check_pair, *args)

    def test_cannot_widen_or_disable_tolerances(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        for i, options in enumerate(({'band_atol': 1e-4}, {'spectral_atol': float('inf')},
                                     {'band_atol': -1}, {'spectral_atol': float('nan')})):
            out = self.root / f'run-{i}'
            self.assertEqual(analysis.compare_runs(self.left, self.right, out, **options), 2)
            summary = read(out, 'summary.json')
            self.assertEqual(summary['cases'][0]['reasons'], ['CONFIG_TOLERANCE'])
            self.assertEqual(summary['counts']['PASS'], 0)

    def test_pwtk_path_evidence_requires_exactly_one_program(self):
        path = '/Volumes/My Disk/QE/bin/pw.x'
        for value in (path, '{' + path + '}'):
            analysis.verify_pwtk_executable(f'  Executable: {value}\n', path, 'pw_scf')
        for value in ('', '{' + path + '} extra', path + '\nExecutable: ' + path, '{' + path + '}}'):
            self.reject('BINARY_MISMATCH', analysis.verify_pwtk_executable,
                        'Executable: ' + value + '\n', path, 'pw_scf')

    def test_dos_pair_compares_header_even_when_both_areas_pass(self):
        rows = ''.join(f'{-15 + i*.02:.3f} {int(1 <= i <= 400 or i > 1100):.3f} '
                       f'{.02 * (min(i, 400) + max(i - 1100, 0)):.4f}\n' for i in range(1751))
        self.left.write_text('# EFermi = 6.209 eV\n' + rows)
        self.right.write_text('# EFermi = 6.217 eV\n' + rows)
        result = analysis.compare_dos(self.left, self.right, analysis.MAX_ATOL)
        failures = [item for item in result['assertions'] if not item['passed']]
        self.assertEqual([item['name'] for item in failures], ['dos_fermi_pair'])
        self.assertAlmostEqual(failures[0]['delta'], .008)
        self.right.write_text(self.left.read_text())
        self.assertTrue(all(a['passed'] for a in
                            analysis.compare_dos(self.left, self.right, 0)['assertions']))

    @unittest.skipUnless(shutil.which('tclsh'), 'Optional Tcl interpreter unavailable')
    def test_pwtk_lookup_refuses_override_before_running(self):
        # Exercise the generated Tcl control flow without PWTK, MPI or a QE process.
        stub = """
namespace eval ::pwtk {
    namespace eval pwi {proc load_fromPWI {path} {}}
    proc bin_dir {dir} {set ::suite $dir}
    proc prefix {args} {}
    proc findExecutable {name} {
        if {[llength $::argv]} {return $::argv}
        return [list [file join $::suite $name]]
    }
    proc runPW {cid} {puts "ran $cid"}
}
"""
        suite = self.root / 'My $QE [suite] "test"'
        body = campaign.pwtk_script(suite, 'pw.x', suite/'pw.x', '/unused', 2, 'input.in', 'pw_scf')
        script = self.root / 'check.tcl'
        script.write_text(stub + body)
        for args in ([], ['/other/pw.x'], [str(suite/'pw.x'), 'unexpected']):
            result = subprocess.run([shutil.which('tclsh'), script, *args], cwd=self.root,
                                    capture_output=True, text=True, timeout=10)
            if args:
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('ran pw_scf', result.stdout)
                self.assertIn('BINARY_MISMATCH', result.stderr)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), 'ran pw_scf')

    def test_backend_requires_independent_run_and_measured_backend(self):
        self.enterContext(patch.object(compare_backends, 'inspect_run',
                                       return_value={'profile': 'core', 'complete': True}))
        compare = compare_backends.compare
        self.reject('RUN_IDENTITY', compare, self.left, self.left)
        self.fixture(self.left, backend=OPENBLAS)
        self.fixture(self.right, digest='b'*64)
        self.reject('BACKEND_UNVERIFIED', compare, self.left, self.right)
        self.fixture(self.right, digest='b'*64, backend=OPENBLAS)
        self.reject('BACKEND_MISMATCH', compare, self.left, self.right)
        self.fixture(self.right, digest='b'*64, backend=ACCELERATE)
        self.assertTrue(compare(self.left, self.right)['assertions'][0]['passed'])
        core.write_json(self.right / 'ownership.json', {'id': 'left'})
        data = read(self.right, 'dataset.json')
        core.write_json(self.right / 'dataset.json', dict(data, run_id='left'))
        self.reject('RUN_IDENTITY', compare, self.left, self.right)
        self.fixture(self.right, digest='b'*64, backend=ACCELERATE)
        (self.right / 'cases/linkage/attempt-001/work/suite-manifest.json').write_text('{}')
        self.reject('BACKEND_UNVERIFIED', compare, self.left, self.right)

    def test_backend_ambiguous_imports_block(self):
        for names in ([OPENBLAS, ACCELERATE], ['/openblas/libblas.dylib'], []):
            binary = {'dependencies': [{'install_name': name} for name in names]}
            self.reject('BACKEND_UNVERIFIED', compare_backends.backend_name, binary)

    def test_backend_requires_consistent_inventory_and_each_invocation_digest(self):
        self.fixture(self.left, backend=OPENBLAS)
        cases = {c['case']: c for c in read(self.left, 'summary.json')['cases']}
        links = read(self.left, 'cases/linkage/attempt-001/work/suite-manifest.json')
        args = (self.left, cases, links)
        identify = compare_backends.producer_identities
        self.assertEqual(identify(*args)[0], 'openblas')
        for program in ('ph.x', 'matdyn.x', 'pp.x', 'dos.x', 'q2r.x'):
            with self.subTest(program=program):
                binary = links[program]['closure']['/bin/' + program]
                with patch.dict(binary, dependencies=[{'install_name': ACCELERATE}]):
                    self.reject('BACKEND_MISMATCH', identify, *args)
                with patch.dict(binary, dependencies=[]):
                    self.reject('BACKEND_UNVERIFIED', identify, *args)
        for cid in ('ph_gamma', 'ph_grid', 'matdyn_gamma', 'dos', 'pp_charge',
                    'upstream_seed', 'scf_repeat_0', 'scf_rank_2'):
            with self.subTest(stage=cid):
                path = cases[cid]['evidence'] + '/manifest.json'
                manifest = read(self.left, path)
                core.write_json(self.left / path, dict(manifest,
                                executables={manifest['command'][0]: 'f' * 64}))
                self.reject('BINARY_MISMATCH', identify, *args)
                core.write_json(self.left / path, manifest)


if __name__ == '__main__':
    unittest.main()
