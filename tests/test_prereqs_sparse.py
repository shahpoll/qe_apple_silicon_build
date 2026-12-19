"""Local, filter-capable Git origin for sparse Wannier90 transfer tests."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from qe_validation import sources
from qe_validation.core import ValidationError


class SparseSourceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='sparse test ')))
        self.origin = self.root/'origin'/'wannier90'
        self.origin.mkdir(parents=True)
        self.cache = self.root/'cache μ'
        self.cache.mkdir()
        git = sources._git
        git(self.origin, 'init', '--quiet')
        git(self.origin, 'config', 'uploadpack.allowFilter', 'true')
        (self.origin/'src/nested').mkdir(parents=True)
        (self.origin/'src/nested/source.f90').write_text('program fixture\nend program\n')
        (self.origin/'LICENSE').write_text('fixture license')
        (self.origin/'.gitignore').write_text('*.x\n')
        (self.origin/'examples').mkdir()
        (self.origin/'examples/unused').write_bytes(b'x'*65536)
        git(self.origin, 'add', '.')
        git(self.origin, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
            'commit', '--no-gpg-sign', '--quiet', '-m', 'fixture')
        self.commit = git(self.origin, 'rev-parse', 'HEAD')
        self.spec = {'directory': 'src', 'license': 'LICENSE',
                     'tree': git(self.origin, 'rev-parse', 'HEAD^{tree}')}
        self.pin = {'commit': self.commit, 'url': 'https://invalid.example/wannier90',
                    'sparse': self.spec}
        self.unused = git(self.origin, 'rev-parse', 'HEAD:examples/unused')

    def cached(self, **kw):
        return sources.cached_git(self.cache, 'wannier90', self.pin, self.root,
                                  timeout=15, retries=0, **kw)

    def warm(self):
        fetch = sources._sparse_fetch

        def local(stage, url, commit, spec, timeout):
            fetch(stage, self.origin.as_uri(), commit, spec, timeout)

        # The test seam replaces the transport endpoint only. A fallback would
        # fail before making any connection to the example host.
        with (mock.patch.object(sources, '_sparse_fetch', side_effect=local),
              mock.patch.object(sources, '_fetch', side_effect=AssertionError('unexpected full fetch'))):
            return self.cached()

    def test_filtered_objects_and_disconnected_checkout(self):
        repo = self.warm()
        self.assertEqual(repo.suffix, '.sparse')
        missing = sources._git(repo, 'rev-list', '--objects', '--missing=print', 'HEAD')
        self.assertIn('?' + self.unused, missing.splitlines())
        self.origin.rename(self.root/'disconnected')
        with (mock.patch.object(sources, '_sparse_fetch', side_effect=AssertionError('unexpected sparse fetch')),
              mock.patch.object(sources, '_fetch', side_effect=AssertionError('unexpected full fetch'))):
            self.assertEqual(self.cached(offline=True), repo)
            destination = self.root/'materialized'
            sources.checkout(repo, destination, self.commit, 15, sparse=self.spec)
            self.assertEqual(sources._git(destination, 'rev-parse', 'HEAD'), self.commit)
            self.assertEqual((destination/'LICENSE').read_text(), 'fixture license')
            self.assertTrue((destination/'src/nested/source.f90').is_file())
            self.assertFalse((destination/'examples').exists())

    def test_mismatch_must_not_degrade_to_full_clone(self):
        self.spec['tree'] = '0'*40
        with self.assertRaises(ValidationError) as err:
            self.warm()
        self.assertEqual(err.exception.reason, 'GIT_TREE_MISMATCH')
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_edited_required_files_and_missing_objects_fail_closed(self):
        repo = self.warm()
        license_path = repo/'LICENSE'
        license_path.write_text('tampered')
        with self.assertRaises(ValidationError):
            self.cached(offline=True)
        license_path.write_text('fixture license')
        self.assertEqual(self.cached(offline=True), repo)
        (repo/'.git/objects/pack').rename(self.root/'disconnected-packs')
        with self.assertRaises(ValidationError):
            self.cached(offline=True)

    def test_unavailable_filter_falls_back_to_verified_full_checkout(self):
        failure = ValidationError('GIT_SPARSE_UNSUPPORTED', 'no filters', 'BLOCKED')
        full = sources._fetch

        def local(stage, url, commit, timeout):
            return full(stage, self.origin.as_uri(), commit, timeout)

        with (mock.patch.object(sources, '_sparse_fetch', side_effect=failure),
              mock.patch.object(sources, '_fetch', side_effect=local)):
            repo = self.cached()
        self.assertEqual(repo.suffix, '.git')
        destination = self.root/'full'
        sources.checkout(repo, destination, self.commit, 15, sparse=self.spec)
        self.assertTrue((destination/'examples/unused').is_file())
        self.assertEqual(sources._git(destination, 'rev-parse', 'HEAD'), self.commit)

    def test_supplied_seed_keeps_the_complete_checkout(self):
        with mock.patch.object(sources, '_sparse_fetch', side_effect=AssertionError('unexpected sparse fetch')):
            repo = self.cached(external=self.origin.parent, offline=True)
        self.assertEqual(repo.suffix, '.git')
        sources.checkout(repo, self.root/'seeded', self.commit, 15, sparse=self.spec)
        self.assertTrue((self.root/'seeded/examples/unused').is_file())

    def test_alternate_or_linked_object_store_rejected_on_offline_cache_hit(self):
        repo = self.warm()
        db = repo/'.git/objects'
        alternate = db/'info/alternates'
        alternate.write_text(str(self.origin/'.git/objects') + '\n')
        with mock.patch.object(sources, '_git', side_effect=AssertionError('unverified store')):
            with self.assertRaises(ValidationError) as caught:
                self.cached(offline=True)
            self.assertEqual(caught.exception.reason, 'GIT_SOURCE_INVALID')
            alternate.unlink()
            moved = self.root/'borrowed'
            db.rename(moved)
            db.symlink_to(moved)
            with self.assertRaises(ValidationError) as caught:
                self.cached(offline=True)
            self.assertEqual(caught.exception.reason, 'GIT_SOURCE_INVALID')

    def test_sparse_commondir_rejected_before_git(self):
        repo = self.warm()
        (repo/'.git/commondir').write_text(str(self.origin/'.git') + '\n')
        with mock.patch.object(sources, '_git', side_effect=AssertionError('redirected Git metadata')):
            with self.assertRaises(ValidationError) as caught:
                self.cached(offline=True)
            self.assertEqual(caught.exception.reason, 'GIT_SOURCE_INVALID')
