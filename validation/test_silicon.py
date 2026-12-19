"""Checks on the saved silicon spectra, mesh, alignment and workflow comparisons."""
import unittest
import numpy as np

if __package__:
    from . import silicon as si
else:
    import silicon as si


class SiliconTests(unittest.TestCase):
    def setUp(self):
        self.tables = si.read("manual")

    def test_path_gap(self):
        b = si.extrema(self.tables["bands"])
        self.assertEqual(b["ic"], 34)
        self.assertAlmostEqual(b["distance"][34], .85)
        self.assertAlmostEqual(b["gap"], .57193814, places=7)
        self.assertAlmostEqual(b["direct"], 2.56243666, places=7)
        self.assertAlmostEqual(b["direct"], b["energy"][0, 4]-b["energy"][0, 3], places=6)
        self.assertAlmostEqual(b["vbm"], b["energy"][160, 3], places=6)

    def test_reference_shift(self):
        a = self.tables["bands"]
        shifted = a.copy()
        shifted[:, 3:] += 1.7
        self.assertAlmostEqual(si.extrema(a)["gap"], si.extrema(shifted)["gap"])

    def test_wrong_k_path(self):
        a = self.tables["bands"]
        a[15, 1] += .001
        with self.assertRaisesRegex(ValueError, "path"):
            si.extrema(a)

    def test_printed_weights(self):
        a = self.tables["pdos"]
        si.projections(a)
        self.assertAlmostEqual(si.area(a, 1), 7.987030, places=5)
        self.assertAlmostEqual(si.area(a, 2), 7.916147, places=5)
        a[30, 5] += .03
        with self.assertRaisesRegex(ValueError, "magnetic"):
            si.projections(a)

    def test_same_grid_required(self):
        data = self.tables["dos"]
        shifted = data.copy()
        shifted[5, 0] += .0001
        with self.assertRaisesRegex(ValueError, "coordinates"):
            si.residual(shifted, data, 1)

    def test_dos_cannot_be_rescaled(self):
        old, new = si.study()["pairs"]
        a, b, diff = old
        self.assertEqual(np.max(abs(new[2])), 0)
        self.assertAlmostEqual(np.max(abs(diff)), 5.6258)
        fitted = np.dot(a[:, 1], b[:, 1])/np.dot(b[:, 1], b[:, 1])
        error = np.linalg.norm(a[:, 1]-fitted*b[:, 1])/np.linalg.norm(a[:, 1])
        self.assertGreater(error, .88)

    def test_mpi_evidence(self):
        si.verify_record()
        rows = si.rank_check()
        self.assertEqual(len({row["stdout_sha256"] for row in rows}), 12)


if __name__ == "__main__":
    unittest.main()
