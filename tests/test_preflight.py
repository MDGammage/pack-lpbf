"""preflight on made-up parts: each fault found, the exit code it sets, repair that never touches the original."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tests import _paths  # noqa: F401
from tests import _meshes
from lpbf_pack import preflight


def run(folder: Path, *files, extra=()):
    out = folder / "report"
    argv = [str(folder / f) for f in files] + ["--no-plot", "--samples", "4000", "--out", str(out), *extra]
    try:
        preflight.main(argv)
        code = 0
    except SystemExit as exc:
        code = exc.code
    return code, json.loads((folder / "report.json").read_text())


def flagged(report):
    return sorted({(f["level"], f["check"]) for f in report["findings"] if f["level"] in ("WARN", "FAIL")})


class Preflight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = _meshes.make()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_clean_part_passes(self):
        code, reps = run(self.dir, "box.stl")
        self.assertEqual((code, reps[0]["status"], flagged(reps[0])), (0, "PASS", []))

    def test_each_fault(self):
        for name, status, check in [("void.stl", "FAIL", "trapped-powder"), ("thin.stl", "FAIL", "thin-wall"),
                                    ("overlap.stl", "WARN", "overlap"), ("inch.stl", "WARN", "units"),
                                    ("open.stl", "FAIL", "watertight")]:
            code, reps = run(self.dir, name)
            self.assertEqual(reps[0]["status"], status, name)
            self.assertIn((status, check), flagged(reps[0]), name)
            self.assertEqual(code, preflight.SEV[status], name)

    def test_worst_part_sets_the_exit(self):
        code, reps = run(self.dir, "box.stl", "overlap.stl", "void.stl")
        self.assertEqual(code, 2)
        self.assertEqual([r["status"] for r in reps], ["PASS", "WARN", "FAIL"])

    def test_units_flag(self):
        code, reps = run(self.dir, "inch.stl", extra=("--units", "in"))
        self.assertNotIn(("WARN", "units"), flagged(reps[0]))

    def test_fix_writes_a_copy(self):
        work = Path(tempfile.mkdtemp(prefix="pack-lpbf-fix-"))
        try:
            shutil.copy(self.dir / "open.stl", work / "open.stl")
            before = (work / "open.stl").read_bytes()
            run(work, "open.stl", extra=("--fix",))
            self.assertEqual((work / "open.stl").read_bytes(), before)
            code, reps = run(work, "open_fixed.stl")
            self.assertEqual((code, reps[0]["status"]), (0, "PASS"))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_void_is_never_filled(self):
        work = Path(tempfile.mkdtemp(prefix="pack-lpbf-void-"))
        try:
            shutil.copy(self.dir / "void.stl", work / "void.stl")
            run(work, "void.stl", extra=("--fix",))
            if (work / "void_fixed.stl").exists():
                _, reps = run(work, "void_fixed.stl")
                self.assertIn(("FAIL", "trapped-powder"), flagged(reps[0]))
        finally:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
