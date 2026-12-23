from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.utils import JsonLoader

_YEAR = re.compile(r"[0-9]{4}(?:(?:-|, ?)[0-9]{4})*")


@dataclass(frozen=True)
class RenderedLicense:
    text: str
    # Placeholders in the text that year and holder do not cover.
    remaining: tuple[str, ...]
    # Suggested header for source files; not part of the license text.
    notice: str | None


class LicenseTexts:
    """License texts from data/texts.json, verbatim from the SPDX License List.

    Only licenses with a "fill" list have placeholders that belong in the saved
    text. All others are returned unmodified.
    """

    def __init__(self, path: Path) -> None:
        data = JsonLoader.load(path)
        self._licenses: dict[str, dict[str, Any]] = data["licenses"]
        self._texts: dict[str, dict[str, str]] = data["texts"]

    def needs_holder(self, license_id: str) -> bool:
        return "fill" in self._licenses[license_id]

    def render(self, license_id: str, year: str = "", holder: str = "") -> RenderedLicense:
        entry = self._licenses[license_id]
        year, holder = year.strip(), holder.strip()
        if year and not _YEAR.fullmatch(year):
            raise ValueError("The year must look like 2026, 2024-2026 or 2024, 2026")
        if not holder.isprintable():
            raise ValueError("The copyright holder must be a single line of text")
        if self.needs_holder(license_id) and not (year and holder):
            raise ValueError(f"{license_id} needs a year and a copyright holder")

        text = self._texts[entry["text"]]["text"]
        if "fill" in entry:
            text = _fill(text, entry["fill"], year, holder)
        notice = entry.get("notice")
        if notice is not None:
            notice = _fill(notice, entry.get("notice_fill", []), year or "<year>", holder or "<copyright holder>")
        return RenderedLicense(
            text=text if text.endswith("\n") else text + "\n",
            remaining=tuple(entry.get("remaining", ())),
            notice=notice,
        )


def _fill(text: str, replacements: list[list[str]], year: str, holder: str) -> str:
    for placeholder, replacement in replacements:
        text = text.replace(placeholder, replacement)
    # The holder goes in last, so nothing in it is taken for a placeholder.
    return text.replace("{year}", year).replace("{holder}", holder)


def write_license(path: Path, text: str, overwrite: bool = False) -> None:
    """Raises FileExistsError rather than replacing a file, unless overwrite is set."""
    with path.open("w" if overwrite else "x", encoding="utf-8", newline="\n") as file:
        file.write(text)
