"""Verified curl downloads, clean CMake builds, and qualified atomic activation."""
from __future__ import annotations
import argparse
import contextlib
import errno
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from .core import Campaign, ROOT, ValidationError, executable, runtime_env, safe_new_directory, sha256, tree_manifest, utc, write_json
from .campaign import seed_spec, seed_validator
from .core import VALIDATION_REVISION, mpi_command
from .linkage import inspect_binary
from .evidence import inspect_run
from .prereqs import preflight
from . import sources
from .sources import verified_download  # Re-export for scripts/fetch_source.py.

PROGRAMS = {
    'core': ['pw.x','ph.x','bands.x','dos.x','projwfc.x','pp.x','q2r.x','matdyn.x'],
    'workstation': ['pw.x','ph.x','bands.x','dos.x','projwfc.x','pp.x','q2r.x','matdyn.x','cp.x','hp.x','neb.x','epw.x','pw2wannier90.x','wannier90.x','xspectra.x','all_currents.x','turbo_davidson.x','turbo_lanczos.x','turbo_eels.x','turbo_magnon.x','turbo_spectrum.x'],
}


def extract_archive(archive: Path, destination: Path) -> Path:
    if destination.exists():raise ValidationError('EXTRACT_EXISTS',str(destination),'ERROR')
    destination.mkdir()
    with tarfile.open(archive,'r:*') as tar:
        # Python's data filter blocks absolute paths, traversal, and escaping links.
        if not hasattr(tarfile,'data_filter'):
            raise ValidationError('PYTHON_UNSUPPORTED','Python with safe tarfile data_filter is required','BLOCKED')
        tar.extractall(destination,filter='data')
    children=list(destination.iterdir())
    if len(children)!=1 or not children[0].is_dir():
        raise ValidationError('ARCHIVE_LAYOUT','Archive must contain one root directory','ERROR')
    return children[0]


def check_history(log: Path):
    if log.is_symlink() or (log.exists() and (not log.is_file() or log.stat().st_nlink != 1)):
        raise ValidationError('ACTIVATION_CONFLICT', f'Invalid activation history destination: {log}', 'ERROR')
    if not log.exists():
        return
    try:
        with log.open('rb') as lines:
            for line in lines:
                previous = json.loads(line)
                if (not line.endswith(b'\n') or previous['state'] != 'PASS' or
                        not {'candidate', 'previous', 'qualification', 'qualification_sha256', 'utc'} <= previous.keys()):
                    raise ValueError('Unexpected activation history record')
    except (ValueError, TypeError, KeyError) as error:
        raise ValidationError('ACTIVATION_CONFLICT', f'Preserving invalid or incomplete history: {log}', 'ERROR') from error


def _discard_link(path):
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        print(f'Inspect retained activation link {path}: {error}', file=sys.stderr)


def _discard_stage(stage):
    try:
        stage.cleanup()
    except OSError as error:
        print(f'Inspect retained activation staging folder {stage.name}: {error}', file=sys.stderr)


def check_prefix(prefix: Path):
    """Protect both manager storage and unrelated current links."""
    releases = prefix/'releases'
    if releases.is_symlink() or (releases.exists() and not releases.is_dir()):
        raise ValidationError('INSTALL_PROTECTED', 'Use a dedicated, unlinked QE releases directory', 'ERROR')
    nested = any((ancestor/'.manager.lock').exists() and
                 prefix.relative_to(ancestor).parts[0] in ('releases', 'attempts', 'current')
                 for ancestor in prefix.parents)
    manager = prefix/'bin/qe-apple-silicon-build'
    if (nested or (prefix/'.manager.lock').exists() or (prefix/'.install-lock').exists() or
            (manager.is_file() and not manager.is_symlink()) or
            any((p/'bin/qe-apple-silicon-build').is_file() for p in releases.glob('*'))):
        raise ValidationError('INSTALL_PROTECTED',
                              f'{prefix} belongs to the manager. Choose a separate QE --install-prefix.', 'ERROR')
    check_history(prefix/'activation-history.jsonl')
    current = prefix/'current'
    if not current.is_symlink():
        if current.exists():
            raise ValidationError('ACTIVATION_CONFLICT', f'Preserving unrelated path: {current}', 'ERROR')
        return
    # Check the immediate destination, not the target of a chain of links.
    target = Path(os.path.abspath(prefix/current.readlink()))
    try:
        manifest = target/'release.json'
        pw = target/'bin/pw.x'
        if (target.parent != releases or target.is_symlink() or not target.is_dir() or current.resolve() != target
                or manifest.is_symlink() or not manifest.is_file() or (target/'bin').is_symlink()
                or pw.is_symlink() or not pw.is_file()):
            raise ValueError('Not a direct QE release')
        identity = json.loads(manifest.read_text())
        if (identity['schema'] != 1 or identity['source']['root'] != 'q-e-qe-7.5'
                or identity['profile'] not in PROGRAMS
                or identity['binary_sha256']['pw.x'] != sha256(pw)):
            raise ValueError('Not a QE release manifest')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValidationError('ACTIVATION_CONFLICT',
                              f'Cannot establish QE ownership of {current}. Preserved it unchanged.', 'ERROR') from exc


