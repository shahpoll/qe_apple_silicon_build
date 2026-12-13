"""Offline activation controls using sealed synthetic cases and placeholder files."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import platform
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from qe_validation import core, evidence, install


PROGRAMS = {'bands_post': 'bands.x', 'dos': 'dos.x', 'projwfc': 'projwfc.x',
            'pp_charge': 'pp.x', 'ph_gamma': 'ph.x', 'ph_grid': 'ph.x',
            'q2r_ifc': 'q2r.x', 'matdyn_gamma': 'matdyn.x'}
CASES = ['linkage', 'reference_and_peer_agreement', 'upstream_seed', 'pw_scf', 'pw_scf_ph',
         'pw_bands', 'pw_nscf', *PROGRAMS, 'scf_rank_1', 'scf_rank_2', 'scf_rank_4',
         'scf_repeat_0', 'scf_repeat_1', 'scf_repeat_2']


def fake_process(command, cwd, attempt, *args):
    (attempt/'stdout.log').write_text('Synthetic process only')
    (attempt/'stderr.log').write_text('')
    return {'exit_code': 0, 'reason': None, 'detail': ''}


class QualificationIdentityTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.prefix = self.base/'QE'
        self.release = self.prefix/'releases/qe-7.5-openblas-1111111111'
        self.current = self.prefix/'current'
        self.history = self.prefix/'activation-history.jsonl'
        self.bin = self.release/'bin'
        self.bin.mkdir(parents=True)
        self.lib = self.base/'fixture.dylib'
        self.lib.write_text('A')
        # CMake installs more programs than the eight exercised by check.
        self.suite = {}
        for name in [*install.PROGRAMS['core'], 'extra.x']:
            exe = self.bin/name
            exe.write_text(name)
            exe.chmod(0o755)
            self.suite[name] = {'sha256': core.sha256(exe), 'linkage': self.inspect(exe)}
        self.manifest = dict(schema=1, source={'root': 'q-e-qe-7.5'}, profile='core',
                             toolchain={'platform': platform.platform()},
                             binary_sha256={n: v['sha256'] for n, v in self.suite.items()},
                             dependencies={n: {p: info['sha256'] for p, info in v['linkage']['closure'].items()}
                                           for n, v in self.suite.items()})
        core.write_json(self.release/'release.json', self.manifest)
        self.inspections = self.enterContext(patch.object(install, 'inspect_binary', side_effect=self.inspect))

    def inspect(self, exe, cache=None):
        return {'executable': str(exe), 'closure': {str(p): {'sha256': core.sha256(p)}
                                                   for p in (exe, self.lib)}}

    def qualify(self, name, *, changed_platform=False):
        root = self.base/name
        run = core.Campaign(root, CASES, self.bin, 'core')
        if changed_platform:
            env = evidence.read(root, 'environment.json')
            env['platform'] = 'different-platform'
            core.write_json(root/'environment.json', env)

        def linkage(log, work):
            inventory = {n: self.inspect(self.bin/n) for n in install.PROGRAMS['core']}
            path = work/'suite-manifest.json'
            core.write_json(path, inventory)
            return {'metrics': {'executables_inspected': len(inventory),
                                'suite_manifest_sha256': core.sha256(path)}}

        run.case('linkage', None, validator=linkage)
        with patch.object(core, 'run_process', side_effect=fake_process):
            for case in CASES[1:]:
                exe = str(self.bin/PROGRAMS.get(case, 'pw.x'))
                ranks = int(case[-1]) if case.startswith('scf_rank_') else 2
                command = ['stub-launcher', '-np', str(ranks), exe]
                if case == 'reference_and_peer_agreement':
                    command = None
                run.case(case, command, validator=lambda *_, n=ranks: {
                    'metrics': {'observed_ranks': n}, 'assertions': [{'passed': True}]})
        for subdir in ('data', 'work/silicon'):
            (root/subdir).mkdir()
            (root/subdir/'fixture').write_text('fixture')
        core.write_json(root/'workflow-artifacts.json', {'artifacts': core.tree_manifest(root/'work/silicon')})
        fixture = evidence.read(core.ROOT, 'profiles/silicon-workflow.json')['id']
        core.write_json(root/'dataset.json', dict(schema=2, state='PASS', engine='manual',
                        settings={'fixture': fixture}, run_id=evidence.read(root, 'ownership.json')['id'],
                        artifacts=core.tree_manifest(root/'data')))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run.finish(), 0)
        self.assertTrue(evidence.inspect_run(root)['complete'])
        return root/'summary.json'

    def blocked(self, reason, function, *args):
        with self.assertRaises(core.ValidationError) as error:
            function(*args)
        self.assertEqual(error.exception.reason, reason)
        self.assertEqual(error.exception.state, 'BLOCKED')

    def test_reverted_library_and_changed_platform_block_before_selection(self):
        self.lib.write_text('B')
        changed = self.qualify('changed')
        self.lib.write_text('A')
        platform_change = self.qualify('platform', changed_platform=True)
        self.blocked('QUALIFICATION_DEPENDENCY_DRIFT', install.activate, self.prefix, self.release, changed)
        self.blocked('QUALIFICATION_PLATFORM_DRIFT', install.activate, self.prefix, self.release, platform_change)
        self.inspections.assert_not_called()
        self.assertFalse(self.current.is_symlink())
        self.assertFalse(self.history.exists())

    def test_live_guard_and_complete_inventory_preserve_previous_selection(self):
        report = self.qualify('control')
        history = install.activate(self.prefix, self.release, report)
        self.assertEqual(history['state'], 'PASS')
        self.assertEqual(self.inspections.call_count, len(self.suite))
        previous = self.history.read_bytes(), self.current.lstat().st_ino
        self.lib.write_text('B')
        self.blocked('DEPENDENCY_DRIFT', install.activate, self.prefix, self.release, report)
        self.lib.write_text('A')
        (self.bin/'extra.x').rename(self.bin/'unexpected.x')
        self.blocked('RELEASE_INVENTORY', install.activate, self.prefix, self.release, report)
        self.assertEqual(previous, (self.history.read_bytes(), self.current.lstat().st_ino))
        self.assertEqual(self.current.resolve(), self.release)
        self.assertFalse((self.prefix/'.activation-lock').exists())

    def test_rewriting_manifest_cannot_hide_a_removed_program(self):
        report = self.qualify('before-removal')
        (self.bin/'extra.x').unlink()
        for key in ('binary_sha256', 'dependencies'):
            del self.manifest[key]['extra.x']
        core.write_json(self.release/'release.json', self.manifest)
        self.blocked('QUALIFICATION_RELEASE_DRIFT', install.activate, self.prefix, self.release, report)
        self.inspections.assert_not_called()
        self.assertFalse(self.current.is_symlink())
        self.assertFalse(self.history.exists())

    def test_all_core_linkage_paths_and_hashes_are_bound(self):
        for name in install.PROGRAMS['core']:
            with self.subTest(program=name):
                links = {n: self.inspect(self.bin/n) for n in install.PROGRAMS['core']}
                args = (install._verify_qualification_linkage, self.release, self.manifest, links)
                with patch.dict(links[name], executable='another/path'):
                    self.blocked('QUALIFICATION_BINARY_DRIFT', *args)
                with patch.dict(links[name]['closure'][str(self.bin/name)], sha256='0'*64):
                    self.blocked('QUALIFICATION_BINARY_DRIFT', *args)
                with patch.dict(links[name]['closure'][str(self.lib)], sha256='0'*64):
                    self.blocked('QUALIFICATION_DEPENDENCY_DRIFT', *args)
                del links[name]
                self.blocked('QUALIFICATION_COVERAGE', *args)

    def test_build_suite_metrics_seal_exact_release_inventory(self):
        result = install._record_suite(self.base, self.release, self.suite)
        self.assertEqual(result['metrics'], {'programs': len(self.suite),
                         'suite_manifest_sha256': core.sha256(self.base/'suite.json')})
        self.assertEqual(evidence.read(self.base, 'suite.json'), self.suite)
        with patch.dict(self.suite['extra.x'], sha256='0'*64):
            self.blocked('RELEASE_INVENTORY', install._record_suite, self.base, self.release, self.suite)
        del self.suite['extra.x']
        self.blocked('RELEASE_INVENTORY', install._record_suite, self.base, self.release, self.suite)
        self.assertEqual(core.sha256(self.base/'suite.json'), result['metrics']['suite_manifest_sha256'])
