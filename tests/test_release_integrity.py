"""Failure controls for portable runs, suite ownership and validation revisions."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from qe_validation import core, evidence, upstream


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        env = patch.dict(os.environ, {'HOME': str(self.home), 'PATH': os.defpath}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.root = self.home / 'run'

    def test_missing_linked_or_malformed_release_is_not_unmanaged(self):
        for prefix in [self.home / '.local/share/qe', self.home / 'custom']:
            release = prefix / 'releases/qe-7.5-openblas-0123456789'
            suite = release / 'bin'
            suite.mkdir(parents=True)
            (prefix / 'current').symlink_to(release)
            pw = suite / 'pw.x'
            pw.write_text('test')
            pw.chmod(0o755)
            record = release / 'release.json'
            valid = prefix / 'valid'
            core.write_json(valid, {'binary_sha256': {'pw.x': core.sha256(pw)}})
            for kind in ['missing', 'linked', 'bad']:
                with self.subTest(prefix=prefix, kind=kind):
                    if kind == 'linked':
                        record.symlink_to(valid)
                    if kind == 'bad':
                        record.unlink()
                        record.write_text('[]')
                    for selected in (suite, prefix/'current/bin'):
                        with self.assertRaises(core.ValidationError) as problem:
                            core.select_suite(selected)
                        self.assertEqual(problem.exception.reason, 'SUITE_MANIFEST')

    def test_serial_banner_requires_explicit_diagnostic(self):
        with self.assertRaises(core.ValidationError):
            core.observed_ranks('Serial version')
        self.assertEqual(core.observed_ranks('Serial version', direct=True), 1)
        self.assertEqual(core.observed_ranks('Parallel version (MPI), running on 1 processors'), 1)
        with self.assertRaises(core.ValidationError):
            core.observed_ranks('Serial version\nrunning on 1 processors', direct=True)

    def test_long_quoted_path_uses_retained_fixtures_and_relative_input(self):
        root = self.home / "O'Brien μ" / ('a'*120) / ('b'*120) / 'results'
        campaign = core.Campaign(root, ['seed', 'silicon'], profile='portable-path')
        for cid, template in [('seed', core.SEED_PP), ('silicon', core.SILICON_PP)]:
            result = campaign.case(cid, ['/bin/cat', '{input}'], text=f"pseudo_dir='{template}'")
            self.assertEqual(result['state'], 'PASS')
            attempt = root / result['evidence']
            manifest = evidence.read(attempt, 'manifest.json')
            arg = manifest['command'][-1]
            self.assertFalse(Path(arg).is_absolute())
            self.assertEqual((attempt/'work'/arg).resolve(), attempt/'input.in')
            relative = re.fullmatch("pseudo_dir='([^']+)'", (attempt/'stdout.log').read_text())[1]
            self.assertLess(len(relative), 80)
            retained = (attempt/'work'/relative).resolve()
            self.assertEqual(retained, root/'source'/template.removeprefix('../'))
            self.assertTrue(any(retained.glob('*.UPF')))

    def test_validation_child_ignores_user_scratch_and_pwtk_configuration(self):
        campaign = core.Campaign(self.root, ['pw'], profile='isolated')
        with patch.dict(os.environ, ESPRESSO_TMPDIR='/shared', ESPRESSO_PSEUDO='/global'):
            result = campaign.case('pw', [sys.executable, '-c',
                'import json, os; print(json.dumps(dict(os.environ)))', 'job.pwtk'],
                metadata={'engine': 'pwtk'})
            self.assertEqual(os.environ['ESPRESSO_TMPDIR'], '/shared')
        child = evidence.read(self.root / result['evidence'], 'stdout.log')
        self.assertNotIn('ESPRESSO_TMPDIR', child)
        self.assertNotIn('ESPRESSO_PSEUDO', child)
        self.assertNotEqual(child['HOME'], str(self.home))
        self.assertFalse(Path(child['HOME']).exists())

    def test_ambiguous_unpinned_upfs_and_stale_staged_file_block(self):
        a, b = self.home / 'a', self.home / 'b'
        a.write_bytes(b'first')
        b.write_bytes(b'other')
        with self.assertRaises(core.ValidationError):
            upstream.stage_pseudo('x.UPF', None, [a, b], self.home)
        self.assertEqual(upstream.stage_pseudo('x.UPF', hashlib.md5(a.read_bytes()).hexdigest(),
                                               [a, b], self.home), core.sha256(a))
        with self.assertRaises(core.ValidationError):
            upstream.stage_pseudo('x.UPF', None, [b], self.home)

    def make_run(self):
        campaign = core.Campaign(self.root, ['linkage'], profile='smoke')
        def linkage(log, work):
            path = work / 'suite-manifest.json'
            core.write_json(path, {'pw.x': 'tested'})
            return {'metrics': {'suite_manifest_sha256': core.sha256(path)}}
        campaign.case('linkage', None, validator=linkage)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(campaign.finish(), 0)
        self.assertTrue(evidence.inspect_run(self.root)['complete'])

    def test_historical_and_unknown_revisions_cannot_qualify(self):
        self.make_run()
        manifest = evidence.read(self.root, 'campaign.json')
        summary = evidence.read(self.root, 'summary.json')
        for revision, expected in [(None, 'HISTORICAL'), (2, 'HISTORICAL'), (999, 'UNSUPPORTED')]:
            if revision is None:
                manifest.pop('validation_revision')
            else:
                manifest['validation_revision'] = revision
            core.write_json(self.root/'campaign.json', manifest)
            summary['result_files'] = evidence.result_files(self.root)
            core.write_json(self.root/'summary.json', summary)
            report = evidence.inspect_run(self.root)
            self.assertEqual(report['contract_status'], expected)
            self.assertTrue(report['recorded_complete'])
            self.assertFalse(report['complete'])

    def test_changed_linkage_record_blocks_status(self):
        self.make_run()
        (self.root/'cases/linkage/attempt-001/work/suite-manifest.json').write_text('{}')
        with self.assertRaises(core.ValidationError) as problem:
            evidence.inspect_run(self.root)
        self.assertEqual(problem.exception.reason, 'EVIDENCE_HASH_MISMATCH')

    def test_current_evidence_needs_ownership_and_environment_hashes(self):
        self.make_run()
        summary = evidence.read(self.root, 'summary.json')
        summary['result_files'].pop('ownership.json')
        core.write_json(self.root/'summary.json', summary)
        with self.assertRaises(core.ValidationError) as problem:
            evidence.inspect_run(self.root)
        self.assertEqual(problem.exception.reason, 'EVIDENCE_UNSEALED')