def check_volume(directory: Path, *, symlinks=True):
    """Test the required operations before fetching sources or starting CMake."""
    try:
        with tempfile.TemporaryDirectory(dir=directory) as temp:
            probe = Path(temp)/'probe'
            probe.touch(mode=0o700)
            if not os.access(probe, os.X_OK):
                raise PermissionError('Cannot execute programs from this volume')
            if symlinks:
                (Path(temp)/'link').symlink_to(probe.name)
    except OSError as exc:
        if exc.errno in (errno.ENOSPC, errno.EDQUOT):
            raise
        raise ValidationError('FILESYSTEM_UNSUPPORTED',
                              f'{directory}: use a writable volume such as APFS with executable permissions '
                              f'and symbolic links ({exc})', 'BLOCKED') from exc


@contextlib.contextmanager
def activation_lock(prefix: Path):
    prefix.mkdir(parents=True, exist_ok=True)
    lock = prefix/'.activation-lock'
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValidationError('ACTIVATION_LOCKED', f'Another activation or retained interrupted lock exists: {lock}', 'BLOCKED') from exc
    try:
        write_json(lock/'owner.json', {'pid':os.getpid(), 'utc':utc(), 'token':uuid.uuid4().hex})
        yield
    finally:
        try:
            for path in lock.glob('owner.json.*.tmp'):
                path.unlink(missing_ok=True)
            (lock/'owner.json').unlink(missing_ok=True)
            lock.rmdir()
        except OSError as error:
            # A cleanup warning must not invalidate a committed activation.
            print(f'Inspect retained activation lock {lock}: {error}', file=sys.stderr)


def _dependency_hashes(linkage: dict) -> dict:
    return {path: item['sha256'] for path, item in linkage['closure'].items()}


def _verify_inventory(candidate: Path, manifest: dict):
    """The full installed program list can be larger than the core check."""
    names = set(manifest['binary_sha256'])
    if not set(PROGRAMS[manifest['profile']]) <= names:
        raise ValidationError('RELEASE_INCOMPLETE', 'Missing required programs', 'BLOCKED')
    if names != set(manifest.get('dependencies', {})):
        raise ValidationError('DEPENDENCY_MANIFEST_MISSING', 'Inconsistent dependency inventory', 'BLOCKED')
    installed = {p.name for p in (candidate/'bin').iterdir()
                 if p.name.endswith('.x') or (p.is_file() and os.access(p, os.X_OK))}
    if names != installed:
        raise ValidationError('RELEASE_INVENTORY', ', '.join(sorted(names ^ installed)), 'BLOCKED')


def _verify_qualification_linkage(candidate: Path, manifest: dict, inventory: dict):
    """Compare the sealed check-time snapshot with the original build."""
    if set(inventory) != set(PROGRAMS['core']):
        raise ValidationError('QUALIFICATION_COVERAGE', 'Expected the eight core linkage records', 'BLOCKED')
    for name, linkage in inventory.items():
        path = str(candidate/'bin'/name)
        closure = _dependency_hashes(linkage)
        if (linkage.get('executable') != path or path not in closure or
                closure[path] != manifest['binary_sha256'].get(name)):
            raise ValidationError('QUALIFICATION_BINARY_DRIFT', path, 'BLOCKED')
        if closure != manifest.get('dependencies', {}).get(name):
            raise ValidationError('QUALIFICATION_DEPENDENCY_DRIFT',
                                  f'{name}: dependencies during qualification differed from the build', 'BLOCKED')


