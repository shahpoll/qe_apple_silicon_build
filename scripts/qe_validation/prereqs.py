"""Native macOS checks for the supported Open MPI toolchain and double FFTW."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from .core import ValidationError, runtime_env, stop_process_group


def checked(command, *, timeout=20, cwd=None, env=None, reason='TOOL_PROBE_FAILED'):
    """Bound the whole group, including wrappers and MPI child processes."""
    argv = list(map(str, command))
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env or runtime_env(), text=True,
                                errors='replace', start_new_session=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
    except OSError as exc:
        raise ValidationError(reason, f'{argv[0]}: {exc}', 'BLOCKED') from exc
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        stop_process_group(proc)
        raise ValidationError('TOOL_TIMEOUT', f'{argv[0]} exceeded {timeout}s', 'BLOCKED') from exc
    except BaseException:
        stop_process_group(proc)
        raise
    finally:
        proc.stdout.close()
        proc.stderr.close()
    if proc.returncode:
        detail = (err.strip() or out.strip())[-1500:]
        raise ValidationError(reason, f'{argv[0]} exited {proc.returncode}: {detail}', 'BLOCKED')
    return out.strip()


def _native_library(path, symbols, label):
    if not path.is_file():
        raise ValidationError(label + '_MISSING', str(path), 'BLOCKED')
    path = path.resolve()
    arch = checked(['lipo', '-archs', path], reason=label + '_INVALID').split()
    if 'arm64' not in arch:
        raise ValidationError('ARCHITECTURE_MISMATCH', f'{path} has no arm64 slice', 'BLOCKED')
    exports = checked(['nm', '-arch', 'arm64', '-gjU', path], reason=label + '_INVALID')
    missing = set(symbols) - set(exports.splitlines())
    if missing:
        raise ValidationError(label + '_INVALID', f'{path} lacks {sorted(missing)}', 'BLOCKED')
    return str(path)


def libraries(backend, blas, fftw_root):
    # Explicit selections always win, including when they are invalid.
    prefixes = [Path('/opt/homebrew'), Path('/opt/local'), Path('/usr/local')]
    blas_path = '-framework Accelerate'
    if backend == 'openblas':
        if not blas:
            roots = [Path('/opt/homebrew/opt/openblas'), *prefixes]
            blas = next((p/'lib/libopenblas.dylib' for p in roots
                         if (p/'lib/libopenblas.dylib').is_file()), None)
        if not blas or not Path(blas).expanduser().is_file():
            raise ValidationError('BLAS_PATH_REQUIRED', 'Select --blas-library /path/to/libopenblas.dylib', 'BLOCKED')
        blas_path = _native_library(Path(blas).expanduser(),
                                    {'_openblas_get_config', '_dgemm_', '_dgesv_'}, 'OPENBLAS')
    roots = ([Path(fftw_root).expanduser()] if fftw_root else
             [Path('/opt/homebrew/opt/fftw'), *prefixes])
    for root in roots:
        header = root/'include/fftw3.h'
        lib = root/'lib/libfftw3.dylib'
        if header.is_file() and lib.is_file():
            fftw = _native_library(lib, {'_fftw_plan_dft_1d', '_fftw_execute', '_fftw_destroy_plan'}, 'FFTW3')
            return {'blas_library': blas_path, 'fftw_library': fftw,
                    'fftw_include': str(header.parent.resolve())}
    raise ValidationError('FFTW3_MISSING', 'Select --fftw-root PREFIX containing '
                          'include/fftw3.h and lib/libfftw3.dylib', 'BLOCKED')


def _mpi(tools, launcher_version):
    wrappers = {}
    for name in ('mpif90', 'mpicc'):
        # The Open MPI dispatcher chooses its language by argv[0].
        def show(key):
            return checked([tools[name], '--showme:' + key], reason='MPI_WRAPPER_FAILED')
        wrappers[name] = {'compiler': show('command'), 'version': show('version'),
                          'libdirs': show('libdirs')}
    versions = [re.search(r'Open MPI\)?\s+([\d.]+)', text)
                for text in [launcher_version, *(w['version'] for w in wrappers.values())]]
    bins = {Path(tools[name]).resolve().parent for name in ('mpirun', 'mpicc', 'mpif90')}
    if (not all(versions) or len({v[1] for v in versions}) != 1 or len(bins) != 1
            or not wrappers['mpif90']['libdirs']
            or wrappers['mpif90']['libdirs'] != wrappers['mpicc']['libdirs']):
        raise ValidationError('MPI_MISMATCH', 'Use mpirun, mpicc and mpif90 from one Open MPI installation', 'BLOCKED')
    for name, info in wrappers.items():
        compiler = shlex.split(info['compiler'])
        path = shutil.which(compiler[0]) if compiler else None
        if not path or (name == 'mpif90' and Path(path).resolve() != Path(tools['gfortran']).resolve()):
            raise ValidationError('MPI_COMPILER_MISMATCH', f'{name} selects {info["compiler"]!r}. '
                                  'Check PATH and the Open MPI compiler selection', 'BLOCKED')
    return wrappers


_C_PROBE = """#include <mpi.h>
#include <fftw3.h>
int check_fft(void) {
    int size = 0;
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    fftw_complex in[2] = {{1,0},{2,0}}, out[2];
    fftw_plan p = fftw_plan_dft_1d(2, in, out, FFTW_FORWARD, FFTW_ESTIMATE);
    if (!p) return 1;
    fftw_execute(p);
    fftw_destroy_plan(p);
    return size != 2 || out[0][0] != 3 || out[1][0] != -1;
}
"""

_F_PROBE = """program check
  use mpi
  use iso_c_binding
  implicit none
  interface
    integer(c_int) function check_fft() bind(C)
      import c_int
    end function
  end interface
  integer :: ierr, rank, n, info, pivot(1), sumrank
  real(c_double) :: a(1,1), b(1,1), c(1,1)
  call MPI_Init(ierr)
  call MPI_Comm_rank(MPI_COMM_WORLD, rank, ierr)
  call MPI_Comm_size(MPI_COMM_WORLD, n, ierr)
  call MPI_Allreduce(rank, sumrank, 1, MPI_INTEGER, MPI_SUM, MPI_COMM_WORLD, ierr)
  if (n /= 2 .or. sumrank /= 1 .or. ierr /= 0) error stop 1
  if (check_fft() /= 0) error stop 2
  a = 2d0
  b = 6d0
  c = 0d0
  call dgemm('N','N',1,1,1,1d0,a,1,b,1,0d0,c,1)
  call dgesv(1,1,a,1,pivot,b,1,info)
  if (info /= 0 .or. b(1,1) /= 3d0 .or. c(1,1) /= 12d0) error stop 3
  if (rank == 0) print *, 'QE_PROBE_OK_2_RANKS'
  call MPI_Finalize(ierr)
