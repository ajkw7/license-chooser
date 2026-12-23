# License Chooser

Desktop app (Rust, Iced) and Python CLI for picking an open-source license via a decision tree or browsing a 40-license catalog (`data/`, derived from choosealicense.com).

## Quick start

Desktop app:

```sh
cargo run --release --manifest-path rust-gui/Cargo.toml
```

Command line:

```sh
uv run cli.py list
uv run cli.py search patent
uv run cli.py show Apache-2.0
uv run cli.py save MIT --holder "Ada Lovelace"
uv run cli.py recommend
uv run cli.py recommend --answer font --json
```

Use `--json` for machine-readable output, or pass one `--answer` ID per decision-tree step for non-interactive recommendations.

## License IDs

GPL, LGPL and AGPL entries use the current SPDX IDs (`GPL-3.0-only`, `GPL-3.0-or-later`), and the questionnaire asks which one you want, so `--answer` runs for these licenses end with `only` or `or_later`. Deprecated IDs still work in `show`, `search` and `save`: `GPL-3.0` means `GPL-3.0-only`, `GPL-3.0+` means `GPL-3.0-or-later`.

## Saving a license

**Save LICENSE** in the app and `save` in the CLI write the full license text. Year (default: this year) and holder go into the text only where the license has a place for them, such as MIT, BSD and ISC. Texts such as the GPL and Apache-2.0 are saved unmodified, and the notice for your source files is shown separately. An existing file is replaced only after you confirm, or with `--force`. `--output` sets the file; `--output -` prints the text.

## License texts

The texts in `data/texts.json` are verbatim from the [SPDX License List](https://github.com/spdx/license-list-data) 3.29.0; each has its source file and SHA-256. The source-file notices are SPDX's standard headers, except for LGPL-3.0, which has none and gets SPDX tags instead.

## Testing

```sh
uv run python -m unittest discover -s tests -v
cargo test --manifest-path rust-gui/Cargo.toml
```

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
