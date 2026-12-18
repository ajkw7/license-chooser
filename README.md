# License Chooser

Desktop app (Rust, Iced) and Python CLI for picking an open-source license via a decision tree or browsing a 34-license catalog (`data/`, derived from choosealicense.com).

```sh
cargo run --release --manifest-path rust-gui/Cargo.toml
```

```sh
python cli.py list
python cli.py search patent
python cli.py show Apache-2.0
python cli.py recommend
python cli.py recommend --answer font --json
```

Use `--json` for machine-readable output, or pass one `--answer` ID per decision-tree step for non-interactive recommendations.