def verify_core(candidate: Path, qualification: Path, manifest: dict):
    """Bind every mandatory calculation to this exact release and campaign."""
    root = qualification.parent
    if qualification.name != 'summary.json' or qualification.is_symlink():
        raise ValidationError('QUALIFICATION_IDENTITY', 'Use the original run summary.json', 'BLOCKED')
    record = json.loads(qualification.read_text())
    campaign = json.loads((root/'campaign.json').read_text())
    if campaign.get('suite') != str((candidate/'bin').resolve()):
        raise ValidationError('QUALIFICATION_IDENTITY', 'Qualification belongs to a different suite', 'BLOCKED')
    if manifest['profile'] != 'core' or campaign.get('profile') != 'core':
        raise ValidationError('QUALIFICATION_SCOPE', 'Only core has a complete activation contract', 'BLOCKED')
    if campaign.get('validation_revision') != VALIDATION_REVISION:
        raise ValidationError('QUALIFICATION_OUTDATED',
                              f'Activation requires validation revision {VALIDATION_REVISION}. Rerun check --profile core.', 'BLOCKED')
    required = {'linkage', 'pw_scf_ph', 'upstream_seed', 'pw_scf', 'pw_bands', 'bands_post', 'pw_nscf',
                'dos', 'projwfc', 'pp_charge', 'ph_gamma', 'ph_grid', 'q2r_ifc', 'matdyn_gamma',
                'scf_rank_1', 'scf_rank_2', 'scf_rank_4', 'reference_and_peer_agreement',
                'scf_repeat_0', 'scf_repeat_1', 'scf_repeat_2'}
    if not required.issubset(campaign['expected_cases']):
        raise ValidationError('QUALIFICATION_COVERAGE', 'Missing mandatory core cases', 'BLOCKED')
    if not {'campaign.json', 'dataset.json', 'workflow-artifacts.json'} <= record.get('result_files', {}).keys():
        raise ValidationError('QUALIFICATION_OUTDATED', 'Rerun check with the current validators', 'BLOCKED')
    if not inspect_run(root, include_install=False)['complete']:
        raise ValidationError('QUALIFICATION_EVIDENCE_DRIFT', 'Recheck the retained run with status', 'BLOCKED')
    if campaign.get('release_sha256') != sha256(candidate/'release.json'):
        raise ValidationError('QUALIFICATION_RELEASE_DRIFT',
                              'The release manifest changed or was absent during qualification', 'BLOCKED')
    environment = json.loads((root/'environment.json').read_text())
    if not environment.get('platform') or environment['platform'] != manifest['toolchain']['platform']:
        raise ValidationError('QUALIFICATION_PLATFORM_DRIFT',
                              'Platform during qualification differed from the build', 'BLOCKED')
    data = json.loads((root/'dataset.json').read_text())
    contract = json.loads((ROOT/'profiles/silicon-workflow.json').read_text())
    if (data.get('schema') != 2 or data.get('engine') != 'manual'
            or data['settings']['fixture'] != contract['id']):
        raise ValidationError('QUALIFICATION_OUTDATED', 'Current silicon fixture required', 'BLOCKED')
    programs = {'bands_post':'bands.x', 'dos':'dos.x', 'projwfc':'projwfc.x', 'pp_charge':'pp.x',
                'ph_gamma':'ph.x', 'ph_grid':'ph.x', 'q2r_ifc':'q2r.x', 'matdyn_gamma':'matdyn.x'}
    for case in record['cases']:
        name = case['case']
        if (any(item.get('passed') is not True for item in case['assertions']) or
                (not case['assertions'] and name not in {'linkage','pw_bands','pw_nscf','pw_scf_ph'})):
            raise ValidationError('QUALIFICATION_ASSERTION_FAILED', name, 'BLOCKED')
        if name == 'linkage':
            snapshot = root/case['evidence']/'work/suite-manifest.json'
            _verify_qualification_linkage(candidate, manifest, json.loads(snapshot.read_text()))
            continue
        if name == 'reference_and_peer_agreement':
            continue
        invocation = json.loads((root/case['evidence']/'manifest.json').read_text())
        binary = programs.get(name, 'pw.x')
        path = str(candidate/'bin'/binary)
        if (path not in invocation['command'] or
                invocation['executables'].get(path) != manifest['binary_sha256'][binary]):
            raise ValidationError('QUALIFICATION_BINARY_DRIFT', path, 'BLOCKED')
        ranks = case['metrics']['observed_ranks']
        if (str(ranks) != invocation['command'][2] or invocation['command'][1] != '-np' or
                (name.startswith('scf_rank_') and name != f'scf_rank_{ranks}')):
            raise ValidationError('QUALIFICATION_RANK_DRIFT', name, 'BLOCKED')


