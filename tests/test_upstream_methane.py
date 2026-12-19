"""Offline controls for the pinned methane case. No QE or MPI runs here."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from qe_validation import core, upstream


class MethaneTests(unittest.TestCase):
    def test_guard_does_not_block_other_modules(self):
        for family, name, exe in [('tddfpt_CH4', 'CH4.pw.in', 'pw.x'),
                                  ('tddfpt_eels-si', 'Si.tddfpt-eels.in', 'turbo_eels.x'),
                                  ('tddfpt_eels-si', 'Si.tddfpt_pp_eels.in', 'turbo_spectrum.x'),
                                  ('tddfpt_magnons_fe', 'Fe.tddfpt_pp_magnons.in', 'turbo_spectrum.x')]:
            with self.subTest(name=name):
                self.assertIsNone(upstream._methane_block(
                    {'family':family, 'input':name, 'executable':exe}))

    def test_original_methane_keeps_inventory_but_only_starts_scf(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / 'source'
            suite = base / 'bin'
            tests = source / 'test-suite'
            family = tests / 'tddfpt_CH4'
            out = base / 'new'
            family.mkdir(parents=True)
            suite.mkdir()
            pw = suite / 'pw.x'
            pw.write_text('test double')
            pw.chmod(0o700)
            (tests / 'jobconfig').write_text(
                "[tddfpt_CH4/]\nprogram = TDDFPT\n"
                "inputs_args = ('CH4.pw.in', '1'), ('CH4.tddfpt.in', '2'), ('CH4.tddfpt_pp.in', '3')\n")
            (tests / 'userconfig.tmp').write_text(
                "[TDDFPT]\nextract_program = extract-tddfpt.sh\ntolerance = ((1e-6, 0, 'e1'),)\n")
            inputs = ['CH4.pw.in', 'CH4.tddfpt.in', 'CH4.tddfpt_pp.in']
            for i, name in enumerate(inputs, 1):
                (family / name).write_text("&control\n/\n" if i == 1 else "&lr_control\n ipol=1\n/\n")
                (family / f'benchmark.out.git.inp={name}.args={i}').write_text('test reference\n')
            # Even when finite-looking results and an old spectrum already
            # exist in the supplied source directory, neither may pass.
            (family / 'CH4.plot_chi.dat').write_text('chi_1_1= 0.0 1.0 0.0\n')
            (family / 'out').mkdir()
            (family / 'out/CH4.beta_gamma_z.1').write_text('0.0\n')
            original = core.tree_manifest(source)

            def fake_scf(command, cwd, attempt, timeout, stdin):
                (attempt / 'stdout.log').write_text(
                    'Program PWSCF v.7.5\nParallel version (MPI), running on 2 processors\n'
                    '! total energy = -15.77714687 Ry\nconvergence has been achieved\nJOB DONE.\n')
                (attempt / 'stderr.log').write_text('')
                return {'reason': None, 'exit_code': 0, 'detail': ''}

            with patch.dict(os.environ, {}, clear=True), \
                    patch.object(upstream, 'mpi_command', return_value=[str(pw)]) as launcher, \
                    patch.object(core, 'run_process', side_effect=fake_scf) as runner, \
                    patch.object(upstream, 'extract_metrics', return_value={'e1':[-15.77714687]}), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                result = upstream.main(['--source', str(source), '--pseudo-cache', str(base/'cache'),
                                        '--families', 'tddfpt_CH4', '--qe-bin', str(suite),
                                        '--out-dir', str(out)])
            self.assertEqual(result, 2)
            runner.assert_called_once()
            launcher.assert_called_once()
            self.assertEqual(launcher.call_args.args[0], pw.resolve())
            self.assertEqual(original, core.tree_manifest(source))
            summary = json.loads((out/'summary.json').read_text())
            self.assertEqual(summary['state'], 'INCOMPLETE')
            self.assertEqual(summary['expected_count'], 3)
            self.assertEqual([case['state'] for case in summary['cases']], ['PASS', 'BLOCKED', 'BLOCKED'])
            for case, reason in zip(summary['cases'][1:], ['QE75_CH4_SINGLE_AXIS', 'PREREQUISITE_FAILED']):
                self.assertEqual(case['reasons'], [reason])
                attempt = out / case['evidence']
                manifest = json.loads((attempt/'manifest.json').read_text())
                self.assertTrue(manifest['metadata']['blocked_before_launch'])
                self.assertFalse(manifest['command'])
                self.assertIn('ipol=1', (attempt/'input.in').read_text())
                self.assertFalse((attempt/'stdout.log').exists())


if __name__ == '__main__':
    unittest.main()