end program
"""


def deep_probe(info):
    tools = info['tools']
    with tempfile.TemporaryDirectory(prefix='qe-toolcheck-') as temp:
        work = Path(temp)
        (work/'probe.c').write_text(_C_PROBE)
        (work/'probe.f90').write_text(_F_PROBE)
        checked([tools['mpicc'], '-I' + info['fftw_include'], '-c', 'probe.c'],
                cwd=work, timeout=60, reason='C_PROBE_FAILED')
        blas = [info['blas_library']] if info['backend'] == 'openblas' else ['-framework', 'Accelerate']
        checked([tools['mpif90'], 'probe.f90', 'probe.o', *blas, info['fftw_library'], '-o', 'probe.x'],
                cwd=work, timeout=60, reason='LINK_PROBE_FAILED')
        out = checked([tools['mpirun'], '-np', '2', '--bind-to', 'none', work/'probe.x'],
                      cwd=work, timeout=60, reason='MPI_PROBE_FAILED')
        if out.count('QE_PROBE_OK_2_RANKS') != 1:
            raise ValidationError('MPI_PROBE_FAILED', 'Two-rank MPI/BLAS/FFTW probe did not confirm success', 'BLOCKED')
    return 'PASS'


def preflight(backend, blas, fftw_root=None, *, deep=False):
    if sys.version_info < (3, 12):
        raise ValidationError('PYTHON_UNSUPPORTED', 'Python 3.12+ is required', 'BLOCKED')
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise ValidationError('PLATFORM_UNSUPPORTED', 'Native arm64 macOS is required', 'BLOCKED')
    names = ['curl', 'git', 'cmake', 'mpif90', 'mpicc', 'mpirun', 'gfortran', 'clang', 'otool', 'lipo', 'nm', 'file']
    tools = {name: shutil.which(name) for name in names}
    if os.environ.get('QE_MPI_LAUNCHER'):
        tools['mpirun'] = shutil.which(os.environ['QE_MPI_LAUNCHER'])
    missing = [name for name, path in tools.items() if not path]
    if missing:
        raise ValidationError('PREREQUISITE_MISSING', 'Missing tools: ' + ', '.join(missing), 'BLOCKED')
    sdk = checked(['xcode-select', '-p'], reason='SDK_MISSING')
    checked(['xcrun', '--sdk', 'macosx', '--show-sdk-path'], reason='SDK_MISSING')
    versions = {name: checked([tools[name], '--version']).splitlines()[:2]
                for name in ('cmake', 'gfortran', 'mpirun', 'git', 'clang', 'curl')}
    version = re.search(r'cmake version (\d+)\.(\d+)', ' '.join(versions['cmake']))
    if not version or tuple(map(int, version.groups())) < (3, 20):
        raise ValidationError('CMAKE_VERSION', 'QE 7.5 requires CMake 3.20 or newer', 'BLOCKED')
    mpi = _mpi(tools, ' '.join(versions['mpirun']))
    info = {'tools': {n: str(Path(p).absolute()) for n, p in tools.items()},
            'tool_realpaths': {n: str(Path(p).resolve()) for n, p in tools.items()},
            'versions': versions, 'mpi_wrappers': mpi, 'sdk': sdk, 'backend': backend,
            'platform': platform.platform(), **libraries(backend, blas, fftw_root)}
    info['deep_probe'] = deep_probe(info) if deep else 'NOT_RUN'
    return info