def switch_current(prefix: Path, candidate: Path, qualification: Path, *, receipts=None) -> dict:
    """Commit selection and receipts under one lock. Publish the final receipt last."""
    check_prefix(prefix)
    current = prefix/'current'
    previous = current.readlink() if current.is_symlink() else None
    history = {'state':'PASS', 'candidate':str(candidate),
               'previous':str(current.resolve()) if previous else None,
               'qualification':str(qualification), 'qualification_sha256':sha256(qualification), 'utc':utc()}
    log = prefix/'activation-history.jsonl'

    # Stage receipts on the run volume and both links on the prefix volume.
    # Reverting the selection must not require allocating a fresh symlink.
    with contextlib.ExitStack() as stack:
        if receipts is not None:
            root, receipt = receipts
            for path in (root/'activation.json', root/'install-result.json'):
                if path.exists() or path.is_symlink():
                    raise ValidationError('ACTIVATION_CONFLICT', f'Existing installation record: {path}', 'ERROR')
            directory = tempfile.TemporaryDirectory(dir=root)
            stack.callback(_discard_stage, directory)
            stage = Path(directory.name)
            receipt['utc'] = history['utc']
            write_json(stage/'activation.json', history)
            write_json(stage/'install-result.json', receipt)
        pending = prefix/('.current-'+uuid.uuid4().hex)
        backup = prefix/('.previous-'+uuid.uuid4().hex)
        pending.symlink_to(candidate.relative_to(prefix))
        stack.callback(_discard_link, pending)
        if previous is not None:
            backup.symlink_to(previous)
        switched = published = preserve_backup = False
        try:
            with log.open('ab', buffering=0) as file:
                offset = file.tell()
                os.replace(pending, current)
                switched = True
                line = (json.dumps(history)+'\n').encode()
                if file.write(line) != len(line):
                    raise OSError(errno.ENOSPC, 'Incomplete activation history write')
                os.fsync(file.fileno())
            # Include close failures above in rollback. A killed process must
            # never leave an ACTIVATED receipt before the selection is real.
            if receipts is not None:
                os.replace(stage/'activation.json', root/'activation.json')
                published = True
                os.replace(stage/'install-result.json', root/'install-result.json')
        except BaseException:
            if switched:
                try:
                    if previous is None:
                        current.unlink()
                    else:
                        os.replace(backup, current)
                except OSError as error:
                    preserve_backup = True
                    raise ValidationError('ACTIVATION_RECOVERY_REQUIRED',
                                          f'Inspect {current}, prior target {previous} and {backup}: '
                                          f'{error}', 'ERROR') from error
                try:
                    os.truncate(log, offset)
                finally:
                    if published:
                        (root/'activation.json').unlink(missing_ok=True)
            raise
        finally:
            if not preserve_backup:
                _discard_link(backup)
    return history


