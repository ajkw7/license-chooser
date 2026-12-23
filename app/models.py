from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AnswerOption:
    id: str
    text: str
    detail: str | None = None
    next_node: str | None = None
    result: str | None = None
    explanation: str | None = None


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    answers: tuple[AnswerOption, ...]


@dataclass(frozen=True)
class LicenseInfo:
    name: str
    spdx: str
    description: str
    permissions: tuple[str, ...]
    conditions: tuple[str, ...]
    limitations: tuple[str, ...]
    url: str
    category: str = "Other"
    deprecated_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnswerRecord:
    node_id: str
    answer_id: str
    question_text: str = ""
    answer_text: str = ""


@dataclass(frozen=True)
class Recommendation:
    license: LicenseInfo
    explanation: str
    trail: tuple[AnswerRecord, ...] = ()


@dataclass
class DecisionState:
    current_node: str
    history: list[AnswerRecord] = field(default_factory=list)

    def reset(self, start_node: str) -> None:
        self.current_node = start_node
        self.history.clear()

    def add_answer(self, record: AnswerRecord) -> None:
        self.history.append(record)

    def remove_last_answer(self) -> AnswerRecord | None:
        if not self.history:
            return None
        return self.history.pop()
