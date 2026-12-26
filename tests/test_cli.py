import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from powerpreflight.cli import main

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


class Cli(unittest.TestCase):
    def test_good_example_passes(self):
        code, out, _ = run("check", str(ROOT / "examples" / "rover.toml"))
        self.assertEqual(code, 0, out)

    def test_bad_example_fails(self):
        code, out, _ = run("check", str(ROOT / "examples" / "servo-brownout.toml"))
        self.assertEqual(code, 1)
        self.assertIn("PP001", out)

    def test_every_example_loads(self):
        for path in sorted((ROOT / "examples").glob("*.toml")):
            with self.subTest(example=path.name):
                code, _, err = run("check", str(path))
                self.assertIn(code, (0, 1), err)

    def test_json_output(self):
        _, out, _ = run("check", "--json", str(ROOT / "examples" / "servo-brownout.toml"))
        self.assertGreater(json.loads(out)["errors"], 0)

    def test_markdown_output(self):
        _, out, _ = run("check", "--markdown", str(ROOT / "examples" / "servo-brownout.toml"))
        self.assertIn("# Power check:", out)
        self.assertIn("## Rails", out)
        self.assertIn("## Battery", out)
        self.assertIn("## Findings", out)
        self.assertIn("| PP001 |", out)
        self.assertIn("Suggestion", out)

    def test_json_and_markdown_are_mutually_exclusive(self):
        with self.assertRaises(SystemExit):
            run(
                "check",
                "--json",
                "--markdown",
                str(ROOT / "examples" / "rover.toml"),
            )

    def test_init_then_check_and_never_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "robot.toml")
            self.assertEqual(run("init", path)[0], 0)
            self.assertEqual(run("check", path)[0], 0)
            self.assertEqual(run("init", path)[0], 2)

    def test_missing_file(self):
        code, _, err = run("check", "no-such-file.toml")
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)


if __name__ == "__main__":
    unittest.main()
