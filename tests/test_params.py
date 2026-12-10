"""params: the energy density arithmetic, and output equal to the skill's script's."""
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tests import _paths  # noqa: F401
from lpbf_pack import params

HERE = Path(__file__).resolve().parent


def out(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        params.main(list(argv))
    return buf.getvalue()


class Params(unittest.TestCase):
    def test_arithmetic(self):
        self.assertAlmostEqual(params.ev(285, 960, 0.11, 0.04), 285 / (960 * 0.11 * 0.04))
        self.assertAlmostEqual(params.v_eff(75, 80, 10), 0.075 / 90e-6)     # 833.3 mm/s

    def test_eos_row(self):
        lines = out("energy", "--machine", "EOS", "--P", "285", "--v", "960", "--h", "0.11", "--t", "0.04").splitlines()
        self.assertEqual(lines, ["id,P_W,v_mm_s,hatch_mm,layer_mm,Ev_J_mm3,El_J_mm", "S01,285.0,960.0,0.11,0.04,67.5,0.2969"])

    def test_same_as_skill(self):
        cases = [["doe", "--machine", "EOS", "--P", "250,285,320", "--v", "800,960,1120", "--h", "0.11", "--t", "0.04"],
                 ["doe", "--machine", "AM250", "--P", "180,200", "--pd", "65,75,85", "--et", "60,80,100",
                  "--delay", "10", "--h", "0.11", "--t", "0.05", "--spot", "0.07"]]
        for argv in cases:
            theirs = subprocess.run([sys.executable, str(HERE / "reference" / "skill_am_params.py"), *argv],
                                    check=True, capture_output=True, text=True).stdout
            self.assertEqual(out(*argv), theirs)
        self.assertEqual(len(out(*cases[1]).splitlines()), 1 + 2 * 3 * 3)

    def test_csv_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doe.csv"
            out("doe", "--machine", "EOS", "--P", "250,285", "--v", "960", "--h", "0.11", "--t", "0.04", "--out", str(path))
            self.assertEqual(len(path.read_text().splitlines()), 3)


if __name__ == "__main__":
    unittest.main()
