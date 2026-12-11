# License Chooser

Desktop app for picking an open-source license via a short questionnaire or browsing the full catalog. The GUI is built with Rust and Iced; the Python CLI uses the same bundled catalog and decision tree.

## Quick Start

```sh
cargo run --release --manifest-path rust-gui/Cargo.toml
```

Requires a Rust toolchain and the native windowing libraries needed by Iced on your platform.

The same catalog and decision tree are available without opening the desktop app:

```sh
python cli.py list
python cli.py search patent
python cli.py show Apache-2.0
python cli.py recommend
python cli.py recommend --answer font --json
```

Use `--json` with `list`, `search`, `show`, or `recommend` for machine-readable output. For a non-interactive recommendation, pass one `--answer` ID for each step in the decision tree.

## Features

- Interactive decision tree and 34-license catalog from choosealicense.com stored in JSON (`data/`), covering MIT, Apache-2.0, GPL/LGPL/AGPL, BSD variants, MPL-2.0, ISC, zlib, BSL-1.0, Eclipse, EUPL, Creative Commons, SIL OFL, and more.
- Searchable, category-filtered license browser with permissions, conditions, and limitations breakdown, SPDX ID copy (`Ctrl+C`), and browser links.
- System, light, and dark themes, persistent theme and window size, and keyboard shortcuts (`1`–`9` to answer, `Backspace` to go back, `Ctrl+C` to copy the SPDX ID).
