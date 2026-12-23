from __future__ import annotations

from pathlib import Path

from app.models import (
    AnswerOption,
    AnswerRecord,
    DecisionState,
    LicenseInfo,
    Question,
    Recommendation,
)
from app.utils import JsonLoader

_CATEGORY_ORDER = (
    "Permissive",
    "Strong Copyleft",
    "Weak Copyleft",
    "Public Domain",
    "Creative & Font",
)


class DecisionEngine:
    def __init__(
        self,
        tree_path: Path,
        licenses_path: Path,
    ) -> None:
        self._tree = JsonLoader.load(tree_path)
        self._license_data = JsonLoader.load(licenses_path)

        self._questions: dict[str, Question] = {}
        self._licenses: dict[str, LicenseInfo] = {}
        self._depth_cache: dict[str, int] = {}

        self._load_licenses()
        self._load_questions()
        self._validate()

        self._state = DecisionState(current_node=self._tree["start"])

    def _load_licenses(self) -> None:
        licenses = self._license_data.get("licenses")
        if not isinstance(licenses, dict):
            raise TypeError("Invalid license database type")

        for identifier, data in licenses.items():
            self._licenses[identifier] = LicenseInfo(
                name=data["name"],
                spdx=data["spdx"],
                description=data["description"],
                permissions=tuple(data["permissions"]),
                conditions=tuple(data["conditions"]),
                limitations=tuple(data["limitations"]),
                url=data["url"],
                category=data.get("category", "Other"),
                deprecated_ids=tuple(data.get("deprecated_ids", ())),
            )

    def _load_questions(self) -> None:
        nodes = self._tree.get("nodes")
        if not isinstance(nodes, dict):
            raise TypeError("Invalid decision tree type")

        for node_id, node in nodes.items():
            if node.get("type") != "question":
                continue

            answers = tuple(
                AnswerOption(
                    id=answer["id"],
                    text=answer["text"],
                    detail=answer.get("detail"),
                    next_node=answer.get("next"),
                    result=answer.get("result"),
                    explanation=answer.get("explanation"),
                )
                for answer in node.get("answers", [])
            )

            self._questions[node_id] = Question(
                id=node_id,
                text=node["question"],
                answers=answers,
            )

    def _validate(self) -> None:
        start = self._tree.get("start")
        if start not in self._questions:
            raise ValueError("Invalid start node")

        for question in self._questions.values():
            if not question.answers:
                raise ValueError(f"Question has no answers: {question.id}")

            seen_ids: set[str] = set()
            for answer in question.answers:
                if answer.id in seen_ids:
                    raise ValueError(f"Duplicate answer ID '{answer.id}' in {question.id}")
                seen_ids.add(answer.id)

                if bool(answer.next_node) == bool(answer.result):
                    raise ValueError(
                        f"Answer '{answer.id}' in '{question.id}' must specify exactly one of 'next' or 'result'"
                    )

                if answer.next_node and answer.next_node not in self._questions:
                    raise ValueError(f"Unknown node: {answer.next_node}")

                if answer.result and answer.result not in self._licenses:
                    raise ValueError(f"Unknown license: {answer.result}")

        visiting: set[str] = set()
        visited: set[str] = set()

        def check_cycles(node_id: str) -> None:
            if node_id in visited:
                return
            if node_id in visiting:
                raise ValueError("Decision tree contains a cycle")

            visiting.add(node_id)
            for answer in self._questions[node_id].answers:
                if answer.next_node:
                    check_cycles(answer.next_node)
            visiting.remove(node_id)
            visited.add(node_id)

        for node_id in self._questions:
            check_cycles(node_id)

    def _max_depth(self, node_id: str) -> int:
        cached = self._depth_cache.get(node_id)
        if cached is not None:
            return cached

        best = 1
        for answer in self._questions[node_id].answers:
            if answer.next_node:
                best = max(best, 1 + self._max_depth(answer.next_node))

        self._depth_cache[node_id] = best
        return best

    def current_question(self) -> Question:
        return self._questions[self._state.current_node]

    def answer(self, answer_id: str) -> Recommendation | None:
        question = self.current_question()
        answer = next(
            (item for item in question.answers if item.id == answer_id),
            None,
        )
        if answer is None:
            raise ValueError("Invalid answer")

        self._state.add_answer(
            AnswerRecord(
                node_id=question.id,
                answer_id=answer.id,
                question_text=question.text,
                answer_text=answer.text,
            )
        )

        if answer.result:
            return Recommendation(
                license=self._licenses[answer.result],
                explanation=answer.explanation or "Matches your selections.",
                trail=tuple(self._state.history),
            )

        if answer.next_node:
            self._state.current_node = answer.next_node

        return None

    def previous(self) -> bool:
        record = self._state.remove_last_answer()
        if record is None:
            return False

        self._state.current_node = record.node_id
        return True

    def restart(self) -> None:
        self._state.reset(self._tree["start"])

    def has_previous(self) -> bool:
        return bool(self._state.history)

    def state(self) -> DecisionState:
        return self._state

    def trail(self) -> tuple[AnswerRecord, ...]:
        return tuple(self._state.history)

    def progress(self) -> tuple[int, int]:
        current_step = len(self._state.history) + 1
        estimated_total = len(self._state.history) + self._max_depth(self._state.current_node)
        return current_step, estimated_total

    def all_licenses(self) -> list[LicenseInfo]:
        return sorted(self._licenses.values(), key=lambda info: info.name.lower())

    def get_license(self, license_id: str) -> LicenseInfo:
        """Finds a license by current or deprecated SPDX ID, ignoring case."""
        wanted = license_id.casefold()
        for info in self._licenses.values():
            if wanted in (spdx.casefold() for spdx in (info.spdx, *info.deprecated_ids)):
                return info
        raise KeyError(f"Unknown license: {license_id}")

    def categories(self) -> list[str]:
        present = {info.category for info in self._licenses.values()}
        ordered = [cat for cat in _CATEGORY_ORDER if cat in present]
        extras = sorted(cat for cat in present if cat not in _CATEGORY_ORDER)
        return ordered + extras
