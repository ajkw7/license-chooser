from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "License Chooser"


def application_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = application_directory()
DATA_DIR = BASE_DIR / "data"
ASSET_DIR = BASE_DIR / "assets"

TREE_FILE = DATA_DIR / "tree.json"
LICENSE_FILE = DATA_DIR / "licenses.json"
TEXTS_FILE = DATA_DIR / "texts.json"

ICON_FILE = ASSET_DIR / "icon.svg"
ICON_PNG_FILE = ASSET_DIR / "icon.png"
ICON_ICO_FILE = ASSET_DIR / "icon.ico"
