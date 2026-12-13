"""The selected suite, numerical evidence and installation must agree."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from qe_validation import core, evidence, install


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.legacy = self.home / 'opt/qe-7.5/bin'
        self.active = self.home / '.local/share/qe/current/bin'
        self.run_dir = self.home / 'results'
        env = patch.dict(os.environ, {'HOME': str(self.home), 'PATH': os.defpath}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def make_suite(self, path):
        if path == self.active:
            release = path.parents[1]/'releases/test'
            release.mkdir(parents=True)
            path.parent.symlink_to('releases/test')
        path.mkdir(parents=True)
        pw = path / 'pw.x'
        pw.write_text('#!/bin/sh\nexit 1\n')
        pw.chmod(0o755)
        if path == self.active:
            core.write_json(path.parent/'release.json', dict(schema=1, profile='core',
                            source={'root':'q-e-qe-7.5'}, binary_sha256={'pw.x':core.sha256(pw)}))
        return path

    def test_active_outranks_legacy_and_path(self):
        self.make_suite(self.legacy)
        self.make_suite(self.active)
        os.environ['PATH'] = str(self.legacy)
        self.assertEqual(core.select_suite(), self.active.resolve())
        self.assertEqual(core.select_suite(self.legacy), self.legacy)

    def test_broken_current_never_selects_an_old_version(self):
        self.make_suite(self.legacy)
        self.active.parent.mkdir(parents=True)
        with self.assertRaises(core.ValidationError) as ctx:
            core.select_suite()
        self.assertEqual(ctx.exception.reason, 'ACTIVE_SUITE_MISSING')

    def test_ambiguous_implicit_selection(self):
        self.make_suite(self.legacy)
        os.environ['PATH'] = str(self.make_suite(self.home/'different/bin'))
        with self.assertRaises(core.ValidationError) as ctx:
            core.select_suite()
        self.assertEqual(ctx.exception.reason, 'PATH_AMBIGUOUS')

    def test_binary_identity_is_checked(self):
        self.make_suite(self.active)
        (self.active.parent/'release.json').write_text('{"binary_sha256":{"pw.x":"bad"}}')
        with self.assertRaises(core.ValidationError) as ctx:
            core.select_suite()
        self.assertEqual(ctx.exception.reason, 'BINARY_DRIFT')

    def test_internal_qualification_drops_only_selectors(self):
        self.run_dir.mkdir()
        env = dict(QE_BIN_PATH=str(self.legacy), QE_PW_BIN=str(self.legacy/'pw.x'), QE_MPI_LAUNCHER='/mpi')
        with patch.dict(os.environ, env), patch.object(install.subprocess, 'run') as run, \
                patch.object(install, 'activate', return_value={'state': 'PASS'}):
            run.return_value = subprocess.CompletedProcess([], 0)
            self.assertEqual(install.finish_install(self.run_dir, self.active.parent, self.home, True), 0)
            argv = run.call_args.args[0]
            self.assertEqual(argv[argv.index('--qe-bin') + 1], str(self.active))
            child = run.call_args.kwargs['env']
            self.assertNotIn('QE_BIN_PATH', child)
            self.assertNotIn('QE_PW_BIN', child)
            self.assertEqual(child['QE_MPI_LAUNCHER'], '/mpi')
            self.assertEqual(os.environ['QE_BIN_PATH'], str(self.legacy))

    def create_run(self, workflow=False):
        profile = 'silicon-manual' if workflow else 'build-core'
        c = core.Campaign(self.run_dir, ['sample' if workflow else 'suite_manifest'], profile=profile)
        if workflow:
            c.case('sample', None, validator=lambda *_: {})
            for name, path in [('dataset', 'data'), ('workflow-artifacts', 'work/silicon')]:
                directory = self.run_dir / path
                directory.mkdir()
                (directory / 'file').write_text('original')
                core.write_json(self.run_dir / (name + '.json'),
                                dict(state='PASS', schema=2, engine='manual',
                                     run_id=evidence.read(self.run_dir,'ownership.json')['id'],
                                     artifacts=core.tree_manifest(directory)))
        else:
            def inventory(log, work):
                path = work/'suite.json'
                core.write_json(path, {'pw.x': {'sha256': 'test'}})
                return {'metrics': {'programs': 1, 'suite_manifest_sha256': core.sha256(path)}}
            c.case('suite_manifest', None, validator=inventory)
            for name in ('resources.json', 'toolchain.json'):
                core.write_json(self.run_dir/name, {'fixture': True})
            core.write_json(self.run_dir/'candidate.json', dict(path=str(self.active.parent),
                                                              activation_requested=True))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c.finish(), 0)

    def test_missing_activation_is_incomplete_after_green_build(self):
        self.create_run()
        self.assertFalse(evidence.inspect_run(self.run_dir)['complete'])
        with patch.object(install.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)), \
                patch.object(install, 'activate') as activate:
            self.assertEqual(install.finish_install(self.run_dir, self.active.parent, self.home, True), 1)
            activate.assert_not_called()
        report = evidence.inspect_run(self.run_dir)
        self.assertFalse(report['complete'])
        self.assertEqual('QUALIFICATION_FAILED', report['installation']['activation'])

    def test_activation_error_leaves_receipt(self):
        self.create_run()
        with patch.object(install.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)), \
                patch.object(install, 'activate', side_effect=core.ValidationError('DRIFT', 'changed')):
            with self.assertRaises(core.ValidationError):
                install.finish_install(self.run_dir, self.active.parent, self.home, True)
        self.assertEqual('ACTIVATION_FAILED', evidence.inspect_run(self.run_dir)['installation']['activation'])

    def test_status_rejects_missing_work_data_source_and_manifests(self):
        self.create_run(workflow=True)
        self.assertTrue(evidence.inspect_run(self.run_dir)['complete'])
        for relative in ('data/file', 'source/inputs/Si.scf.in', 'work/silicon/file', 'dataset.json',
                         'workflow-artifacts.json'):
            with self.subTest(relative=relative):
                file = self.run_dir/relative
                original = file.read_bytes()
                file.unlink()
                with self.assertRaises(core.ValidationError):
                    evidence.inspect_run(self.run_dir)
                file.write_bytes(original)
        self.assertTrue(evidence.inspect_run(self.run_dir)['complete'])

    def test_status_detects_tampered_terminal_record(self):
        self.create_run(workflow=True)
        path = self.run_dir/'cases/sample/attempt-001/result.json'
        path.write_text('{}')
        self.assertFalse(evidence.inspect_run(self.run_dir)['complete'])

    def test_status_handles_malformed_inputs(self):
        self.run_dir.mkdir()
        (self.run_dir/'campaign.json').write_text('{')
        check = subprocess.run([sys.executable, '-B', str(core.ROOT/'scripts/status.py'), str(self.run_dir)],
                               capture_output=True, text=True)
        self.assertEqual(check.returncode, 2)
        self.assertFalse(json.loads(check.stdout)['complete'])
        self.assertNotIn('Traceback', check.stderr)

    def test_managed_postprocessor_must_match(self):
        self.make_suite(self.active)
        record = {'binary_sha256': {'pw.x': core.sha256(self.active/'pw.x'), 'ph.x': 'bad'}}
        core.write_json(self.active.parent/'release.json', record)
        (self.active/'ph.x').write_bytes((self.active/'pw.x').read_bytes())
        (self.active/'ph.x').chmod(0o755)
        with self.assertRaises(core.ValidationError) as ctx:
            core.executable(core.select_suite(), 'ph.x')
        self.assertEqual(ctx.exception.reason, 'BINARY_DRIFT')

    def test_launcher_name_is_resolved_like_doctor(self):
        with patch.dict(os.environ, QE_MPI_LAUNCHER='echo'):
            launch = core.mpi_command(Path('/unused/pw.x'), [], 2)
        self.assertEqual(Path(launch[0]).name, 'echo')
        self.assertTrue(Path(launch[0]).is_absolute())

    def test_workstation_manifest_cannot_bypass_qualification(self):
        release = self.home/'releases/test'
        release.mkdir(parents=True)
        self.run_dir.mkdir()
        core.write_json(release/'release.json', dict(profile='workstation'))
        core.write_json(self.run_dir/'summary.json', dict(state='PASS', cases=[]))
        core.write_json(self.run_dir/'campaign.json', dict(suite=str(release/'bin'),
                                                         profile='comprehensive', expected_cases=[]))
        core.write_json(self.run_dir/'review.json', dict(independent_review_accepted=True))
        with self.assertRaises(core.ValidationError) as ctx:
            install.activate(self.home, release, self.run_dir/'summary.json')
        self.assertEqual(ctx.exception.reason, 'QUALIFICATION_SCOPE')
        self.assertFalse((self.home/'current').is_symlink())

    def test_history_failure_restores_previous_link_and_record(self):
        new = self.home/'releases/new'
        old = self.home/'releases/old'
        new.mkdir(parents=True)
        self.make_suite(old/'bin')
        core.write_json(old/'release.json', dict(schema=1, source={'root': 'q-e-qe-7.5'},
                        profile='core', binary_sha256={'pw.x': core.sha256(old/'bin/pw.x')}))
        report = self.home/'summary.json'
        report.write_text('{}')
        log = self.home/'activation-history.jsonl'
        original = json.dumps(dict(state='PASS', candidate=str(old), previous=None,
                                   qualification=str(report), qualification_sha256=core.sha256(report),
                                   utc=core.utc())) + '\n'
        log.write_text(original)
        current = self.home/'current'
        with patch.object(install.os, 'fsync', side_effect=OSError('test write failure')):
            for previous in (False, True):
                if previous:
                    current.symlink_to('releases/old')
                with self.assertRaises(OSError):
                    install.switch_current(self.home, new, report)
                self.assertEqual(current.is_symlink(), previous)
                if previous:
                    self.assertEqual(current.resolve(), old)
                self.assertEqual(log.read_text(), original)
                self.assertFalse(list(self.home.glob('.current-*')))

    def test_missing_activation_inputs_are_reported_cleanly(self):
        check = subprocess.run([sys.executable, '-B', str(core.ROOT/'scripts/activate_qe.py'),
                                '--install-prefix', str(self.home), '--release', str(self.home/'releases/bad'),
                                '--qualification', str(self.home/'summary.json')], capture_output=True, text=True)
        self.assertEqual(check.returncode, 2)
        self.assertEqual(json.loads(check.stderr)['reason'], 'ACTIVATION_INPUT')

    def test_inconsistent_summary_count_is_incomplete(self):
        self.create_run(workflow=True)
        file = self.run_dir/'summary.json'
        summary = json.loads(file.read_text())
        summary['counts']['PASS'] = 0
        core.write_json(file, summary)
        self.assertFalse(evidence.inspect_run(self.run_dir)['complete'])
