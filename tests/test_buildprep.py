"""buildprep on made-up parts, and its report equal to the skill's script's, byte for byte."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from tests import _paths  # noqa: F401
from tests import _meshes
from lpbf_pack import buildprep

HERE = Path(__file__).resolve().parent


class Buildprep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = _meshes.make()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def report(self, *argv, out="bp"):
        buildprep.main([*argv, "--samples", "40", "--out", str(self.dir / out)])
        return json.loads((self.dir / f"{out}.json").read_text())

    def test_flat_box_lies_flat(self):
        r = self.report(str(self.dir / "box.stl"), "--machine", "M290", "--qty", "4")
        best = r["parts"][0]["top_orientations"][0]
        self.assertEqual(best["height_mm"], 10.0)
        self.assertEqual(len(r["nest"]["placed"]), 4)
        self.assertEqual(r["estimate"]["layers"], 250)        # 10 mm at 40 um

    def test_tall_part_lies_down_on_the_am250(self):
        r = self.report(str(self.dir / "tall.stl"), "--machine", "AM250")
        best = r["parts"][0]["top_orientations"][0]
        self.assertTrue(best["fits_z"])
        self.assertLess(best["height_mm"], 300)

    def test_inch_export_warned(self):
        r = self.report(str(self.dir / "inch.stl"))
        self.assertTrue(any("--units" in w for w in r["warnings"]))
        r = self.report(str(self.dir / "inch.stl"), "--units", "in", out="bp_in")
        self.assertFalse(any("--units" in w for w in r["warnings"]))

    def test_same_as_skill(self):
        args = [str(self.dir / "box.stl"), str(self.dir / "overlap.stl"), "--machine", "AM250", "--qty", "3,2",
                "--samples", "40", "--vol-rate", "5"]
        self.report(*args[:-2], "--vol-rate", "5", out="mine")
        subprocess.run([sys.executable, str(HERE / "reference" / "skill_am_buildprep.py"), *args,
                        "--out", str(self.dir / "theirs")], check=True, capture_output=True)
        for ext in (".json", ".md"):
            self.assertEqual((self.dir / f"mine{ext}").read_bytes(), (self.dir / f"theirs{ext}").read_bytes(), ext)


if __name__ == "__main__":
    unittest.main()
