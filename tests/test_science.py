"""Synthetic scientific validator tests. These do not exercise a real QE installation."""
import itertools
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from qe_validation.analysis import check_pair, compare_bands
from qe_validation.bands import HARTREE_EV, band_metrics, silicon_contract, silicon_path
from qe_validation.core import ValidationError, completion, pw_metrics
from qe_validation.silicon import (dos_checks, force_constant_checks, matdyn_checks,
                                   pdos_checks, phonon_checks)


class ScienceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)

    def reject(self, reason, func, *args, **kwargs):
        with self.assertRaises(ValidationError) as ctx:
            func(*args, **kwargs)
        self.assertEqual(ctx.exception.reason, reason)

    def passed(self, checked):
        self.assertTrue(checked['assertions'])
        self.assertTrue(all(x['passed'] for x in checked['assertions']))

    def test_solver_contract(self):
        contract = silicon_contract()
        self.assertEqual(contract['bands_solver']['diago_david_ndim'], 4)
        self.assertIn('diago_david_ndim=4', (Path(__file__).resolve().parents[1] /
                                              'inputs/Si.bands.in').read_text())

    def test_eigenvalue_warning_even_after_success_marker(self):
        text = 'Program PWSCF v.7.5\nc_bands:  1 eigenvalues not converged\nJOB DONE.\n'
        for calculation in ('bands', 'nscf'):
            self.reject('EIGENVALUES_NOT_CONVERGED', pw_metrics, text, calculation=calculation)
        self.reject('EIGENVALUES_NOT_CONVERGED', completion, text)

    def test_transient_scf_requires_later_iteration_and_convergence(self):
        warn = 'iteration #1\nc_bands: 1 eigenvalues not converged\n'
        final = '! total energy = -2.0D+01 Ry\nconvergence has been achieved\nJOB DONE.\n'
        self.reject('EIGENVALUES_NOT_CONVERGED', pw_metrics, warn + final)
        value = pw_metrics(warn + 'iteration # 2\n' + final)
        self.assertEqual(value['total_energy_ry'], -20)
        self.reject('EIGENVALUES_NOT_CONVERGED', pw_metrics, warn + 'iteration # 2\n' + warn + final)

    def band_files(self):
        xml = self.work / 'bands.xml'
        gnu = self.work / 'bands.gnu'
        steps = []
        grid = []
        distance = 0
        previous = (0., 0., 0.)
        for i, point in enumerate(silicon_path()):
            distance += math.dist(point, previous)
            grid.append(distance)
            previous = point
            values = [-4, -3, -2, 0 if i == 0 else -1, 1.12345678 if i == 5 else 2, 3, 4, 5]
            ev = ' '.join(f'{x/HARTREE_EV:.15e}'.replace('e', 'D') for x in values)
            xyz = ' '.join(str(x) for x in point)
            steps.append(f'<ks_energies><k_point>{xyz}</k_point>'
                         f'<eigenvalues size="8">{ev}</eigenvalues></ks_energies>')
        xml.write_text('<espresso><input><control_variables><calculation>bands</calculation>'
                       '</control_variables></input><output><band_structure><nbnd>8</nbnd>'
                       '<nks>201</nks><nelec>8.0</nelec><lsda>false</lsda>'
                       '<noncolin>false</noncolin><spinorbit>false</spinorbit>'
                       + ''.join(steps) + '</band_structure></output></espresso>')
        blocks = []
        for j, energy in enumerate([-4, -3, -2, -1, 2, 3, 4, 5]):
            values = [energy] * len(grid)
            if j == 3:
                values[0] = 0
            if j == 4:
                values[5] = 1.1235
            blocks.append('\n'.join(f'{x:.4f} {y:.4f}' for x,y in zip(grid, values)))
        gnu.write_text('\n\n'.join(blocks))
        return xml, gnu

    def test_xml_levels_preserve_gaps_below_print_precision(self):
        xml, gnu = self.band_files()
        values = band_metrics(xml, gnu)
        self.assertAlmostEqual(values['path_gap_ev'], 1.12345678, places=10)
        self.assertAlmostEqual(values['direct_path_gap_ev'], 2.0)
        gnu.write_text(gnu.read_text().replace('1.1235', '1.1225'))
        self.reject('BAND_XML_MISMATCH', band_metrics, xml, gnu)
        gnu.write_text('0 0\n')
        self.reject('BAND_COVERAGE', band_metrics, xml, gnu)

    def test_compare_xml_levels_detects_hidden_drift_and_allows_rounding_boundary(self):
        xml, gnu = self.band_files()
        left, right = self.work / 'left', self.work / 'right'

        def files(root, first):
            root.mkdir(exist_ok=True)
            old, new = (f'{x/HARTREE_EV:.15e}'.replace('e', 'D') for x in (-4, first))
            (root / 'silicon.bands.xml').write_text(xml.read_text().replace(old, new, 1))
            table = gnu.read_text().replace('-4.0000', f'{first:.4f}', 1)
            (root / 'silicon.bands.dat.gnu').write_text(table)

        files(left, -4.0)
        files(right, -4.00004)
        checked = compare_bands(left, right, 1e-5)
        self.assertEqual(checked['metrics']['xml_levels_compared'], 1608)
        levels, gaps = checked['assertions']
        self.assertAlmostEqual(levels['observed'], 4e-5)
        self.assertFalse(levels['passed'])
        self.assertTrue(gaps['passed'])
        files(left, -4.000049)
        files(right, -4.000051)
        self.passed(compare_bands(left, right, 1e-5))

    def test_xml_nonfinite_wrong_parent_and_wrong_path(self):
        xml, gnu = self.band_files()
        text = xml.read_text()
        xml.write_text(text.replace('>bands<', '>nscf<'))
        self.reject('PARENT_CALCULATION', band_metrics, xml, gnu)
        xml.write_text(text.replace('<k_point>0.0', '<k_point>1.0', 1))
        self.reject('GRID_MISMATCH', band_metrics, xml, gnu)
        xml.write_text(text.replace('>8.0<', '>NaN<'))
        self.reject('METRIC_NONFINITE', band_metrics, xml, gnu)

    def test_matdyn_rejects_header_and_truncation(self):
        path = self.work / 'silicon.freq'
        header = '&plot nbnd=6, nks=1 /\n'
        xyz = '0 0 0 0\n'
        modes = '0 0 0 5.147799D2 514.7799 514.7799\n'
        for payload in [header, header + xyz, header + xyz + '0 0 0', header + xyz + modes + '0']:
            path.write_text(payload)
            with self.assertRaises(ValidationError):
                matdyn_checks(path)
        path.write_text(header + xyz + modes)
        self.passed(matdyn_checks(path))
        path.write_text(header + xyz + modes.replace('514.7799', 'NaN'))
        self.reject('METRIC_NONFINITE', matdyn_checks, path)
        path.write_text(header + xyz + modes.replace('514.7799', '520'))
        self.assertFalse(matdyn_checks(path)['assertions'][-1]['passed'])

    def test_phonon_mode_indices_units_and_scope(self):
        log = 'Convergence has been achieved\n'
        for i, v in enumerate([-14.583015] * 3 + [514.573250] * 3, 1):
            log += f'freq ( {i}) = {v * .0299792458:.8e} [THz] = {v:.8e} [cm-1]\n'
        self.passed(phonon_checks(log))
        self.reject('MODE_COVERAGE', phonon_checks, log.replace('( 6)', '( 5)'))
        self.reject('METRIC_NONFINITE', phonon_checks, log.replace('5.14573250e+02', 'Inf'))
        self.reject('PH_NOT_CONVERGED', phonon_checks, log.split('\n', 1)[1])
        self.reject('MODE_UNITS', phonon_checks, log.replace('5.14573250e+02', '15.0'))

    def test_force_constants_require_full_grid_and_finite_header(self):
        path = self.work / 'silicon.fc'
        for text in ['', '1 2 2 10.26\n', '1 2 2 NaN\n']:
            path.write_text(text)
            with self.assertRaises(ValidationError):
                force_constant_checks(path)
        lines = ['1 2 2 10.26 0 0 0 0 0', "1 'Si  ' 2.56D+04", '1 1 0 0 0',
                 '2 1 -.25 .25 .25', 'T 2.6', '14 0 0', '0 14 0', '0 0 14',
                 '1', *['0 0 0']*3, '2', *['0 0 0']*3, '1 1 1']
        for i,j,a,b in itertools.product(range(1,4), range(1,4), (1,2), (1,2)):
            value = (0.28119742 if a == b else -0.28164948) if i == j else 0
            lines.extend([f'{i} {j} {a} {b}', f'1 1 1 {value:.10E}'])
        path.write_text('\n'.join(lines))
        self.passed(force_constant_checks(path))
        path.write_text(path.read_text().replace('2.56D+04', '-Inf'))
        self.reject('METRIC_NONFINITE', force_constant_checks, path)
        lines[-1] = '1 1 1 1.0D-01'
        path.write_text('\n'.join(lines))
        self.assertFalse(force_constant_checks(path)['assertions'][0]['passed'])
        lines[-2] = lines[-4]
        path.write_text('\n'.join(lines))
        self.reject('FORCE_CONSTANT_INDEX', force_constant_checks, path)

    def test_dos_grid_charge_and_header(self):
        path = self.work / 'silicon.dos'
        header = '# EFermi = 6.213D0 eV\n'
        rows = [f'{i*.02-15:.3f} {int(1 <= i <= 400 or i > 1100):.3f} '
                f'{.02 * (min(i, 400) + max(i - 1100, 0)):.4f}' for i in range(1751)]
        path.write_text(header + '\n'.join(rows))
        self.passed(dos_checks(path))
        # Correct occupied charge alone cannot validate the empty-state spectrum.
        empty = [row if i <= 1100 else row.replace(' 1.000 ', ' 0 ') for i, row in enumerate(rows)]
        path.write_text(header + '\n'.join(empty))
        self.reject('DOS_INTEGRAL', dos_checks, path)
        # An increment compatible with the printed precision must still pass.
        rounded = rows.copy()
        rounded[1101] = '7.020 1.000D+00 8.0201'
        path.write_text(header + '\n'.join(rounded))
        self.passed(dos_checks(path))
        rounded[1101] = '7.020 1.000D+00 8.0202'
        path.write_text(header + '\n'.join(rounded))
        self.reject('DOS_INTEGRAL', dos_checks, path)
        path.write_text(header.replace('6.213D0', 'nan') + '\n'.join(rows))
        self.reject('METRIC_NONFINITE', dos_checks, path)
        path.write_text(header + '\n'.join(rows[:-1]))
        self.reject('ARTIFACT_SHAPE', dos_checks, path)
        rows[1] = rows[0]
        path.write_text(header + '\n'.join(rows))
        self.reject('GRID_MISMATCH', dos_checks, path)

    def test_pdos_truncated_grid_and_wrong_orbital_sums(self):
        def table(name, values):
            path = self.work / ('silicon.pdos_' + name)
            path.write_text('# E (eV)\n' + ''.join(
                f'{-6.571 + .05*i:.3f} {values}\n' for i in range(433)))
            return path
        def orbitals(exponent):
            for i in [1, 2]:
                table(f'atm#{i}(Si)_wfc#1(s)', f'0.0774D{exponent} 0.0774E{exponent}')
                table(f'atm#{i}(Si)_wfc#2(p)', f'0.2322E{exponent}' + f' 0.0774E{exponent}'*3)
        orbitals('+00')
        total = table('tot', '0.625 0.6192')
        checks = pdos_checks(self.work)
        self.passed(checks)
        self.assertAlmostEqual(checks['metrics']['occupied_broadened_dos_electrons'],
                               (6.213 + 6.571) * .625)
        table('tot', '0.625 0.900')
        self.assertFalse(pdos_checks(self.work)['assertions'][0]['passed'])
        # The total DOS column is independent of all the projected sums.
        table('tot', '6.250 0.6192')
        self.assertEqual([True, True, False, True],
                         [a['passed'] for a in pdos_checks(self.work)['assertions']])
        # A common normalization error also preserves both internal sums.
        orbitals('+01')
        table('tot', '6.250 6.192')
        self.assertEqual([True, True, False, False],
                         [a['passed'] for a in pdos_checks(self.work)['assertions']])
        total.write_text('0\n')
        self.reject('ARTIFACT_SHAPE', pdos_checks, self.work)

    def test_compare_rejects_same_directory_clones_and_mislabeled_runs(self):
        a = {'engine': 'manual', 'run_id': 'abc'}
        b = {'engine': 'pwtk', 'run_id': 'def'}
        left, right = self.work / 'left', self.work / 'right'
        self.reject('RUN_IDENTITY', check_pair, left, left, a, b)
        self.reject('RUN_IDENTITY', check_pair, left, right, a, dict(b, run_id='abc'))
        self.reject('ENGINE_MISMATCH', check_pair, left, right, b, a)
        self.reject('RUN_IDENTITY', check_pair, left, right, a, {'engine':'pwtk'})


if __name__ == '__main__':
    unittest.main()
