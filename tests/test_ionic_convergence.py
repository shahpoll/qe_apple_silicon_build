"""QE 7.5 can print JOB DONE after exhausting its ionic step budget."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from qe_validation import core


SCF = '''Program PWSCF v.7.5 starts
Parallel version (MPI), running on 2 processors
! total energy = -43.109768 Ry
convergence has been achieved in 6 iterations
'''
LIMIT = '     The maximum number of steps has been reached.\n'
FOOTER = '     End of BFGS Geometry Optimization\n'
SUCCESS = '''     bfgs converged in   5 scf cycles and   3 bfgs steps
     (criteria: energy <  1.0E-04 Ry, force <  1.0E-03 Ry/Bohr)
''' + FOOTER
DAMPED = '''     Wentzcovitch Damped Cell Dynamics Minimization:
     convergence achieved, Efinal=   -25.49953628
'''


class IonicConvergence(unittest.TestCase):
    def metrics(self, calculation, ionic):
        return core.pw_metrics(SCF + ionic + '   JOB DONE.\n', calculation=calculation, ranks=2)

    def test_bfgs_requires_explicit_success_in_final_optimization(self):
        for kind in ('relax', 'vc-relax'):
            self.metrics(kind, SUCCESS)
            for output in (FOOTER, SUCCESS + FOOTER, LIMIT + FOOTER,
                           SUCCESS + LIMIT + FOOTER, LIMIT + SUCCESS, DAMPED + LIMIT):
                with self.subTest(kind=kind, output=output):
                    with self.assertRaises(core.ValidationError) as caught:
                        self.metrics(kind, output)
                    self.assertEqual('OPTIMIZATION_NOT_CONVERGED', caught.exception.reason)

    def test_successful_damped_minimization(self):
        self.metrics('vc-relax', DAMPED)
        self.metrics('relax', DAMPED.replace('Wentzcovitch Damped Cell', 'Damped'))

    def test_fixed_step_md_has_no_geometry_optimization_requirement(self):
        self.metrics('md', LIMIT)
