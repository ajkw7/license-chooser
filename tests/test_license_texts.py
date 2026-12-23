from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import cli
from app.constants import LICENSE_FILE, TEXTS_FILE, TREE_FILE
from app.decision_engine import DecisionEngine
from app.license_texts import LicenseTexts
from app.utils import JsonLoader

GNU = ("GPL-2.0", "GPL-3.0", "LGPL-2.1", "LGPL-3.0", "AGPL-3.0")


def run(*args: str) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = cli.main(list(args))
        except SystemExit as exc:
            code = int(exc.code or 0)
    return code, stdout.getvalue(), stderr.getvalue()


class TestSpdxIds(unittest.TestCase):
    def test_old_ids_still_resolve(self) -> None:
        for old in GNU:
            code, stdout, stderr = run("show", old.lower(), "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(stdout)["spdx"], f"{old}-only")
            self.assertIn("deprecated", stderr)
            self.assertIn(f"{old}-or-later", stderr)

            code, stdout, _ = run("search", old)
            self.assertEqual(code, 0)
            self.assertIn(f"{old}-only", stdout)

        for old in ("GPL-2.0+", "GPL-3.0+", "LGPL-2.1+", "LGPL-3.0+"):
            new = f"{old[:-1]}-or-later"
            self.assertEqual(json.loads(run("show", old, "--json")[1])["spdx"], new)
            self.assertIn(new, run("search", old)[1])

    def test_current_ids_give_no_note(self) -> None:
        self.assertEqual(run("show", "GPL-3.0-or-later")[2], "")

    def test_every_gnu_path_asks_only_or_later(self) -> None:
        paths = {
            "GPL-2.0": ("strong", "gpl", "older"),
            "GPL-3.0": ("strong", "gpl", "current"),
            "AGPL-3.0": ("strong", "agpl"),
            "LGPL-2.1": ("weak", "library_level", "older"),
            "LGPL-3.0": ("weak", "library_level", "current"),
        }
        for old, path in paths.items():
            for answer, suffix in (("only", "-only"), ("or_later", "-or-later")):
                engine = DecisionEngine(TREE_FILE, LICENSE_FILE)
                for step in ("code", *path):
                    self.assertIsNone(engine.answer(step))
                self.assertEqual(engine.answer(answer).license.spdx, old + suffix)


class TestLicenseTexts(unittest.TestCase):
    def setUp(self) -> None:
        self.data = JsonLoader.load(TEXTS_FILE)
        self.texts = LicenseTexts(TEXTS_FILE)

    def test_catalog_and_texts_match(self) -> None:
        catalog = JsonLoader.load(LICENSE_FILE)["licenses"]
        self.assertEqual(set(catalog), set(self.data["licenses"]))
        used = {entry["text"] for entry in self.data["licenses"].values()}
        self.assertEqual(used, set(self.data["texts"]))

    def test_texts_are_the_recorded_upstream_files(self) -> None:
        for name, entry in self.data["texts"].items():
            digest = hashlib.sha256(entry["text"].encode("utf-8")).hexdigest()
            self.assertEqual(digest, entry["sha256"], name)

    def test_only_fillable_licenses_are_changed(self) -> None:
        for spdx, entry in self.data["licenses"].items():
            source = self.data["texts"][entry["text"]]["text"]
            text = self.texts.render(spdx, "2024-2026", "Ada Lovelace").text
            if "fill" not in entry:
                self.assertEqual(text.rstrip("\n"), source.rstrip("\n"), spdx)
                continue
            self.assertIn("2024-2026", text, spdx)
            self.assertIn("Ada Lovelace", text, spdx)
            self.assertNotIn("{year}", text)
            self.assertNotIn("{holder}", text)
            for placeholder, _ in entry["fill"]:
                self.assertIn(placeholder, source, spdx)
        for spdx in (*(f"{gnu}-only" for gnu in GNU), "Apache-2.0", "MPL-2.0", "CC0-1.0"):
            self.assertFalse(self.texts.needs_holder(spdx), spdx)

    def test_holder_is_inserted_literally(self) -> None:
        text = self.texts.render("MIT", "2026", "{year} <year> & Co").text
        self.assertIn("Copyright (c) 2026 {year} <year> & Co\n", text)

    def test_bad_fields_are_rejected(self) -> None:
        for year, holder in (("26", "Ada"), ("", "Ada"), ("2026-", "Ada"), ("2026", " "), ("2026", "Ada\nMallory")):
            with self.assertRaises(ValueError, msg=(year, holder)):
                self.texts.render("MIT", year, holder)

    def test_notice_matches_the_chosen_version(self) -> None:
        later = self.texts.render("GPL-3.0-or-later", "2026", "Ada Lovelace").notice
        only = self.texts.render("GPL-3.0-only", "2026", "Ada Lovelace").notice
        self.assertIn("Copyright (C) 2026 Ada Lovelace", later)
        self.assertIn("any later version", later)
        self.assertNotIn("any later version", only)


class TestSave(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "LICENSE"

    def save(self, *args: str) -> tuple[int, str, str]:
        return run("save", *args, "--output", str(self.path))

    def test_saves_filled_text(self) -> None:
        code, _, stderr = self.save("mit", "--year", "2026", "--holder", "Ada Lovelace")
        self.assertEqual(code, 0, stderr)
        self.assertIn(b"Copyright (c) 2026 Ada Lovelace\n", self.path.read_bytes())

    def test_shows_the_notice_apart_from_the_unmodified_text(self) -> None:
        code, _, stderr = self.save("Apache-2.0", "--year", "2026", "--holder", "Ada Lovelace")
        self.assertEqual(code, 0)
        self.assertIn("Copyright 2026 Ada Lovelace", stderr)
        saved = self.path.read_text(encoding="utf-8")
        self.assertIn("[yyyy] [name of copyright owner]", saved)
        self.assertNotIn("Ada", saved)

    def test_missing_holder_saves_nothing(self) -> None:
        code, _, stderr = self.save("MIT")
        self.assertEqual(code, 2)
        self.assertIn("--holder", stderr)
        self.assertFalse(self.path.exists())

    def test_existing_file_needs_consent(self) -> None:
        self.path.write_text("mine", encoding="utf-8")
        with patch("sys.stdin", io.StringIO("y\n")):  # not a terminal, so nobody can be asked
            code, _, stderr = self.save("Unlicense")
        self.assertEqual(code, 2)
        self.assertIn("--force", stderr)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "mine")

        for reply, expected, replaced in (("", 1, False), ("n", 1, False), ("y", 0, True)):
            stdin = io.StringIO(f"{reply}\n")
            stdin.isatty = lambda: True
            with patch("sys.stdin", stdin):
                code, _, _ = self.save("Unlicense")
            self.assertEqual(code, expected, reply)
            self.assertEqual(self.path.read_text(encoding="utf-8") != "mine", replaced, reply)

        self.path.write_text("mine", encoding="utf-8")
        self.assertEqual(self.save("Unlicense", "--force")[0], 0)
        self.assertNotEqual(self.path.read_text(encoding="utf-8"), "mine")
