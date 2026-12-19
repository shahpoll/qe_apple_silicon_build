"""Exercise pinned local sources, immutable Git cache reuse and bounded retry."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from qe_validation import sources
from qe_validation.core import sha256, ValidationError


class SourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='qe offline μ ')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.seed = self.root/'external'
        self.cache = self.root/'cache'
        self.log = self.root/'evidence'
        self.log.mkdir()
        self.archive = self.root/'qe.tar.gz'
        self.opts = SimpleNamespace(cache_dir=self.cache, external_dir=self.seed, archive=self.archive,
                                    retries=1, download_timeout=20, offline=True, fetch_only=True,
                                    activate=False, configure_timeout=60)
        output = redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def rejected(self, reason, function, *args, **kwargs):
        with self.assertRaises(ValidationError) as exc:
            function(*args, **kwargs)
        self.assertEqual(reason, exc.exception.reason)

    def fixture(self):
        repo = self.seed/'fixture'
        repo.mkdir(parents=True)
        git = ['git', '-c', 'core.hooksPath=/dev/null', '-C', str(repo)]
        subprocess.run([*git, 'init', '--quiet'], check=True)
        (repo/'data').write_text('original')
        subprocess.run([*git, 'add', 'data'], check=True)
        subprocess.run([*git, '-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
                        'commit', '--no-gpg-sign', '--quiet', '-m', 'fixture'], check=True)
        commit = subprocess.check_output([*git, 'rev-parse', 'HEAD'], text=True).strip()
        (repo/'data').write_text('uncommitted edits')
        records = self.root/'records'
        records.write_text(f'{commit} fixture\n')
        with tarfile.open(self.archive, 'w:gz') as archive:
            archive.add(records, arcname='qe/external/submodule_commit_hash_records')
        return {'root': 'qe', 'url': 'https://invalid.example/qe', 'sha256': sha256(self.archive),
                'external': {'fixture': {'url': 'https://invalid.example/repo', 'commit': commit}}}

    def test_offline_seed_reuse_and_clean_checkout(self):
        pin = self.fixture()
        archive, repos, metrics = sources.prepare(self.opts, pin, self.log)
        self.opts.external_dir = self.opts.archive = None
        with (mock.patch.object(sources, '_fetch', side_effect=AssertionError('unexpected fetch')),
              mock.patch.object(sources, 'verified_download', side_effect=AssertionError('unexpected curl'))):
            self.assertEqual((archive, repos, metrics), sources.prepare(self.opts, pin, self.log))
        dest = self.root/'clean'
        sources.checkout(repos['fixture'], dest, metrics['external']['fixture'], 20)
        self.assertEqual('original', (dest/'data').read_text())
        self.assertEqual('uncommitted edits', (self.seed/'fixture/data').read_text())

    def test_offline_cache_miss_does_not_fetch(self):
        pin = self.fixture()
        self.opts.archive = None
        with mock.patch.object(sources, 'checked', side_effect=AssertionError('unexpected subprocess')):
            self.rejected('OFFLINE_CACHE_MISS', sources.prepare, self.opts, pin, self.log)
        self.opts.archive = self.archive
        self.opts.external_dir = None
        with mock.patch.object(sources, 'checked', side_effect=AssertionError('unexpected subprocess')):
            self.rejected('OFFLINE_CACHE_MISS', sources.prepare, self.opts, pin, self.log)

    def test_reject_unrelated_git_checkout_and_archive_drift(self):
        pin = self.fixture()
        archive, repos, _ = sources.prepare(self.opts, pin, self.log)
        (repos['fixture']/'HEAD').write_text('ref: refs/heads/missing\n')
        self.rejected('GIT_SOURCE_INVALID', sources.prepare, self.opts, pin, self.log)
        archive.write_bytes(b'corrupt')
        self.rejected('CACHE_HASH_MISMATCH', sources.prepare, self.opts, pin, self.log)
        self.assertEqual(b'corrupt', archive.read_bytes())

    def test_profile_must_match_upstream_record(self):
        pin = self.fixture()
        pin['external']['fixture']['commit'] = '0'*40
        self.rejected('GIT_PIN_MISMATCH', sources.prepare, self.opts, pin, self.log)

    def test_bad_hash_does_not_publish_or_retry(self):
        self.archive.write_bytes(b'bad')
        self.rejected('DOWNLOAD_HASH_MISMATCH', sources.verified_download, self.archive.as_uri(),
                      '0'*64, self.cache/'file', self.log, local=True)
        self.assertFalse((self.cache/'file').exists())
        self.assertEqual(1, len((self.log/'transfers.jsonl').read_text().splitlines()))

    def test_transient_failure_retries_with_history(self):
        failure = ValidationError('GIT_FETCH_FAILED', 'temporary', 'BLOCKED')
        operation = mock.Mock(side_effect=[failure, None])
        with mock.patch.object(sources.time, 'sleep'):
            sources._retry(operation, 'test', self.log, 1)
        states = [json.loads(line)['state'] for line in (self.log/'transfers.jsonl').read_text().splitlines()]
        self.assertEqual(['BLOCKED', 'PASS'], states)

    def test_fetch_cannot_activate_or_use_nan_timeout(self):
        self.opts.activate = True
        self.rejected('CONFIG_FETCH_ONLY', sources.validate_options, self.opts)
        self.opts.activate = False
        self.opts.configure_timeout = float('nan')
        self.rejected('CONFIG_TIMEOUT', sources.validate_options, self.opts)

    def test_cache_volume_must_support_hard_links_before_transfer(self):
        import errno
        with mock.patch.object(sources.os, 'link', side_effect=OSError(errno.ENOTSUP, 'not supported')), \
                mock.patch.object(sources, 'checked', side_effect=AssertionError('unexpected transfer')):
            self.rejected('FILESYSTEM_UNSUPPORTED', sources.verified_download,
                          'https://invalid.example/archive', '1'*64, self.cache/'archive', self.log)
        self.assertFalse((self.cache/'archive').exists())

    def test_bare_cache_cannot_borrow_another_store(self):
        pin = self.fixture()
        _, repos, _ = sources.prepare(self.opts, pin, self.log)
        (repos['fixture']/'objects/info/alternates').write_text(str(self.seed/'fixture/.git/objects') + '\n')
        self.rejected('GIT_SOURCE_INVALID', sources.prepare, self.opts, pin, self.log)

    def test_redirected_git_metadata_rejected_before_reading_a_bare_cache(self):
        pin = self.fixture()
        _, repos, _ = sources.prepare(self.opts, pin, self.log)
        repo = repos['fixture']
        with mock.patch.object(sources, '_git', side_effect=AssertionError('redirected Git metadata')):
            common = repo/'commondir'
            common.write_text(str(self.seed/'fixture/.git') + '\n')
            self.rejected('GIT_SOURCE_INVALID', sources.prepare, self.opts, pin, self.log)
            common.unlink()
            config = repo/'config'
            config.rename(self.root/'moved-config')
            config.symlink_to(self.root/'moved-config')
            self.rejected('GIT_SOURCE_INVALID', sources.prepare, self.opts, pin, self.log)
