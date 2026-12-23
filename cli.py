from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

from app.constants import LICENSE_FILE, TEXTS_FILE, TREE_FILE
from app.decision_engine import DecisionEngine
from app.license_texts import LicenseTexts, write_license
from app.models import LicenseInfo, Recommendation


def _engine() -> DecisionEngine:
    return DecisionEngine(TREE_FILE, LICENSE_FILE)


def _license_record(info: LicenseInfo) -> dict[str, object]:
    return asdict(info)


def _find_license(engine: DecisionEngine, spdx: str) -> LicenseInfo:
    info = engine.get_license(spdx)
    if spdx.casefold() in (old.casefold() for old in info.deprecated_ids):
        message = f"Note: {spdx} is a deprecated SPDX ID for {info.spdx}."
        if info.spdx.endswith("-only"):
            message += f" Use {info.spdx.removesuffix('-only')}-or-later to also allow later versions."
        print(message, file=sys.stderr)
    return info


def _confirm_overwrite(path: Path) -> bool:
    if not sys.stdin.isatty():
        raise ValueError(f"{path} already exists; use --force to replace it")
    print(f"{path} already exists. Replace it? [y/N] ", end="", file=sys.stderr, flush=True)
    return input().strip().casefold() in ("y", "yes")


def _save(info: LicenseInfo, year: str, holder: str, output: str, force: bool) -> int:
    texts = LicenseTexts(TEXTS_FILE)
    if texts.needs_holder(info.spdx) and not holder.strip():
        raise ValueError(f"{info.spdx} names the copyright holder; pass --holder")
    rendered = texts.render(info.spdx, year, holder)
    if output == "-":
        sys.stdout.buffer.write(rendered.text.encode("utf-8"))
        sys.stdout.flush()
    else:
        path = Path(output)
        try:
            write_license(path, rendered.text, overwrite=force)
        except FileExistsError:
            if not _confirm_overwrite(path):
                print("Nothing was saved.", file=sys.stderr)
                return 1
            write_license(path, rendered.text, overwrite=True)
        print(f"Saved {info.spdx} to {path}", file=sys.stderr)
    if rendered.remaining:
        print("\nFill in these placeholders in the text yourself:", file=sys.stderr)
        for placeholder in rendered.remaining:
            print(f"  {placeholder}", file=sys.stderr)
    if rendered.notice:
        print(f"\nThe license text is unmodified. Put this notice in your source files:\n\n{rendered.notice}", file=sys.stderr)
    return 0


def _print_license(info: LicenseInfo) -> None:
    print(f"{info.name} ({info.spdx})")
    print(f"Category: {info.category}")
    print(f"{info.description}\n")
    for heading, values in (
        ("Permissions", info.permissions),
        ("Conditions", info.conditions),
        ("Limitations", info.limitations),
    ):
        print(f"{heading}:")
        if values:
            for value in values:
                print(f"  - {value}")
        else:
            print("  - None listed")
    print(f"\nDetails: {info.url}")


def _interactive_answer(engine: DecisionEngine) -> str:
    # Prompts go to stderr so that stdout holds only the result, e.g. --json.
    question = engine.current_question()
    print(f"\n{question.text}", file=sys.stderr)
    for index, answer in enumerate(question.answers, start=1):
        detail = f" — {answer.detail}" if answer.detail else ""
        print(f"  {index}. {answer.text} [{answer.id}]{detail}", file=sys.stderr)

    while True:
        print("Choose a number or answer ID (q to quit): ", end="", file=sys.stderr, flush=True)
        choice = input().strip()
        if choice.casefold() == "q":
            raise KeyboardInterrupt
        if choice.isascii() and choice.isdigit() and 1 <= int(choice) <= len(question.answers):
            return question.answers[int(choice) - 1].id
        matching = next(
            (answer.id for answer in question.answers if answer.id.casefold() == choice.casefold()),
            None,
        )
        if matching:
            return matching
        print("Enter one of the displayed numbers or answer IDs.", file=sys.stderr)


