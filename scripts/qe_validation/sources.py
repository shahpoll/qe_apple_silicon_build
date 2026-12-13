"""Prewarm a content-addressed cache and materialise clean QE source trees."""
from __future__ import annotations

import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import time

from .core import ROOT, Campaign, ValidationError, check_timeout, runtime_env, sha256, utc
from .prereqs import checked


def _retry(operation, label, evidence, retries):
    """Retry transport errors only. Preserve each outcome in the new run."""
    for attempt in range(1, retries + 2):
        print(f'Fetching {label} (attempt {attempt}/{1+retries})', flush=True)
        event = {'source': label, 'attempt': attempt, 'started': utc()}
        try:
            operation()
        except ValidationError as exc:
            print(f'Fetch failed: {exc}', flush=True)
            event.update(state=exc.state, reason=exc.reason, error=str(exc))
            if attempt > retries or exc.reason not in ('DOWNLOAD_FAILED', 'GIT_FETCH_FAILED', 'TOOL_TIMEOUT'):
                raise
        else:
            event['state'] = 'PASS'
            return
        finally:
            with (evidence/'transfers.jsonl').open('a') as log:
                log.write(json.dumps({**event, 'finished': utc()}) + '\n')
        time.sleep(min(2**(attempt-1), 10))


def _verify_archive(path, digest, reason):
    if path.is_symlink() or not path.is_file() or sha256(path) != digest:
        raise ValidationError(reason, f'Archive does not match the pinned SHA256: {path}', 'ERROR')


def _link_archive(source: Path, destination: Path):
    try:
        os.link(source, destination)
    except OSError as exc:
        if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EPERM, errno.EXDEV):
            raise ValidationError('FILESYSTEM_UNSUPPORTED',
                                  f'{destination.parent}: choose a writable cache volume supporting '
                                  'hard links, such as APFS', 'BLOCKED') from exc
        raise


def verified_download(url, digest, destination, evidence, *, local=False, timeout=3600, retries=2):
    if not digest or not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValidationError('DOWNLOAD_CHECKSUM_REQUIRED', 'Expected lowercase SHA256 is required', 'ERROR')
    if not url.startswith('https://') and not (local and url.startswith('file://')):
        raise ValidationError('DOWNLOAD_PROTOCOL', 'HTTPS required. File URLs require explicit local mode', 'ERROR')
    if destination.exists() or destination.is_symlink():
        _verify_archive(destination, digest, 'CACHE_HASH_MISMATCH')
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    evidence.mkdir(parents=True, exist_ok=True)
    # Stage on the cache volume, never link across filesystems or publish a partial file.
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        # A slow transfer must not finish only to discover we cannot publish it.
        probe = Path(staging)/'probe'
        probe.touch()
        _link_archive(probe, Path(staging)/'linked')
        partial = Path(staging)/'archive'
        def transfer():
            if url.startswith('file://'):
                from urllib.parse import urlsplit, unquote
                source = urlsplit(url)
                if source.netloc:
                    raise ValidationError('DOWNLOAD_PROTOCOL', 'A local file URL is required', 'ERROR')
                shutil.copyfile(unquote(source.path), partial)
            else:
                checked(['curl', '-q', '--fail', '--location', '--show-error', '--silent',
                         '--proto', '=https', '--proto-redir', '=https', '--tlsv1.2',
                         '--connect-timeout', '20', '--max-time', str(timeout),
                         '--output', partial, url], timeout=timeout+5, reason='DOWNLOAD_FAILED')
            _verify_archive(partial, digest, 'DOWNLOAD_HASH_MISMATCH')
        _retry(transfer, url, evidence, 0 if url.startswith('file://') else retries)
        try:
            _link_archive(partial, destination)
        except FileExistsError:
            _verify_archive(destination, digest, 'CACHE_HASH_MISMATCH')
    return destination


