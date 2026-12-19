"""Independent checks of units, references and data quality in the compact table."""
from io import StringIO
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path

if __package__:
    from . import convergence as scan
else:
    import convergence as scan


class TestConvergence(TestCase):
    def setUp(self):
        self.points = scan.read()

    def test_joint_difference_and_rounding(self):
        e, g = scan.check(self.points)
        self.assertAlmostEqual(e, 0.3712993653, places=8)
        self.assertAlmostEqual(g, -0.0428002496, places=8)
        for name, gap in (("candidate_joint", 0.57280360976),
                          ("reference_joint", 0.57284641001)):
            self.assertAlmostEqual(self.points[name].gap_ev, gap, places=10)
            self.assertAlmostEqual(self.points[name].printed_gap_ev, 0.5728)

    def test_separate_endpoints(self):
        expected = {"cutoff": (0.14177132, 0.01046934),
                    "rho": (0.00156465, -0.00021858),
                    "kmesh": (0.02088474, -0.01614949)}
        self.assertEqual(len(self.points), 20)
        for name, (energy, gap) in expected.items():
            with self.subTest(scan=name):
                _, e, g = scan.series(self.points, name)
                self.assertEqual((e[-1], g[-1]), (0, 0))
                self.assertAlmostEqual(e[-2], energy)
                self.assertAlmostEqual(g[-2], gap)
        self.assertEqual(self.points["reference_repeat"], self.points["reference_joint"])

    def test_limits_exceeded(self):
        for name in ("candidate_joint", "reference_repeat", "kmesh_14", "cutoff_60", "rho_640"):
            with self.subTest(case=name):
                for e, g in ((0.0002, 0), (0, 0.0011)):
                    points = self.points.copy()
                    p = points[name]
                    points[name] = scan.Point(p.energy_ry + e, p.gap_ev + g, p.printed_gap_ev)
                    with self.assertRaises(ValueError):
                        scan.check(points)

    def test_bad_records_rejected(self):
        header, first, rest = scan.DATA.read_text().split("\n", 2)
        for field, value in (("case", "reference_joint"), ("mesh_n", "10"),
                             ("total_energy_ry_cell", "nan"), ("conduction_min_ha", "inf"),
                             ("printed_conduction_ev", "7"), ("band_warnings", "1")):
            with self.subTest(field=field):
                cols = first.split(",")
                cols[header.split(",").index(field)] = value
                table = "\n".join([header, ",".join(cols), rest])
                with patch.object(Path, "open", return_value=StringIO(table)):
                    with self.assertRaises(ValueError):
                        scan.read()
