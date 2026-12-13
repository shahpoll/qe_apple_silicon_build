"""Injected parser and evidence failures, independent of a QE installation."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from qe_validation import core, install


SCF = '''Program PWSCF v.7.5 starts
! total energy = -2.0D+01 Ry
the Fermi energy is 6.43 ev
number of electrons = 8.00
Total force = 0.000010
total magnetization = 0.0 Bohr mag/cell
convergence has been achieved in 5 iterations
'''
DONE = '\nJOB DONE.\n'


class NumericalFailures(unittest.TestCase):
    def test_final_field_cannot_fall_back_to_previous_number(self):
        for line in ('! total energy = ******** Ry', '! total energy = -20.0E+ Ry',
                     '! total energy = -2.0D+01oops Ry', '! total energy =\n-14.0 Ry',
                     'the Fermi energy is******** ev', 'number of electrons = --',
                     'Total force = ******', 'total magnetization = '):
            with self.subTest(line=line), self.assertRaises(core.ValidationError) as caught:
                core.pw_metrics(SCF + line + DONE)
            self.assertEqual('METRIC_PARSE', caught.exception.reason)

    def test_final_field_accepts_complete_fortran_number(self):
        data = core.pw_metrics(SCF + '! total energy =   -.215d+02 Ry' + DONE)
        self.assertEqual(-21.5, data['total_energy_ry'])
        self.assertEqual(6.43, data['fermi_ev'])

    def test_standalone_nonfinite_output(self):
        for token in ('Inf', '-Inf', '+INF', '-Infinity', 'NaN'):
            with self.subTest(token=token), self.assertRaises(core.ValidationError) as caught:
                core.pw_metrics(SCF + 'pressure = ' + token + DONE)
            self.assertEqual('CALCULATION_ERROR', caught.exception.reason)
        core.pw_metrics(SCF + 'information about infinite sums' + DONE)

    def test_bad_values_leave_serializable_terminal_records(self):
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            cases = {
                'metric': ({'metrics': {'energy': math.nan}}, 'METRIC_NONFINITE'),
                'assertion': ({'assertions': [{'passed': True, 'limit': math.inf}]}, 'METRIC_NONFINITE'),
                'unserializable': ({'metrics': {'pressure': object()}}, 'HARNESS_ERROR'),
            }
            campaign = core.Campaign(Path(temp) / 'report', list(cases))
            for name, (payload, reason) in cases.items():
                result = campaign.case(name, None, validator=lambda *_: payload)
                self.assertEqual([reason], result['reasons'])
                self.assertEqual({}, result['metrics'])
                self.assertEqual([], result['assertions'])
                attempt = campaign.root / result['evidence']
                for file in ('result.json', 'failure.json'):
                    saved = json.loads((attempt / file).read_text(), parse_constant=self.fail)
                    self.assertEqual([reason], saved['reasons'])
            self.assertEqual(1, campaign.finish())
            summary = json.loads((campaign.root / 'summary.json').read_text(), parse_constant=self.fail)
            self.assertEqual(2, summary['counts']['FAIL'])
            self.assertEqual(1, summary['counts']['ERROR'])

    def test_invalid_case_timeout_never_starts_command(self):
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            values = {'nan': math.nan, 'infinite': math.inf, 'zero': 0, 'negative': -1}
            campaign = core.Campaign(Path(temp) / 'report', list(values))
            with mock.patch.object(core, 'run_process') as run:
                for name, value in values.items():
                    result = campaign.case(name, ['unused'], timeout=value)
                    self.assertEqual('ERROR', result['state'])
                    self.assertEqual(['CONFIG_TIMEOUT'], result['reasons'])
                    manifest = campaign.root / result['evidence'] / 'manifest.json'
                    json.loads(manifest.read_text(), parse_constant=self.fail)
                run.assert_not_called()
            self.assertEqual(2, campaign.finish())

    def test_installer_rejects_invalid_timeouts_before_preflight(self):
        with mock.patch.object(install, 'preflight') as preflight, mock.patch.object(install, 'Campaign') as campaign:
            for flag in ('--build-timeout', '--configure-timeout', '--download-timeout'):
                for value in (('0', '-1') if flag == '--download-timeout' else ('nan', 'inf', '0', '-1')):
                    with self.subTest(flag=flag, value=value), redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(2, install.main([flag, value]))
                        self.assertEqual('CONFIG_TIMEOUT', json.loads(err.getvalue())['reason'])
            preflight.assert_not_called()
            campaign.assert_not_called()
