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