def _git(repo, *args, timeout=60, protocol='file', reason='GIT_SOURCE_INVALID', lazy=False):
    # Do not inherit an outer checkout, object store or interactive prompt.
    env = {k: v for k, v in runtime_env().items() if not k.startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL=protocol, GIT_NO_REPLACE_OBJECTS='1',
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
    if not lazy:
        env.update(GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0')
    return checked(['git', '-c', 'core.hooksPath=' + os.devnull, '-c', 'fetch.fsckObjects=true',
                    '-C', repo, *args], timeout=timeout, env=env, reason=reason)


def _object_database(repo, *, bare):
    # A cache that needs an alternate or linked object store cannot travel
    # independently to another Mac. Check before any Git operation on a hit.
    gitdir = repo if bare else repo/'.git'
    database = gitdir/'objects'
    if (gitdir.is_symlink() or (gitdir/'commondir').exists()
            or any((gitdir/name).is_symlink() for name in ('commondir', 'HEAD', 'config', 'shallow'))
            or database.is_symlink() or not database.is_dir()
            or (database/'info/alternates').exists() or any(p.is_symlink() for p in database.rglob('*'))):
        raise ValidationError('GIT_SOURCE_INVALID', f'Nonlocal or missing object store: {repo}', 'BLOCKED')
    return database


def _verify_git(repo, commit, *, bare):
    if repo.is_symlink() or not repo.is_dir() or not (repo/'HEAD' if bare else repo/'.git/HEAD').is_file():
        raise ValidationError('GIT_SOURCE_INVALID', f'Invalid Git cache or checkout: {repo}', 'BLOCKED')
    _object_database(repo, bare=bare)
    head = _git(repo, 'rev-parse', '--verify', 'HEAD^{commit}')
    if head != commit:
        raise ValidationError('GIT_COMMIT_MISMATCH', f'{repo}: expected {commit}, found {head}', 'BLOCKED')
    _git(repo, 'fsck', '--full', '--no-reflogs', '--no-dangling', commit)
    if not bare and _git(repo, 'status', '--porcelain', '--untracked-files=all'):
        raise ValidationError('GIT_CHECKOUT_DIRTY', f'Checkout is not clean: {repo}', 'BLOCKED')


def _fetch(repo, url, commit, timeout):
    protocol = 'file' if url.startswith('file://') else 'https'
    _git(repo, 'fetch', '--depth=1', '--no-tags', '--no-recurse-submodules', url, commit,
         timeout=timeout, protocol=protocol, reason='GIT_FETCH_FAILED')
    if _git(repo, 'rev-parse', '--verify', 'FETCH_HEAD^{commit}') != commit:
        raise ValidationError('GIT_COMMIT_MISMATCH', f'Expected commit {commit}', 'BLOCKED')


def _verify_sparse(repo, commit, sparse):
    """Promisor fsck permits absent blobs. Check every required file separately."""
    _verify_git(repo, commit, bare=False)
    if _git(repo, 'rev-parse', 'HEAD^{tree}') != sparse['tree']:
        raise ValidationError('GIT_TREE_MISMATCH', f'Wrong tree for {commit}', 'BLOCKED')
    directory = sparse['directory'] + '/'
    required = set()
    for item in _git(repo, 'ls-tree', '-rz', 'HEAD').rstrip('\0').split('\0'):
        meta, path = item.split('\t', 1)
        if '/' in path and not path.startswith(directory):
            continue
        mode, kind, oid = meta.split()
        file = repo/path
        if (kind != 'blob' or mode not in ('100644', '100755') or file.is_symlink()
                or not file.is_file() or not file.resolve().is_relative_to(repo.resolve())
                or bool(file.stat().st_mode & 0o100) != (mode == '100755')):
            raise ValidationError('GIT_REQUIRED_FILE', f'Invalid or missing {file}', 'BLOCKED')
        data = file.read_bytes()
        actual = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        if actual != oid:
            raise ValidationError('GIT_BLOB_MISMATCH', str(file), 'BLOCKED')
        required.add(path)
    if sparse['license'] not in required or not any(p.startswith(directory) for p in required):
        raise ValidationError('GIT_REQUIRED_FILE', 'Missing license or source subtree', 'BLOCKED')
    # A disconnected cache must include the objects, even if files in its
    # working tree are intact. A partial clone's regular fsck cannot prove this.
    objects = _git(repo, 'rev-list', '--objects', '--missing=print', 'HEAD', '--', *sorted(required))
    if any(line.startswith('?') for line in objects.splitlines()):
        raise ValidationError('GIT_REQUIRED_OBJECT', 'Incomplete sparse Git object cache', 'BLOCKED')


def _sparse_fetch(stage, url, commit, sparse, timeout):
    protocol = 'file' if url.startswith('file://') else 'https'
    _git(stage, 'init', '--quiet')
    _git(stage, 'remote', 'add', 'origin', url)
    _git(stage, 'config', 'remote.origin.promisor', 'true')
    _git(stage, 'config', 'remote.origin.partialclonefilter', 'blob:none')
    _git(stage, 'fetch', '--depth=1', '--filter=blob:none', '--no-tags',
         '--no-recurse-submodules', 'origin', commit, protocol=protocol,
         timeout=timeout, reason='GIT_SPARSE_UNSUPPORTED')
    if _git(stage, 'rev-parse', '--verify', 'FETCH_HEAD^{commit}') != commit:
        raise ValidationError('GIT_COMMIT_MISMATCH', f'Expected commit {commit}', 'BLOCKED')
    # Cone mode includes the root files (including LICENSE) and the src tree.
    _git(stage, 'sparse-checkout', 'set', '--cone', sparse['directory'],
         reason='GIT_SPARSE_UNSUPPORTED')
    _git(stage, 'checkout', '--quiet', '--detach', commit, protocol=protocol, lazy=True,
         timeout=timeout, reason='GIT_SPARSE_UNSUPPORTED')
    _git(stage, 'remote', 'set-url', 'origin', 'disabled://offline')
    _verify_sparse(stage, commit, sparse)


def _materialize_sparse(repo, destination, commit, sparse):
    # Copy only this cache's objects, never its config, hooks or working files.
    database = _object_database(repo, bare=False)
    shutil.copytree(database, destination/'.git/objects', dirs_exist_ok=True)
    if (repo/'.git/shallow').is_file():
        shutil.copyfile(repo/'.git/shallow', destination/'.git/shallow')
    _git(destination, 'config', 'remote.origin.promisor', 'true')
    _git(destination, 'config', 'remote.origin.url', 'disabled://offline')
    _git(destination, 'sparse-checkout', 'set', '--cone', sparse['directory'])
    _git(destination, 'checkout', '--quiet', '--detach', commit)
    _verify_sparse(destination, commit, sparse)


def _publish_repo(stage, target):
    try:
        stage.rename(target)
    except OSError:
        # A concurrent fetch may have completed first. Check its bytes next.
        if not target.exists():
            raise


def cached_git(cache, name, pin, evidence, *, external=None, offline=False, timeout=3600, retries=2):
    commit = pin['commit']
    if not re.fullmatch('[0-9a-f]{40}', commit) or not pin['url'].startswith('https://'):
        raise ValidationError('GIT_PIN_INVALID', f'{name}: exact HTTPS Git pin required', 'ERROR')
    target = cache/f'{name}-{commit}.git'
    if not target.exists() and not target.is_symlink():
        sparse = pin.get('sparse')
        narrow = cache/f'{name}-{commit}.sparse'
        if sparse and (narrow.exists() or narrow.is_symlink()):
            _verify_sparse(narrow, commit, sparse)
            return narrow
        if sparse and not external and not offline:
            print(f'Fetching {name} sources and top-level files only.', flush=True)
            try:
                with tempfile.TemporaryDirectory(dir=cache) as tmp:
                    stage = Path(tmp)/'sparse'
                    stage.mkdir()
                    _retry(lambda: _sparse_fetch(stage, pin['url'], commit, sparse, timeout),
                           pin['url'] + ' (sparse)', evidence, 0)
                    _publish_repo(stage, narrow)
                _verify_sparse(narrow, commit, sparse)
                return narrow
            except ValidationError as exc:
                if exc.reason not in ('GIT_SPARSE_UNSUPPORTED', 'TOOL_TIMEOUT'):
                    raise
                print(f'Sparse transfer unavailable. Trying a full shallow fetch for {name}.', flush=True)
        if external:
            seed = external.expanduser()/name
            if not seed.is_dir():
                raise ValidationError('GIT_SEED_MISSING', str(seed), 'BLOCKED')
            url = seed.resolve().as_uri()
        elif offline:
            raise ValidationError('OFFLINE_CACHE_MISS', str(target), 'BLOCKED')
        else:
            url = pin['url']
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            stage = Path(tmp)/'repository'
            stage.mkdir()
            _git(stage, 'init', '--bare', '--quiet')
            _retry(lambda: _fetch(stage, url, commit, timeout), url, evidence, 0 if external else retries)
            _git(stage, 'update-ref', 'refs/heads/qe', commit)
            _git(stage, 'symbolic-ref', 'HEAD', 'refs/heads/qe')
            _verify_git(stage, commit, bare=True)
            _publish_repo(stage, target)
    _verify_git(target, commit, bare=True)
    return target


def checkout(repo, destination, commit, timeout, *, sparse=None):
    if destination.is_symlink() or (destination.exists() and any(destination.iterdir())):
        raise ValidationError('GIT_CHECKOUT_CONFLICT', str(destination), 'ERROR')
    destination.mkdir(exist_ok=True)
    _git(destination, 'init', '--quiet')
    if sparse and repo.suffix == '.sparse':
        _materialize_sparse(repo, destination, commit, sparse)
        return
    _fetch(destination, repo.resolve().as_uri(), commit, timeout)
    _git(destination, 'checkout', '--quiet', '--detach', commit)
    _verify_git(destination, commit, bare=False)


def prepare(args, pin, evidence):
    cache = args.cache_dir.expanduser().resolve()
    if cache in (Path('/'), Path.home()) or cache.is_relative_to(ROOT):
        raise ValidationError('CACHE_PROTECTED', 'Select a dedicated cache outside the manager package', 'ERROR')
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache/f"qe-7.5-{pin['sha256']}.tar.gz"
    if args.archive:
        local = args.archive.expanduser().resolve()
        _verify_archive(local, pin['sha256'], 'SOURCE_HASH_MISMATCH')
        url = local.as_uri()
    else:
        url = pin['url']
    print(f'Checking QE 7.5 archive ({archive})', flush=True)
    if args.offline and not args.archive:
        if not archive.exists():
            raise ValidationError('OFFLINE_CACHE_MISS', str(archive), 'BLOCKED')
        _verify_archive(archive, pin['sha256'], 'CACHE_HASH_MISMATCH')
    else:
        verified_download(url, pin['sha256'], archive, evidence, local=bool(args.archive),
                          timeout=args.download_timeout, retries=args.retries)
    with tarfile.open(archive) as tf:
        records = tf.extractfile(pin['root'] + '/external/submodule_commit_hash_records')
        upstream = {name: digest for digest, name in (line.split() for line in records.read().decode().splitlines())}
    repos = {}
    for name, spec in pin['external'].items():
        print(f"Checking {name} at {spec['commit']}", flush=True)
        if upstream.get(name) != spec['commit']:
            raise ValidationError('GIT_PIN_MISMATCH', f'{name}: pin disagrees with the QE archive', 'ERROR')
        repos[name] = cached_git(cache, name, spec, evidence, external=args.external_dir,
                                 offline=args.offline, timeout=args.download_timeout, retries=args.retries)
    print('QE archive and all external commits verified.', flush=True)
    metrics = {'cache': str(cache), 'offline': args.offline, 'source_sha256': pin['sha256'],
               'checkout': {name: 'sparse' if repo.suffix == '.sparse' else 'full' for name, repo in repos.items()},
               'external': {name: spec['commit'] for name, spec in pin['external'].items()}}
    return archive, repos, metrics


def source_options(parser):
    parser.add_argument('--cache-dir', type=Path, default=os.environ.get('QE_CACHE_DIR') or
                        Path.home()/'Library/Caches/qe-apple-silicon-build')
    parser.add_argument('--external-dir', type=Path, help='Local directory containing the three Git repositories')
    parser.add_argument('--fetch-only', action='store_true', help='Verify and cache all sources without compiling')
    parser.add_argument('--offline', action='store_true', help='Require cached or explicitly supplied local sources')
    parser.add_argument('--download-timeout', type=int, default=3600, help='Seconds per curl or git fetch attempt')
    parser.add_argument('--retries', type=int, choices=range(6), default=2, help='Additional network attempts')
    parser.add_argument('--configure-timeout', type=float, default=1200, help='Seconds allowed for CMake configure')


def validate_options(args):
    check_timeout(args.download_timeout)
    check_timeout(args.configure_timeout)
    if hasattr(args, 'build_timeout'):
        check_timeout(args.build_timeout)
    if args.fetch_only and args.activate:
        raise ValidationError('CONFIG_FETCH_ONLY', '--fetch-only cannot activate a release', 'ERROR')


def fetch_only(args, pin):
    c = Campaign(args.out_dir, ['verified_source'], profile='source-cache')
    def verify(log, work):
        _, _, metrics = prepare(args, pin, work.parent)
        return {'metrics': metrics}
    result = c.case('verified_source', None, validator=verify)
    if result['state'] == 'PASS':
        print('Verified source cache:', result['metrics']['cache'])
    else:
        print(result['reasons'], result.get('detail', ''))
    return c.finish()
