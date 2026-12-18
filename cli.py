from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from app.constants import LICENSE_FILE, TREE_FILE
from app.decision_engine import DecisionEngine
from app.models import LicenseInfo, Recommendation


def _engine() -> DecisionEngine:
    return DecisionEngine(TREE_FILE, LICENSE_FILE)


def _license_record(info: LicenseInfo) -> dict[str, object]:
    return asdict(info)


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
    question = engine.current_question()
    print(f"\n{question.text}")
    for index, answer in enumerate(question.answers, start=1):
        detail = f" — {answer.detail}" if answer.detail else ""
        print(f"  {index}. {answer.text} [{answer.id}]{detail}")

    while True:
        choice = input("Choose a number or answer ID (q to quit): ").strip()
        if choice.casefold() == "q":
            raise KeyboardInterrupt
        if choice.isdigit() and 1 <= int(choice) <= len(question.answers):
            return question.answers[int(choice) - 1].id
        matching = next(
            (answer.id for answer in question.answers if answer.id.casefold() == choice.casefold()),
            None,
        )
        if matching:
            return matching
        print("Enter one of the displayed numbers or answer IDs.")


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

    show_parser = subparsers.add_parser("show", help="Show details for an SPDX ID.")
    show_parser.add_argument("spdx")
    show_parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")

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
                if query in f"{info.spdx} {info.name} {info.category} {info.description}".casefold()
            ]
            if args.json:
                print(json.dumps([_license_record(info) for info in matches], indent=2))
            else:
                for info in matches:
                    print(f"{info.spdx:<24} {info.name} [{info.category}]")
            return 0 if matches else 1

        if args.command == "show":
            info = engine.get_license(args.spdx)
            if args.json:
                print(json.dumps(_license_record(info), indent=2))
            else:
                _print_license(info)
            return 0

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
    except (KeyboardInterrupt, EOFError):
        print("\nRecommendation cancelled.", file=sys.stderr)
        return 130
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
