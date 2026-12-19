"""Exercise the actual curl bootstrap against local, checksum-pinned packages."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class BootstrapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package_tmp = tempfile.TemporaryDirectory(prefix='qe-package-test-')
        cls.package = Path(cls.package_tmp.name) / 'package'
        subprocess.run(
            [sys.executable, '-B', str(ROOT / 'scripts/package_release.py'),
             '--local-file', '--out-dir', str(cls.package)],
            check=True, capture_output=True, text=True,
        )
        cls.metadata = json.loads((cls.package / 'manager.json').read_text())
        cls.archive = cls.package / 'qe-manager.tar.gz'
        cls.digest = hashlib.sha256(cls.archive.read_bytes()).hexdigest()

    @classmethod
    def tearDownClass(cls):
        cls.package_tmp.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='qe-bootstrap-')
        self.base = Path(self.tmp.name)
        self.prefix = self.base / 'manager with spaces μ'
        self.bin_dir = self.base / 'public bin μ'

    def tearDown(self):
        self.tmp.cleanup()

    def invoke(self, *args):
        env = dict(os.environ, QE_PYTHON=sys.executable)
        return subprocess.run(
            ['bash', str(self.package / 'install.sh'), '--local-file',
             '--manager-prefix', str(self.prefix), '--bin-dir', str(self.bin_dir),
             *map(str, args)],
            cwd=self.base, env=env, capture_output=True, text=True, timeout=60,
        )

    def manifest(self, **changes):
        data = dict(self.metadata)
        data.update(changes)
        path = self.base / 'manifest.json'
        path.write_text(json.dumps(data))
        return path

    def terminal(self):
        records = list((self.prefix / 'attempts').glob('*/result.json'))
        self.assertEqual(1, len(records))
        return json.loads(records[0].read_text())

    def test_manager_rejects_active_inactive_and_locked_qe_prefixes(self):
        for marker in ('releases/qe-7.5-test/release.json', 'current/bin/pw.x',
                       'activation-history.jsonl', '.activation-lock'):
            with self.subTest(marker=marker):
                self.prefix = self.base / marker.split('/')[0]
                existing = self.prefix / marker
                existing.parent.mkdir(parents=True)
                existing.write_text('reserved')
                result = self.invoke('--manifest-url', (self.package / 'manager.json').as_uri())
                self.assertNotEqual(0, result.returncode)
                self.assertIn('PREFIX_CONFLICT', result.stderr)
                self.assertEqual(existing.read_text(), 'reserved')
                self.assertFalse((self.prefix/'attempts').exists())
                self.assertFalse((self.prefix/'.manager.lock').exists())
                self.assertFalse(self.bin_dir.exists())

    def test_manifest_install_and_installed_dispatch(self):
        result = self.invoke('--manifest-url', (self.package / 'manager.json').as_uri())
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('PASS', self.terminal()['state'])
        command = self.bin_dir / 'qe-apple-silicon-build'
        help_result = subprocess.run([str(command), 'doctor', '--help'],
                                     env=dict(os.environ, QE_PYTHON=sys.executable),
                                     capture_output=True, text=True)
        self.assertEqual(0, help_result.returncode, help_result.stderr)
        self.assertFalse(list((self.prefix / 'current').resolve().rglob('*.pyc')))

    def test_public_command_never_enters_a_qe_release(self):
        suite = self.base / 'suite'
        release = suite / 'releases' / 'older'
        (release / 'bin').mkdir(parents=True)
        (release / 'release.json').write_text('{}')
        (suite / 'current').symlink_to(release)
        alias = self.base / 'elsewhere'
        alias.symlink_to(release / 'bin')
        damaged = suite / 'releases/qe-7.5-openblas-0123456789'
        damaged.mkdir()
        for path in [release, release / 'bin', suite / 'current/bin', alias / 'nested',
                     damaged / 'bin']:
            with self.subTest(path=path):
                self.bin_dir = path
                result = self.install()
                self.assertIn('PREFIX_CONFLICT', result.stderr)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.prefix.exists())
                self.assertFalse((path / 'qe-apple-silicon-build').is_symlink())
        self.assertFalse((alias / 'nested').exists())
        self.assertFalse((damaged / 'bin').exists())

    def test_public_command_destination_rechecked_after_download(self):
        release = self.base / 'suite/releases/active'
        (release / 'bin').mkdir(parents=True)
        (release / 'release.json').write_text('{}')
        # Simulate another process replacing the destination during the local copy.
        wrapper = self.base / 'curl'
        wrapper.write_text('''#!/bin/sh
set -eu
if [ ! -L "$TEST_BIN" ]; then ln -s "$TEST_RELEASE/bin" "$TEST_BIN"; fi
exec "$TEST_CURL" "$@"
''')
        wrapper.chmod(0o755)
        with patch.dict(os.environ, PATH=str(self.base) + os.pathsep + os.environ['PATH'],
                        TEST_CURL=shutil.which('curl'), TEST_RELEASE=str(release),
                        TEST_BIN=str(self.bin_dir)):
            result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('PREFIX_CONFLICT', result.stderr)
        self.assertEqual('FAIL', self.terminal()['state'])
        self.assertFalse((self.prefix/'current').is_symlink())
        self.assertFalse(list((release/'bin').iterdir()))

    def test_repacked_archive_cannot_replace_manager_with_missing_components(self):
        self.assertEqual(self.install().returncode, 0)
        current = self.prefix / 'current'
        original = current.resolve()
        for omitted in ['scripts/qe_validation/sources.py', 'scripts/qe_validation/evidence.py',
                        'profiles/sources.json', 'profiles/silicon-smoke.json']:
            with self.subTest(omitted=omitted):
                partial = self.base / 'partial.tar.gz'
                with tarfile.open(self.archive) as source, tarfile.open(partial, 'w:gz') as destination:
                    for entry in source:
                        if entry.name != 'qe-manager/' + omitted:
                            destination.addfile(entry, source.extractfile(entry))
                digest = hashlib.sha256(partial.read_bytes()).hexdigest()
                result = self.invoke('--source-url', partial.as_uri(), '--source-sha256', digest)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('PACKAGE_INCOMPLETE', result.stderr)
                self.assertIn(omitted, result.stderr)
                self.assertEqual(current.resolve(), original)
                self.assertFalse((self.prefix / 'releases' / digest).exists())

    def test_manifest_hash_mismatch_never_activates(self):
        result = self.invoke('--manifest-url', self.manifest(source_sha256='0' * 64).as_uri())
        self.assertEqual(1, result.returncode)
        self.assertIn('DOWNLOAD_HASH_MISMATCH', result.stderr)
        self.assertEqual('FAIL', self.terminal()['state'])
        self.assertFalse((self.prefix / 'current').exists())
        self.assertFalse((self.bin_dir / 'qe-apple-silicon-build').exists())

    def test_manifest_rejects_invalid_metadata(self):
        result = self.invoke('--manifest-url', self.manifest(source_sha256=None).as_uri())
        self.assertEqual(1, result.returncode)
        self.assertIn('MANAGER_MANIFEST_INVALID', result.stderr)
        self.assertFalse((self.prefix / 'current').exists())

    def test_explicit_archive_requires_checksum_pair(self):
        result = self.invoke('--source-url', self.archive.as_uri())
        self.assertEqual(2, result.returncode)
        self.assertIn('Supply both', result.stderr)
        self.assertFalse(self.prefix.exists())

    def test_explicit_archive_preserves_unrelated_command(self):
        self.bin_dir.mkdir()
        sentinel = self.bin_dir / 'qe-apple-silicon-build'
        sentinel.write_text('unrelated command\n')
        result = self.invoke('--source-url', self.archive.as_uri(),
                             '--source-sha256', self.digest)
        self.assertEqual(1, result.returncode)
        self.assertIn('PUBLIC_ENTRYPOINT_CONFLICT', result.stderr)
        self.assertEqual('unrelated command\n', sentinel.read_text())
        self.assertFalse((self.prefix / 'current').exists())

    def install(self, package=None):
        return self.invoke('--manifest-url', ((package or self.package) / 'manager.json').as_uri())

    def test_reinstall_and_recover_interrupted_activation(self):
        initial = self.install()
        self.assertEqual(0, initial.returncode, initial.stderr)
        current = self.prefix / 'current'
        public = self.bin_dir / 'qe-apple-silicon-build'
        stored = current.resolve()
        initial_inode = (current.lstat().st_ino, public.lstat().st_ino)
        repeated = self.install()
        self.assertEqual(0, repeated.returncode, repeated.stderr)
        self.assertEqual(initial_inode, (current.lstat().st_ino, public.lstat().st_ino))
        # Missing activation pointers can result from an interrupted first install.
        public.unlink()
        current.unlink()
        restored = self.install()
        self.assertEqual(0, restored.returncode, restored.stderr)
        self.assertEqual(stored, current.resolve())
        self.assertTrue(public.is_file())
        self.assertEqual([stored], list((self.prefix / 'releases').resolve().iterdir()))

    def test_upgrade_switches_only_current_and_can_reactivate_old_release(self):
        new = self.base / 'next release'
        subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/package_release.py'),
                        '--local-file', '--out-dir', str(new), '--release-tag', 'v9.0.0-test'],
                       capture_output=True, check=True)
        first = self.install()
        self.assertEqual(0, first.returncode, first.stderr)
        current = self.prefix / 'current'
        public = self.bin_dir / 'qe-apple-silicon-build'
        original = current.resolve()
        inode = public.lstat().st_ino
        upgrade = self.install(new)
        self.assertEqual(0, upgrade.returncode, upgrade.stderr)
        self.assertNotEqual(original, current.resolve())
        self.assertEqual(inode, public.lstat().st_ino)
        self.assertTrue(original.is_dir())
        rollback = self.install()
        self.assertEqual(0, rollback.returncode, rollback.stderr)
        self.assertEqual(original, current.resolve())
        self.assertEqual(2, len(list((self.prefix / 'releases').resolve().iterdir())))

    def test_existing_modified_release_is_preserved(self):
        first = self.install()
        self.assertEqual(0, first.returncode, first.stderr)
        stored = (self.prefix / 'current').resolve()
        sentinel = stored / 'README.md'
        sentinel.write_text('local changes')
        result = self.install()
        self.assertEqual(1, result.returncode)
        self.assertIn('RELEASE_CONFLICT', result.stderr)
        self.assertEqual('local changes', sentinel.read_text())
        self.assertEqual(stored, (self.prefix / 'current').resolve())

    def test_conflict_before_activation_does_not_strand_release(self):
        self.prefix.mkdir()
        current = self.prefix / 'current'
        current.symlink_to(self.base / 'another application')
        result = self.install()
        self.assertEqual(1, result.returncode)
        self.assertIn('ACTIVATION_CONFLICT', result.stderr)
        self.assertEqual(self.base / 'another application', current.readlink())
        self.assertFalse((self.prefix / 'releases' / self.digest).exists())
        current.unlink()
        retry = self.install()
        self.assertEqual(0, retry.returncode, retry.stderr)

    def test_public_link_elsewhere_in_prefix_is_preserved(self):
        self.bin_dir.mkdir()
        public = self.bin_dir / 'qe-apple-silicon-build'
        public.symlink_to(self.prefix / 'other-command')
        result = self.install()
        self.assertEqual(1, result.returncode)
        self.assertIn('PUBLIC_ENTRYPOINT_CONFLICT', result.stderr)
        self.assertEqual(self.prefix / 'other-command', public.readlink())
        self.assertFalse((self.prefix / 'current').is_symlink())

    def test_lock_is_released_without_removing_a_stale_directory(self):
        self.prefix.mkdir()
        with (self.prefix / '.manager.lock').open('a') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            blocked = self.install()
            self.assertEqual(1, blocked.returncode)
            self.assertIn('INSTALL_LOCKED', blocked.stderr)
        retry = self.install()
        self.assertEqual(0, retry.returncode, retry.stderr)

    def test_cross_release_manifest_preserves_previous_manager(self):
        first = self.install()
        self.assertEqual(0, first.returncode, first.stderr)
        original = (self.prefix / 'current').resolve()
        mismatched = self.manifest(version='v1.2.3')
        result = self.invoke('--manifest-url', mismatched.as_uri())
        self.assertEqual(1, result.returncode)
        self.assertIn('MANAGER_RELEASE_MISMATCH', result.stderr)
        self.assertEqual(original, (self.prefix / 'current').resolve())


if __name__ == '__main__':
    unittest.main()