def activate(prefix: Path, candidate: Path, qualification: Path, *, receipts=None) -> dict:
    prefix = prefix.resolve()
    check_prefix(prefix)
    if ((prefix/'releases').is_symlink() or candidate.is_symlink() or
            candidate.resolve().parent != prefix/'releases' or (candidate/'bin').is_symlink()):
        raise ValidationError('ACTIVATION_BOUNDARY', 'Candidate must be a direct release under this prefix', 'ERROR')
    candidate = candidate.resolve()
    if (candidate/'release.json').is_symlink():
        raise ValidationError('ACTIVATION_BOUNDARY', 'Expected an unlinked release manifest', 'ERROR')
    manifest = json.loads((candidate/'release.json').read_text())
    verify_core(candidate, qualification, manifest)
    if manifest.get('schema') != 1 or manifest.get('source', {}).get('root') != 'q-e-qe-7.5':
        raise ValidationError('SUITE_MANIFEST', 'Expected a managed QE 7.5 release manifest', 'BLOCKED')
    _verify_inventory(candidate, manifest)
    inventory = {}
    for name in manifest['binary_sha256']:
        executable(candidate/'bin',name)
        actual=inspect_binary(candidate/'bin'/name, inventory)
        closure = _dependency_hashes(actual)
        if closure!=manifest['dependencies'][name]:
            raise ValidationError('DEPENDENCY_DRIFT',f'{name}: dependency closure changed; requalification is required','BLOCKED')
    if manifest['toolchain']['platform']!=platform.platform():
        raise ValidationError('PLATFORM_DRIFT','macOS/architecture changed since qualification','BLOCKED')
    with activation_lock(prefix):
        return switch_current(prefix, candidate, qualification, receipts=receipts)


def _record_suite(work: Path, release: Path, suite: dict) -> dict:
    """Seal the exact program inventory used to produce the release."""
    manifest = json.loads((release/'release.json').read_text())
    _verify_inventory(release, manifest)
    if {name: item['sha256'] for name, item in suite.items()} != manifest['binary_sha256']:
        raise ValidationError('RELEASE_INVENTORY', 'Suite hashes differ from release.json', 'BLOCKED')
    path = work/'suite.json'
    write_json(path, suite)
    return {'metrics': {'programs': len(suite), 'suite_manifest_sha256': sha256(path)}}


