from __future__ import annotations

import json
import webbrowser
from pathlib import Path
from typing import Any


class JsonLoader:
    @staticmethod
    def load(path: Path) -> dict[str, Any]:
        if not path.exists():
            raise FileNotFoundError(f"Missing JSON file: {path}")

        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            raise TypeError(f"Invalid JSON object type: {path}")

        return data


class BrowserLauncher:
    @staticmethod
    def open(url: str) -> None:
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"Refusing to open non-HTTP URL: {url}")
        webbrowser.open(url)
