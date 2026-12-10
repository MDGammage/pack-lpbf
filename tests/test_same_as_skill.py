"""The pack's modules are the skills' scripts, with one edit: main() takes argv."""
import ast
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAIRS = {"preflight": "skill_stl_preflight", "buildprep": "skill_am_buildprep", "params": "skill_am_params"}


def tree(path: Path, *, undo_argv: bool) -> str:
    text = path.read_text()
    if undo_argv:
        text = text.replace("def main(argv=None):", "def main():").replace("ap.parse_args(argv)", "ap.parse_args()")
    return ast.dump(ast.parse(text))


class SameAsSkill(unittest.TestCase):
    def test_code_is_the_skills(self):
        for mod, ref in PAIRS.items():
            pack = HERE.parent / "python" / "lpbf_pack" / f"{mod}.py"
            self.assertIn("def main(argv=None):", pack.read_text(), mod)
            self.assertEqual(tree(pack, undo_argv=True), tree(HERE / "reference" / f"{ref}.py", undo_argv=False), mod)


if __name__ == "__main__":
    unittest.main()