def build(args) -> int:
    sources.validate_options(args)
    pin=json.loads((ROOT/'profiles/sources.json').read_text())['qe-7.5']
    if args.fetch_only:
        return sources.fetch_only(args, pin)
    prefix = args.install_prefix.expanduser().resolve()
    if prefix in (Path('/'), Path.home().resolve()) or prefix.is_relative_to(ROOT):
        raise ValidationError('INSTALL_PROTECTED', 'Install outside the manager and source tree', 'ERROR')
    check_prefix(prefix)
    toolchain=preflight(args.backend,args.blas_library,args.fftw_root,deep=True)
    jobs=int(args.jobs)
    if jobs<1 or jobs>min(8,os.cpu_count() or 1):raise ValidationError('BUILD_JOBS','Use a positive job count within the CPU count and the eight-job limit','ERROR')
    profile=args.profile
    if args.activate and profile!='core':
        raise ValidationError('QUALIFICATION_SCOPE','Automatic activation supports only --profile core; comprehensive workstation qualification and independent review remain required','BLOCKED')
    expected=['verified_source','configure','build','suite_manifest','upstream_qualification']
    prefix.mkdir(parents=True, exist_ok=True)
    check_volume(prefix, symlinks=args.activate)
    c=Campaign(args.out_dir,expected,profile='build-'+profile)
    release=prefix/'releases'/('qe-7.5-'+args.backend+'-'+uuid.uuid4().hex[:10])
    release.mkdir(parents=True,exist_ok=False)
    write_json(c.root/'candidate.json',{'path':str(release),'profile':profile,'activation_requested':args.activate})
    write_json(c.root/'toolchain.json',toolchain)
    try:
        check_volume(c.root/'work')
        free=shutil.disk_usage(c.root).free
        write_json(c.root/'resources.json',{'free_bytes':free,'required_free_bytes':8*1024**3,'build_jobs':jobs,'logical_cpus':os.cpu_count(),'scope':'Conservative build disk admission; runtime memory needs remain calculation dependent'})
        if free<8*1024**3:raise ValidationError('DISK_BUDGET','At least 8 GiB free is required before a clean build','BLOCKED')
        src = c.root/'work/source'/pin['root']
        def source_check(log, work):
            archive, repos, metrics = sources.prepare(args, pin, work.parent)
            if extract_archive(archive, src.parent) != src:
                raise ValidationError('ARCHIVE_LAYOUT', 'Unexpected QE source root', 'ERROR')
            for name, repo in repos.items():
                sources.checkout(repo, src/'external'/name, pin['external'][name]['commit'],
                                 args.download_timeout, sparse=pin['external'][name].get('sparse'))
            return {'metrics': metrics}

        r = c.case('verified_source', None, validator=source_check)
        if r['state'] != 'PASS':
            print(r['reasons'], r.get('detail', ''), file=sys.stderr)
        bld = c.root/'work/build'
        blas = toolchain['blas_library']
        # Dependencies are local now. Do not let CMake launch another network fetch.
        cmake = [toolchain['tools']['cmake'], '-E', 'env', 'GIT_ALLOW_PROTOCOL=file',
                 'GIT_TERMINAL_PROMPT=0', toolchain['tools']['cmake']]
        command = [*cmake, '-S', str(src), '-B', str(bld), '-DCMAKE_BUILD_TYPE=Release',
                   '-DCMAKE_C_COMPILER=' + toolchain['tools']['mpicc'],
                   '-DCMAKE_Fortran_COMPILER=' + toolchain['tools']['mpif90'],
                   '-DQE_ENABLE_MPI=ON', '-DQE_ENABLE_OPENMP=OFF',
                   '-DQE_ENABLE_FOX=OFF', '-DQE_ENABLE_TEST=OFF',
                   '-DQE_FFTW_VENDOR=FFTW3',
                   '-DFFTW3_DOUBLE:FILEPATH=' + toolchain['fftw_library'],
                   '-DFFTW3_INCLUDE_DIRS:PATH=' + toolchain['fftw_include'],
                   '-DBLAS_LIBRARIES=' + blas, '-DLAPACK_LIBRARIES=' + blas,
                   '-DCMAKE_INSTALL_PREFIX=' + str(release)]
        r = c.case('configure', command, timeout=args.configure_timeout,
                   blocked='Source verification failed' if r['state'] != 'PASS' else None)
        r = c.case('build', [*cmake, '--build', str(bld), '--parallel', str(jobs)],
                   timeout=args.build_timeout, blocked='Configure failed' if r['state'] != 'PASS' else None)
        def suite_check(log,work):
            bin_dir=bld/'bin'
            manifest={}
            inventory = {}
            available=sorted(p.name for p in bin_dir.glob('*.x') if p.is_file())
            missing=set(PROGRAMS[profile])-set(available)
            if missing:raise ValidationError('BUILD_MODULE_MISSING',','.join(sorted(missing)),'BLOCKED')
            for name in available:
                exe=executable(bin_dir,name)
                shutil.copy2(exe,release/'bin'/name)
                manifest[name]={'sha256':sha256(release/'bin'/name),'linkage':inspect_binary(release/'bin'/name, inventory)}
            submodules={}
            for path in (src/'external').iterdir():
                if (path/'.git').exists():
                    proc=subprocess.run(['git','-C',str(path),'rev-parse','HEAD'],capture_output=True,text=True,check=True,timeout=30)
                    submodules[path.name]=proc.stdout.strip()
            if submodules != {name: spec['commit'] for name, spec in pin['external'].items()}:
                raise ValidationError('GIT_COMMIT_MISMATCH', 'Unexpected Git revision after building', 'BLOCKED')
            write_json(release/'release.json', {
                'schema': 1, 'source': pin, 'toolchain': toolchain, 'submodules': submodules,
                'profile': profile, 'required_programs': PROGRAMS[profile],
                'dependencies': {n: _dependency_hashes(v['linkage']) for n, v in manifest.items()},
                'binary_sha256': {n: v['sha256'] for n, v in manifest.items()}, 'created_utc': utc(),
                'qualification_scope': 'build completeness and upstream seed; broader capabilities require their explicit numerical records',
            })
            return _record_suite(work, release, manifest)
        (release/'bin').mkdir()
        r=c.case('suite_manifest',None,validator=suite_check,blocked='Build failed' if r['state']!='PASS' else None)
        text,spec=seed_spec()
        if r['state']=='PASS':command=mpi_command(executable(release/'bin','pw.x'),['-in','{input}'],2)
        else:command=None
        c.case('upstream_qualification',command,text=text,validator=seed_validator(spec,2),timeout=180,blocked='Suite incomplete' if r['state']!='PASS' else None)
    finally:
        result = c.finish()
        if result:
            installation_result(c.root, release, result, 'BUILD_FAILED')
    if result:
        return result
    return finish_install(c.root, release, prefix, args.activate)


