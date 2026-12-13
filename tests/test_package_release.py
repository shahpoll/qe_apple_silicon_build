"""Check the generated assets themselves, including non-default publication targets."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='qe-archive-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def package(self, name, *args, root=ROOT):
        out = self.base / name
        subprocess.run([sys.executable, '-B', str(root / 'scripts/package_release.py'),
                        '--out-dir', str(out), *args], check=True, capture_output=True)
        return out

    def test_installer_manifest_and_nested_installer_share_target(self):
        for tag, repo, args in [
            ('v2.0.0-rc.2', 'shahpoll/qe_apple_silicon_build', []),
            ('v9.1.2-test', 'example/qe', ['--release-tag', 'v9.1.2-test', '--repository', 'example/qe']),
        ]:
            out = self.package(tag, *args)
            url = f'https://github.com/{repo}/releases/download/{tag}/'
            manifest = json.loads((out / 'manager.json').read_text())
            self.assertEqual(url + 'qe-manager.tar.gz', manifest['source_url'])
            self.assertEqual(tag, manifest['version'])
            env = dict(os.environ, QE_PYTHON=sys.executable, COLUMNS='220')
            help_text = subprocess.check_output(['bash', str(out / 'install.sh'), '--help'], env=env, text=True)
            self.assertIn(url + 'manager.json', help_text)
            with tarfile.open(out / 'qe-manager.tar.gz') as tar:
                self.assertEqual(tar.extractfile('qe-manager/install.sh').read(), (out / 'install.sh').read_bytes())
                self.assertIn('qe-manager/docs/COMPATIBILITY.md', tar.getnames())
                self.assertIn('qe-manager/fixtures/upstream-qe75/pw_scf/UPSTREAM_LICENSE', tar.getnames())
                files = json.loads((out / 'release.json').read_text())['files']
                for member in tar:
                    self.assertTrue(member.isfile())
                    self.assertEqual((0, 0, 0), (member.mtime, member.uid, member.gid))
                    self.assertEqual(files[member.name.removeprefix('qe-manager/')],
                                     hashlib.sha256(tar.extractfile(member).read()).hexdigest())
            for line in (out / 'SHA256SUMS').read_text().splitlines():
                digest, name = line.split('  ')
                self.assertEqual(digest, hashlib.sha256((out / name).read_bytes()).hexdigest())

    def test_installed_guides_resolve_offline_and_match_doctor(self):
        package = self.package('local', '--local-file')
        prefix, commands = self.base / 'manager', self.base / 'commands'
        env = dict(os.environ, HOME=str(self.base), QE_PYTHON=sys.executable,
                   QE_MPI_LAUNCHER=str(self.base / 'missing-launcher'))
        subprocess.run(['bash', package / 'install.sh', '--local-file',
                        '--manifest-url', (package / 'manager.json').as_uri(),
                        '--manager-prefix', prefix, '--bin-dir', commands],
                       check=True, cwd=self.base, env=env, capture_output=True, timeout=60)
        root = (prefix / 'current').resolve(strict=True)
        for guide in root.rglob('*.md'):
            for link in re.findall(r'\]\(([^)]+)\)', guide.read_text()):
                if link.startswith(('https://', 'http://', 'mailto:', '#')):
                    continue
                with self.subTest(guide=guide.relative_to(root), link=link):
                    target = (guide.parent / link.partition('#')[0]).resolve()
                    self.assertTrue(target.is_relative_to(root))
                    self.assertTrue(target.is_file())
        # The workflows are included as reading material, never as launchers.
        helper = root / '.github/workflows/apple-install.sh'
        self.assertTrue(helper.is_file())
        self.assertFalse(helper.stat().st_mode & 0o111)
        failed = subprocess.run([commands / 'qe-apple-silicon-build', 'doctor'],
                                cwd=self.base, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(failed.returncode, 2, failed.stderr)
        guide = root / 'docs/INSTALL.md'
        self.assertTrue(guide.is_file())
        self.assertIn(str(guide), failed.stderr)
        self.assertNotIn('github.com', failed.stderr)

    def test_distribution_defaults_and_all_installed_commands(self):
        package = self.package('dist')
        local = self.package('local', '--local-file')
        self.assertEqual((local/'qe-manager.tar.gz').read_bytes(), (package/'qe-manager.tar.gz').read_bytes())
        home = self.base / 'clean home'
        home.mkdir()
        # Serve only the two exact production requests from the local package.
        # The stand-in never forwards a request to the network.
        curl = self.base / 'curl'
        curl.write_text('''#!/bin/sh
set -eu
while [ "$1" != "--output" ]; do shift; done
case "$3" in
    "$TEST_URL/manager.json"|"$TEST_URL/qe-manager.tar.gz") ;;
    *) exit 22 ;;
esac
echo "$3" >> "$HOME/requests"
cp "$TEST_ASSETS/$(basename "$3")" "$2"
''')
        curl.chmod(0o755)
        url = 'https://github.com/shahpoll/qe_apple_silicon_build/releases/download/v2.0.0-rc.2'
        env = dict(HOME=str(home), QE_PYTHON=sys.executable, TEST_ASSETS=str(package),
                   TEST_URL=url, PATH=str(self.base) + os.pathsep + os.defpath)
        result = subprocess.run(['bash', package/'install.sh'], cwd=home, env=env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual((home/'requests').read_text().splitlines(),
                         [url + '/manager.json', url + '/qe-manager.tar.gz'])
        cmd = home / '.local/bin/qe-apple-silicon-build'
        self.assertEqual(cmd.resolve(), (home / '.local/share/qe-manager/current/bin' / cmd.name).resolve())
        for action in ('doctor', 'install', 'update', 'check', 'validate', 'activate', 'rollback',
                       'status', 'smoke', 'compare', 'physical', 'examples', 'davidson', 'workflow',
                       'convergence', 'upstream', 'help'):
            with self.subTest(action=action):
                result = subprocess.run([cmd, action, '--help'], cwd=home, env=env,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertIn('usage:', result.stdout.lower())

    def test_missing_runtime_files_rejected_before_creating_assets(self):
        seed = self.package('seed')
        with tarfile.open(seed / 'qe-manager.tar.gz') as tar:
            tar.extractall(self.base, filter='data')
        root = self.base / 'qe-manager'
        shutil.copyfile(ROOT/'scripts/package_release.py', root/'scripts/package_release.py')
        for rel in ['scripts/qe_validation/sources.py', 'scripts/qe_validation/bands.py',
                    'scripts/qe_validation/analysis.py', 'profiles/sources.json',
                    'profiles/silicon-workflow.json', 'profiles/upstream-seed.json']:
            with self.subTest(rel=rel):
                hidden = self.base/'omitted'
                (root/rel).rename(hidden)
                try:
                    with self.assertRaises(subprocess.CalledProcessError) as error:
                        self.package('incomplete', root=root)
                    self.assertIn(rel, error.exception.stderr.decode())
                    self.assertFalse((self.base/'incomplete').exists())
                finally:
                    hidden.rename(root/rel)

    def test_reproducible_without_local_artifacts(self):
        # Make an isolated set of inputs, even if the checkout has local edits.
        seed = self.package('seed')
        source = self.base / 'source'
        with tarfile.open(seed / 'qe-manager.tar.gz') as tar:
            tar.extractall(source, filter='data')
        root = source / 'qe-manager'
        shutil.copyfile(ROOT / 'scripts/package_release.py', root / 'scripts/package_release.py')
        helper = root / 'scripts/qe_validation/another_validator.py'
        helper.write_text('# A new validator\n')
        (root / 'profiles/another_profile.json').write_text('{}\n')
        (root / 'profiles/another_profile.toml').write_text('version=1\n')
        one = self.package('one', root=root)
        os.utime(helper, (1234, 1234))
        helper.chmod(0o700)
        for junk in ['profiles/.DS_Store', 'profiles/._metadata.json', 'profiles/tmp.log',
                     'scripts/qe_validation/__pycache__/cached.pyc', 'scripts/qe_validation/.hidden.py',
                     '.github/ISSUE_TEMPLATE/unrelated.md', '.github/workflows/unrelated.yml',
                     'fixtures/upstream-qe75/pw_scf/local-test.out', 'bin/unrelated-command']:
            path = root / junk
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b'junk')
        two = self.package('two', root=root)
        for item in one.iterdir():
            self.assertEqual(item.read_bytes(), (two / item.name).read_bytes(), item.name)
        with tarfile.open(two / 'qe-manager.tar.gz') as tar:
            self.assertIn('qe-manager/scripts/qe_validation/another_validator.py', tar.getnames())
            self.assertIn('qe-manager/profiles/another_profile.json', tar.getnames())
            self.assertIn('qe-manager/profiles/another_profile.toml', tar.getnames())


if __name__ == '__main__':
    unittest.main()
