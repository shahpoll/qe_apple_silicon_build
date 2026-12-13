"""A passing aggregate must be verifiable from its retained inputs and outputs."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from qe_validation import core, evidence


class EvidenceContractTests(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.base = Path(base.name).resolve()

    def finish(self, campaign, expected=0):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(campaign.finish(), expected)
        result = json.loads(stream.getvalue())
        disk = evidence.read(campaign.root, 'summary.json')
        self.assertEqual(result['state'], disk['state'])
        self.assertEqual(disk['state'], 'INCOMPLETE' if expected else 'PASS')
        self.assertIn('State: **' + disk['state'] + '**',
                      (campaign.root/'VALIDATION_REPORT.md').read_text())
        return disk

    def make_build(self, name, count=1):
        c = core.Campaign(self.base/name, ['suite_manifest'], profile='build-core')
        for record in ('resources', 'toolchain'):
            core.write_json(c.root/(record+'.json'), {'fixture': True})
        core.write_json(c.root/'candidate.json', {'path': '/fixture', 'activation_requested': False})

        def inventory(log, work):
            path = work/'suite.json'
            core.write_json(path, {'pw.x': {'sha256': 'test'}})
            return {'metrics': {'programs': count, 'suite_manifest_sha256': core.sha256(path)}}

        item = c.case('suite_manifest', None, validator=inventory)
        return c, c.root/item['evidence']/'work/suite.json'

    def test_build_inventory_missing_changed_or_linked_after_success(self):
        c, path = self.make_build('build')
        self.finish(c)
        core.write_json(c.root/'install-result.json',
                        dict(state='PASS', candidate='/fixture', exit_code=0, activation='INACTIVE'))
        self.assertTrue(evidence.inspect_run(c.root)['complete'])
        original = path.rename(self.base/'saved')
        for mode in ('missing', 'changed', 'linked'):
            with self.subTest(mode=mode):
                if mode == 'changed':
                    path.write_text('{}')
                elif mode == 'linked':
                    path.unlink()
                    path.symlink_to(original)
                with self.assertRaises(core.ValidationError):
                    evidence.inspect_run(c.root)

    def test_build_missing_before_finish_and_inconsistent_program_count(self):
        for name, count, reason in [('missing', 1, 'EVIDENCE_MISSING'), ('count', 2, 'SUITE_INVENTORY')]:
            with self.subTest(name=name):
                c, path = self.make_build(name, count)
                if name == 'missing':
                    path.unlink()
                report = self.finish(c, 2)
                self.assertEqual(report['evidence_error']['reason'], reason)
                self.assertFalse(evidence.inspect_run(c.root)['complete'])

    def test_finalization_detects_removed_linkage_inventory(self):
        c = core.Campaign(self.base/'run', ['linkage'], profile='smoke')

        def linkage(log, work):
            path = work/'suite-manifest.json'
            core.write_json(path, {'pw.x': 'test'})
            return {'metrics': {'suite_manifest_sha256': core.sha256(path)}}

        item = c.case('linkage', None, validator=linkage)
        (c.root/item['evidence']/'work/suite-manifest.json').unlink()
        report = self.finish(c, 2)
        self.assertEqual(report['evidence_error']['reason'], 'EVIDENCE_MISSING')
        self.assertFalse(evidence.inspect_run(c.root)['complete'])

    def test_unfinished_workflow_export_is_incomplete_despite_green_cases(self):
        c = core.Campaign(self.base/'workflow', ['pw_scf'], profile='silicon-manual')
        c.case('pw_scf', None, validator=lambda *_: {})
        report = self.finish(c, 2)
        self.assertEqual(report['counts']['PASS'], 1)
        self.assertEqual(report['evidence_error']['reason'], 'EVIDENCE_UNSEALED')
        self.assertIn('dataset.json', report['evidence_error']['detail'])
        self.assertFalse(evidence.inspect_run(c.root)['complete'])

    def test_changing_profile_before_finish_cannot_bypass_export(self):
        c = core.Campaign(self.base/'workflow', ['pw_scf'], profile='silicon-manual')
        c.case('pw_scf', None, validator=lambda *_: {})
        manifest = evidence.read(c.root, 'campaign.json')
        manifest['profile'] = 'custom'
        core.write_json(c.root/'campaign.json', manifest)
        self.assertEqual(self.finish(c, 2)['evidence_error']['reason'], 'CAMPAIGN_DRIFT')

    def test_inconsistent_catalog_and_absent_measurement_block_finalization(self):
        c = core.Campaign(self.base/'catalog', ['pw_scf'], profile='upstream-selected-families')
        c.case('pw_scf', None, validator=lambda *_: {})
        core.write_json(c.root/'catalog.json', {'cases': [{'case': 'different'}]})
        self.assertEqual(self.finish(c, 2)['evidence_error']['reason'], 'CATALOG_INVENTORY')
        c = core.Campaign(self.base/'example', ['neb_reference'], profile='upstream-neb-xspectra')
        c.case('neb_reference', None, validator=lambda *_: {})
        self.assertEqual(self.finish(c, 2)['evidence_error']['reason'], 'EXAMPLE_DATA_MISSING')

    def test_upstream_catalog_is_required_and_sealed(self):
        c = core.Campaign(self.base/'upstream', ['pw_scf'], profile='upstream-selected-families')
        c.case('pw_scf', None, validator=lambda *_: {})
        path = c.root/'catalog.json'
        core.write_json(path, {'cases': [{'case': 'pw_scf'}]})
        self.finish(c)
        self.assertTrue(evidence.inspect_run(c.root)['complete'])
        path.write_text('{}')
        with self.assertRaises(core.ValidationError) as error:
            evidence.inspect_run(c.root)
        self.assertEqual(error.exception.reason, 'EVIDENCE_HASH_MISMATCH')