def _recommendation_record(result: Recommendation) -> dict[str, object]:
    return {
        "license": _license_record(result.license),
        "explanation": result.explanation,
        "trail": [asdict(record) for record in result.trail],
    }


def _recommend(engine: DecisionEngine, supplied_answers: list[str] | None) -> Recommendation:
    answers = iter(supplied_answers or [])
    used = 0
    while True:
        try:
            answer_id = next(answers) if supplied_answers is not None else _interactive_answer(engine)
        except StopIteration as exc:
            raise ValueError("Not enough --answer values to reach a recommendation") from exc
        used += 1
        result = engine.answer(answer_id)
        if result is not None:
            if supplied_answers is not None and used != len(supplied_answers):
                raise ValueError("Unused --answer values remain after reaching a recommendation")
            return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Browse licenses or get a recommendation.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="List licenses in the bundled catalog.")
    list_parser.add_argument("--category", help="Filter by category (case-insensitive).")
    list_parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")

    search_parser = subparsers.add_parser("search", help="Search names, IDs, categories, and descriptions.")
    search_parser.add_argument("query")
    search_parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")

    show_parser = subparsers.add_parser("show", help="Show details for an SPDX ID, current or deprecated (case-insensitive).")
    show_parser.add_argument("spdx")
    show_parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")

    save_parser = subparsers.add_parser("save", help="Save the full license text to a file.")
    save_parser.add_argument("spdx")
    save_parser.add_argument("--year", default=str(date.today().year), help="Copyright year or years (default: this year).")
    save_parser.add_argument("--holder", default="", help="Copyright holder; required by licenses such as MIT and BSD.")
    save_parser.add_argument("--output", default="LICENSE", help="File to write, or - for stdout (default: LICENSE).")
    save_parser.add_argument("--force", action="store_true", help="Replace an existing file without asking.")

    recommend_parser = subparsers.add_parser("recommend", help="Answer the questionnaire in the terminal.")
    recommend_parser.add_argument(
        "--answer",
        action="append",
        help="Answer ID for a non-interactive run; repeat once per question.",
    )
    recommend_parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    engine = _engine()

    try:
        if args.command == "list":
            records = [
                _license_record(info)
                for info in engine.all_licenses()
                if args.category is None or info.category.casefold() == args.category.casefold()
            ]
            if args.json:
                print(json.dumps(records, indent=2))
            else:
                for item in records:
                    print(f"{item['spdx']:<24} {item['name']} [{item['category']}]")
            return 0

        if args.command == "search":
            query = args.query.casefold()
            matches = [
                info
                for info in engine.all_licenses()
                if query in " ".join(
                    (info.spdx, *info.deprecated_ids, info.name, info.category, info.description)
                ).casefold()
            ]
            if args.json:
                print(json.dumps([_license_record(info) for info in matches], indent=2))
            else:
                for info in matches:
                    print(f"{info.spdx:<24} {info.name} [{info.category}]")
            return 0 if matches else 1

        if args.command == "show":
            info = _find_license(engine, args.spdx)
            if args.json:
                print(json.dumps(_license_record(info), indent=2))
            else:
                _print_license(info)
            return 0

        if args.command == "save":
            return _save(_find_license(engine, args.spdx), args.year, args.holder, args.output, args.force)

        result = _recommend(engine, args.answer)
        if args.json:
            print(json.dumps(_recommendation_record(result), indent=2))
        else:
            print("\nRecommendation")
            _print_license(result.license)
            print(f"\nWhy: {result.explanation}")
            if result.trail:
                print("\nAnswers:")
                for record in result.trail:
                    print(f"  - {record.answer_text}")
        return 0
    except (KeyError, ValueError) as exc:
        parser.error(str(exc))
    except OSError as exc:
        print(f"Could not save the license: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.", file=sys.stderr)
        return 130
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
