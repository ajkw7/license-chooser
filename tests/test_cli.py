from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import cli


class TestCli(unittest.TestCase):
    def test_search_json(self) -> None:
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = cli.main(["search", "MIT", "--json"])
        self.assertEqual(code, 0)
        results = json.loads(stdout.getvalue())
        self.assertTrue(any(item["spdx"] == "MIT" for item in results))

    def test_show_ignores_case(self) -> None:
        for spdx in ("apache-2.0", "APACHE-2.0", "Apache-2.0"):
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = cli.main(["show", spdx, "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(stdout.getvalue())["spdx"], "Apache-2.0")

    def test_show_unknown_license_fails(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit):
            cli.main(["show", "apache"])
        self.assertIn("Unknown license: apache", stderr.getvalue())

    def test_interactive_recommend_json_keeps_prompts_off_stdout(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        # An invalid choice first, then the first answer to every question.
        with (
            patch("sys.stdin", io.StringIO("nonsense\n" + "1\n" * 50)),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            code = cli.main(["recommend", "--json"])
        self.assertEqual(code, 0)
        self.assertIn("license", json.loads(stdout.getvalue()))
        self.assertIn("Choose a number", stderr.getvalue())
        self.assertIn("Enter one of", stderr.getvalue())

    def test_interactive_recommend_asks_again_after_a_digit_that_is_no_number(self) -> None:
        stderr = io.StringIO()
        with (
            patch("sys.stdin", io.StringIO("\u00b2\n\u2460\n\u0662\n" + "1\n" * 50)),
            redirect_stdout(io.StringIO()),
            redirect_stderr(stderr),
        ):
            code = cli.main(["recommend"])
        self.assertEqual(code, 0)
        self.assertEqual(stderr.getvalue().count("Enter one of"), 3)

    def test_recommend_eof_exits_cleanly(self) -> None:
        stderr = io.StringIO()
        with (
            patch("builtins.input", side_effect=EOFError),
            redirect_stdout(io.StringIO()),
            redirect_stderr(stderr),
        ):
            code = cli.main(["recommend"])
        self.assertEqual(code, 130)
        self.assertIn("cancelled", stderr.getvalue().lower())
