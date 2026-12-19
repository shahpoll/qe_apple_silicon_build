"""Tool discovery and compile probe regression tests, with no dependency installs."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from qe_validation import prereqs
from qe_validation.core import ValidationError


class PrerequisiteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def rejected(self, reason, function, *args, **kwargs):
        with self.assertRaises(ValidationError) as exc:
            function(*args, **kwargs)
        self.assertEqual(reason, exc.exception.reason)

    def test_wrong_file_is_not_openblas(self):
        path = self.root/'README.md'
        path.write_text('not an arm64 library')
        self.rejected('OPENBLAS_INVALID', prereqs.libraries, 'openblas', path, self.root)

    def test_explicit_missing_library_blocks_auto_discovery(self):
        self.rejected('BLAS_PATH_REQUIRED', prereqs.libraries, 'openblas', self.root/'missing', None)

    def test_fftw_header_required_even_for_accelerate(self):
        (self.root/'lib').mkdir()
        (self.root/'lib/libfftw3.dylib').touch()
        self.rejected('FFTW3_MISSING', prereqs.libraries, 'accelerate', None, self.root)

    def test_wrong_architecture_and_missing_symbols(self):
        lib = self.root/'library'
        lib.touch()
        with mock.patch.object(prereqs, 'checked', return_value='x86_64'):
            self.rejected('ARCHITECTURE_MISMATCH', prereqs._native_library, lib, {'_dgesv_'}, 'OPENBLAS')
        with mock.patch.object(prereqs, 'checked', side_effect=['arm64', '_dgemm_']):
            self.rejected('OPENBLAS_INVALID', prereqs._native_library, lib, {'_dgesv_'}, 'OPENBLAS')

    def test_wrapper_probe_exit_is_checked(self):
        self.rejected('MPI_WRAPPER_FAILED', prereqs._mpi, {'mpif90': '/usr/bin/false'}, 'Open MPI 5.0.8')

    def test_wrapper_and_launcher_must_match(self):
        outputs = ['gfortran', 'mpif90: Open MPI 5.0.8', '/lib',
                   'clang', 'mpicc: Open MPI 5.0.8', '/lib']
        tools = {name: '/opt/bin/' + name for name in ('mpif90', 'mpicc', 'mpirun')}
        with mock.patch.object(prereqs, 'checked', side_effect=outputs):
            self.rejected('MPI_MISMATCH', prereqs._mpi, tools, 'mpirun (Open MPI) 4.1.1')

    def test_cmake_minimum(self):
        def probe(argv, **kwargs):
            if argv[0] == '/tools/cmake':
                return 'cmake version 3.19.1'
            return 'ok'

        with (mock.patch.object(prereqs.platform, 'system', return_value='Darwin'),
              mock.patch.object(prereqs.platform, 'machine', return_value='arm64'),
              mock.patch.object(prereqs.shutil, 'which', side_effect=lambda name: '/tools/' + name),
              mock.patch.object(prereqs, 'checked', side_effect=probe)):
            self.rejected('CMAKE_VERSION', prereqs.preflight, 'openblas', None)

    def test_probe_rejects_launcher_that_only_exits_zero(self):
        info = {'tools': {name: '/usr/bin/true' for name in ('mpicc', 'mpif90', 'mpirun')},
                'backend': 'openblas', 'blas_library': '/openblas', 'fftw_library': '/fftw',
                'fftw_include': '/include'}
        self.rejected('MPI_PROBE_FAILED', prereqs.deep_probe, info)

    def test_probe_timeout_terminates_children(self):
        marker = self.root/'survived'
        child = f'import time, pathlib; time.sleep(0.8); pathlib.Path({str(marker)!r}).touch()'
        parent = f'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c",{child!r}]); time.sleep(5)'
        self.rejected('TOOL_TIMEOUT', prereqs.checked, [sys.executable, '-c', parent], timeout=0.3)
        time.sleep(0.9)
        self.assertFalse(marker.exists())