def make_receipt(release, code, activation, detail=None):
    receipt = {'state': 'PASS' if code == 0 else 'INCOMPLETE', 'candidate': str(release),
               'activation': activation, 'utc': utc(), 'exit_code': code}
    if detail:
        receipt['detail'] = detail
    return receipt


def installation_result(root, release, code, activation, detail=None):
    receipt = make_receipt(release, code, activation, detail)
    write_json(root / 'install-result.json', receipt)
    print(json.dumps({'installation': receipt, 'output': str(root)}, indent=2))
    return code


def finish_install(root: Path, release: Path, prefix: Path, requested: bool):
    for path in (root/'activation.json', root/'install-result.json'):
        if path.exists() or path.is_symlink():
            raise ValidationError('ACTIVATION_CONFLICT', f'Existing installation record: {path}', 'ERROR')
    if not requested:
        return installation_result(root, release, 0, 'INACTIVE')
    # Qualify only the new release. Do not inherit shell selectors naming the
    # previous version. Ordinary user-facing check commands still reject conflict.
    env = runtime_env()
    for name in ('QE_BIN_PATH', 'QE_PW_BIN'):
        env.pop(name, None)
    cmd = [sys.executable, '-B', str(ROOT / 'scripts/validate_build.py'),
           '--qe-bin', str(release / 'bin'), '--profile', 'core',
           '--out-dir', str(root / 'qualification')]
    try:
        result = subprocess.run(cmd, env=env)
        if result.returncode:
            return installation_result(root, release, result.returncode, 'QUALIFICATION_FAILED')
        receipt = make_receipt(release, 0, 'ACTIVATED')
        activate(prefix, release, root / 'qualification/summary.json', receipts=(root, receipt))
    except (ValidationError, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        try:
            if not (root/'install-result.json').exists() and not (root/'install-result.json').is_symlink():
                installation_result(root, release, 2, 'ACTIVATION_FAILED', str(error))
        except OSError as receipt_error:
            print(f'Could not save failure receipt in {root}: {receipt_error}', file=sys.stderr)
        raise
    print(json.dumps({'installation': receipt, 'output': str(root)}, indent=2))
    return 0


def main(argv=None):
    p=argparse.ArgumentParser(description='Curl/source installer using existing tools; never invokes Homebrew')
    p.add_argument('--qe-tag',choices=['qe-7.5'],default='qe-7.5')
    p.add_argument('--install-prefix',type=Path,default=Path.home()/'.local/share/qe')
    p.add_argument('--archive',type=Path,help='Already downloaded archive; must match the frozen checksum')
    p.add_argument('--out-dir',type=Path)
    p.add_argument('--backend',choices=['openblas','accelerate'],default='openblas')
    p.add_argument('--blas-library',default=os.environ.get('QE_BLAS_LIBRARY'))
    p.add_argument('--fftw-root',type=Path,default=os.environ.get('QE_FFTW_ROOT'),help='Prefix containing FFTW3 headers and library')
    sources.source_options(p)
    p.add_argument('--jobs',type=int,default=2)
    p.add_argument('--profile',choices=list(PROGRAMS),default='core')
    p.add_argument('--build-timeout',type=float,default=3600)
    p.add_argument('--activate',action='store_true',help='Activate only after this explicitly selected qualification profile passes')
    args=p.parse_args(argv)
    try:return build(args)
    except (ValidationError, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        print(json.dumps({'state': getattr(exc, 'state', 'ERROR'),
                          'reason': getattr(exc, 'reason', 'INSTALL_ERROR'),
                          'detail': str(exc)}), file=sys.stderr)
        return 2

if __name__=='__main__':raise SystemExit(main())
