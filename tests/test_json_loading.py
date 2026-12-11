from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.utils import JsonLoader


class TestJsonLoader(unittest.TestCase):
    def test_valid_json_loading(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"

            path.write_text(
                json.dumps({"value": True}),
                encoding="utf-8",
            )

            result = JsonLoader.load(path)

            self.assertTrue(result["value"])

    def test_missing_file(self) -> None:
        with self.assertRaises(FileNotFoundError):
            JsonLoader.load(Path("missing.json"))

    def test_invalid_root_type(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"

            path.write_text(
                json.dumps(["invalid"]),
                encoding="utf-8",
            )

            with self.assertRaises(TypeError):
                JsonLoader.load(path)

    def test_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"

            path.write_text(
                "{invalid}",
                encoding="utf-8",
            )

            with self.assertRaises(json.JSONDecodeError):
                JsonLoader.load(path)
