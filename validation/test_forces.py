"""Test the finite differences using only the Python standard library."""

from decimal import Decimal as D
import importlib.util
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("silicon_forces", Path(__file__).with_name("forces.py"))
forces = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forces)


class ForceTest(unittest.TestCase):
    def setUp(self):
        self.data = forces.load()

    def test_silicon_force(self):
        self.assertEqual(len(self.data), 9)
        result = forces.calculate(self.data)["force"]
        self.assertEqual(result["analytic"], D("-0.02880237"))
        self.assertEqual([r["derivative"] for r in result["steps"]],
                         [D("-0.02880250"), D("-0.02880000")])
        self.assertEqual(result["change"], D("0.00000250"))

    def test_pressure_and_volume(self):
        result = forces.calculate(self.data)["pressure"]
        self.assertEqual(result["analytic"], D("21.62"))
        for row, expected in zip(result["steps"], (21.637147077, 21.632612398)):
            h = row["step"]
            span = forces.volume_change(h) - forces.volume_change(-h)
            self.assertEqual(span, D("10.26")**3 / 4 * (6*h + 2*h**3))
            self.assertAlmostEqual(float(row["derivative"]), expected, places=8)

    def test_rounding_bounds(self):
        report = forces.calculate(self.data)
        bounds = [r["rounding_bound"] for r in report["force"]["steps"]]
        self.assertEqual(bounds, [D("0.000002505"), D("0.000005005")])
        for row in report["force"]["steps"]:
            self.assertLess(abs(row["difference"]), row["rounding_bound"])
        for row in report["pressure"]["steps"]:
            self.assertGreater(row["difference"], row["rounding_bound"])

    def test_energy_zero_is_arbitrary(self):
        shifted = {k: (e + 21, f, p) for k, (e, f, p) in self.data.items()}
        self.assertEqual(forces.calculate(self.data), forces.calculate(shifted))

    def test_failed_derivatives(self):
        energy, fx, p = self.data[0, 0]
        for force, pressure in ((0, p), (-fx, p), (fx, -p)):
            with self.subTest(force=force, pressure=pressure), self.assertRaises(ValueError):
                forces.calculate({**self.data, (0, 0): (energy, force, pressure)})

    def test_step_refinement_gate(self):
        # Two values can meet the individual tolerance but disagree with one another.
        for h, delta in zip(forces.DISPLACEMENTS, (D("9e-6"), D("-9e-6"))):
            energy, fx, p = self.data[-h, 0]
            self.data[h, 0] = (energy - 2*h*(self.data[0, 0][1] + delta), fx, p)
        with self.assertRaisesRegex(ValueError, "force exceeds"):
            forces.calculate(self.data)

    def test_missing_duplicate_nonfinite(self):
        rows = forces.DATA.read_text().splitlines()
        for altered in (rows[:-1], rows + rows[1:2],
                        [r.replace("-22.83832239", "nan") for r in rows],
                        [r.replace("0.002,0,", "0.003,0,") for r in rows]):
            with patch.object(Path, "open", return_value=StringIO("\n".join(altered))):
                with self.assertRaises(ValueError):
                    forces.load()


if __name__ == "__main__":
    unittest.main()
