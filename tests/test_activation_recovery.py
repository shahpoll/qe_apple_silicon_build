"""Run activation in disposable prefixes. All failures are intentionally injected."""
from contextlib import redirect_stderr, redirect_stdout
import errno
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from qe_validation import core, install


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.prefix = self.base/'QE'
        self.run = self.base/'run'
        self.report = self.run/'qualification/summary.json'
        self.report.parent.mkdir(parents=True)
        self.report.write_text('{}')
        self.current = self.prefix/'current'
        self.log = self.prefix/'activation-history.jsonl'
        self.old = self.release('old')
        self.new = self.release('new')
        self.old_link = self.old.relative_to(self.prefix)
        self.log.write_text(json.dumps(dict(state='PASS', candidate=str(self.old), previous=None,
                                            qualification=str(self.report), qualification_sha256=core.sha256(self.report),
                                            utc=core.utc())) + '\n')
        self.original = self.log.read_bytes()
        self.enterContext(redirect_stdout(io.StringIO()))
        self.errors = self.enterContext(redirect_stderr(io.StringIO()))

    def release(self, name):
        release = self.prefix/'releases'/name
        pw = release/'bin/pw.x'
        pw.parent.mkdir(parents=True)
        pw.write_text(name)
        pw.chmod(0o755)
        core.write_json(release/'release.json', dict(schema=1, source={'root':'q-e-qe-7.5'},
                        profile='core', binary_sha256={'pw.x':core.sha256(pw)}))
        return release

    def assert_error(self, reason, function, *args, **kwargs):
        with self.assertRaises(core.ValidationError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.reason, reason)

    def assert_clean_failure(self, previous=True):
        self.assertEqual(previous, self.current.is_symlink())
        if previous:
            self.assertEqual(self.current.readlink(), self.old_link)
        self.assertEqual(self.original, self.log.read_bytes())
        self.assertFalse((self.run/'activation.json').exists())
        receipt = self.run/'install-result.json'
        if receipt.exists():
            self.assertEqual('ACTIVATION_FAILED', json.loads(receipt.read_text())['activation'])
        self.assertEqual([], list(self.prefix.glob('.current-*')))
        self.assertEqual([], list(self.prefix.glob('.previous-*')))
        self.assertFalse((self.prefix/'.activation-lock').exists())

    def finish(self):
        # Keep the real activation lock, history, switch and receipt writes.
        # These tests do not qualify a candidate or launch external processes.
        def selected(prefix, release, report, **kw):
            with install.activation_lock(prefix):
                return install.switch_current(prefix, release, report, **kw)
        with patch.object(install, 'activate', side_effect=selected), \
                patch.object(install.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)):
            return install.finish_install(self.run, self.new, self.prefix, True)

    def test_manager_prefix_rejected_before_preflight_and_manual_activation(self):
        manager = self.prefix/'releases'/('a'*64)
        command = manager/'bin/qe-apple-silicon-build'
        command.parent.mkdir(parents=True)
        command.write_text('manager')
        self.current.symlink_to(manager.relative_to(self.prefix))
        with patch.object(install, 'preflight') as preflight:
            self.assertEqual(2, install.main(['--install-prefix', str(self.prefix)]))
            preflight.assert_not_called()
        self.assertEqual('INSTALL_PROTECTED', json.loads(self.errors.getvalue())['reason'])
        self.assert_error('INSTALL_PROTECTED', install.activate, self.prefix, self.new, self.report)
        self.assertEqual(self.current.resolve(), manager)
        self.assertTrue((self.current/'bin/qe-apple-silicon-build').is_file())
        self.assertEqual(self.original, self.log.read_bytes())

    def test_manager_without_current_is_still_protected(self):
        (self.prefix/'.manager.lock').touch()
        self.assert_error('INSTALL_PROTECTED', install.check_prefix, self.prefix)
        self.assert_error('INSTALL_PROTECTED', install.switch_current, self.prefix, self.new, self.report)
        self.assert_clean_failure(False)

    def test_unrelated_releases_and_indirect_current_links_are_preserved(self):
        foreign = self.prefix/'releases/foreign'
        foreign.mkdir()
        (foreign/'release.json').write_text('{"schema":1,"profile":"core"}')
        shortcut = self.prefix/'releases/alias'
        shortcut.symlink_to(self.old)
        for target in (foreign, shortcut, self.base/'outside', self.prefix/'releases/broken'):
            with self.subTest(target=target):
                self.current.symlink_to(target)
                self.assert_error('ACTIVATION_CONFLICT', install.switch_current, self.prefix, self.new, self.report)
                self.assertEqual(self.current.readlink(), target)
                self.assertEqual(self.original, self.log.read_bytes())
                self.current.unlink()

    def test_old_validation_revision_rejected_before_switch(self):
        core.write_json(self.report.parent/'campaign.json',
                        dict(profile='core', suite=str(self.new/'bin'), validation_revision=1))
        self.assert_error('QUALIFICATION_OUTDATED', install.activate, self.prefix, self.new, self.report)
        self.assert_clean_failure(False)

    def test_success_publishes_matching_records_then_manual_rollback(self):
        self.current.symlink_to(self.old_link)
        self.assertEqual(0, self.finish())
        self.assertEqual(self.current.resolve(), self.new)
        history = json.loads(self.log.read_text().splitlines()[-1])
        self.assertEqual(history, json.loads((self.run/'activation.json').read_text()))
        receipt = json.loads((self.run/'install-result.json').read_text())
        self.assertEqual(receipt['activation'], 'ACTIVATED')
        self.assertEqual(receipt['candidate'], str(self.current.resolve()))
        with install.activation_lock(self.prefix):
            rollback = install.switch_current(self.prefix, self.old, self.report)
        self.assertEqual(self.current.resolve(), self.old)
        self.assertEqual(rollback['previous'], str(self.new))
        self.assertEqual(rollback['candidate'], str(self.old))

    def test_out_of_space_staging_success_receipts_never_switches(self):
        self.current.symlink_to(self.old_link)
        for filename in ('activation.json', 'install-result.json'):
            def injected(path, value):
                if path.name == filename and value.get('state') == 'PASS':
                    raise OSError(errno.ENOSPC, 'full run volume')
                core.write_json(path, value)
            with self.subTest(filename=filename), patch.object(install, 'write_json', side_effect=injected):
                inode = self.current.lstat().st_ino
                with self.assertRaises(OSError):
                    self.finish()
                self.assertEqual(self.current.lstat().st_ino, inode)
                self.assert_clean_failure()
                (self.run/'install-result.json').unlink()

    def test_out_of_space_publishing_either_receipt_restores_link_and_history(self):
        replace = os.replace
        for previous in (False, True):
            if previous:
                self.current.symlink_to(self.old_link)
            for filename in ('activation.json', 'install-result.json'):
                def injected(source, dest):
                    if dest == self.run/filename and Path(source).name == filename:
                        self.assertEqual(self.current.resolve(), self.new)
                        self.assertFalse((self.run/'install-result.json').exists())
                        raise OSError(errno.ENOSPC, 'full run volume')
                    replace(source, dest)
                with self.subTest(previous=previous, filename=filename), \
                        patch.object(install.os, 'replace', side_effect=injected):
                    with self.assertRaises(OSError):
                        self.finish()
                    self.assert_clean_failure(previous)
                    (self.run/'install-result.json').unlink()

    def test_persistent_write_failure_cannot_leave_a_passing_result_or_lock(self):
        self.current.symlink_to(self.old_link)
        with patch.object(install.os, 'fsync', side_effect=OSError(errno.ENOSPC, 'device full')):
            with self.assertRaises(OSError):
                self.finish()
        self.assert_clean_failure()
        self.assertFalse((self.run/'install-result.json').exists())
        self.assertIn('Could not save failure receipt', self.errors.getvalue())

    def test_unsupported_filesystem_has_actionable_error(self):
        with patch.object(Path, 'symlink_to', side_effect=OSError(errno.ENOTSUP, 'no symlinks')):
            self.assert_error('FILESYSTEM_UNSUPPORTED', install.check_volume, self.base)

    def test_preserve_existing_receipt_and_malformed_history(self):
        receipt = self.run/'install-result.json'
        receipt.write_text('prior receipt')
        self.assert_error('ACTIVATION_CONFLICT', self.finish)
        self.assertEqual('prior receipt', receipt.read_text())
        self.assertFalse(self.current.is_symlink())
        receipt.unlink()
        for invalid in (b'not a history\n', b'{}\n', self.original.rstrip()):
            self.log.write_bytes(invalid)
            self.assert_error('ACTIVATION_CONFLICT', install.switch_current, self.prefix, self.new, self.report)
            self.assertEqual(invalid, self.log.read_bytes())
            self.assertFalse(self.current.is_symlink())

    def test_link_cleanup_failure_cannot_relabel_committed_receipts(self):
        self.current.symlink_to(self.old_link)
        unlink = Path.unlink
        def fail_cleanup(path, *args, **kwargs):
            if path.name.startswith(('.current-', '.previous-')):
                raise OSError(errno.EIO, 'injected cleanup error')
            return unlink(path, *args, **kwargs)
        with patch.object(Path, 'unlink', fail_cleanup):
            self.assertEqual(self.finish(), 0)
        self.assertEqual(self.current.resolve(), self.new)
        self.assertIn('Inspect retained activation link', self.errors.getvalue())
        self.assertEqual('ACTIVATED', json.loads((self.run/'install-result.json').read_text())['activation'])

    def test_nested_manager_and_unrelated_pw_file_protected(self):
        parent = self.base/'manager'
        parent.mkdir()
        (parent/'.manager.lock').touch()
        self.assert_error('INSTALL_PROTECTED', install.check_prefix, parent/'releases/manager/qe')
        self.current.symlink_to(self.old_link)
        (self.old/'bin/pw.x').write_text('different')
        self.assert_error('ACTIVATION_CONFLICT', install.check_prefix, self.prefix)

    def test_candidate_must_have_a_record_accepted_for_future_rollback(self):
        manifest = self.new/'release.json'
        record = json.loads(manifest.read_text())
        del record['source']
        core.write_json(manifest, record)
        with patch.object(install, 'verify_core'):
            self.assert_error('SUITE_MANIFEST', install.activate, self.prefix, self.new, self.report)
        self.assert_clean_failure(False)
