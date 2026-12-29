"""Purpose: Keep each answer of a service, so that an interrupted lookup can resume.
Inputs: Groups of identifiers, the services and a store supplied by the caller.
Outputs: The same matches as the services, asked once per group.
Depends: sources, notices and Python standard library.
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Protocol

from ..notices import Evidence
from .sources import Match, Sources


class Answers(Protocol):
    def load(self, question: str) -> str | None: ...

    def save(self, question: str, answer: str, *, is_failure: bool) -> None: ...


def _match(fields: dict) -> Match:
    evidence = {name: tuple(kinds) for name, kinds in fields.pop("evidence").items()}
    return Match(**fields, evidence=Evidence(**evidence))


def _matches(answer: dict) -> dict[str, Match]:
    return {identifier: _match(fields) for identifier, fields in answer.items()}


@dataclass(frozen=True, slots=True)
class Remembered:
    """Answer like the services do, from the store where it has the answer."""

    sources: Sources
    answers: Answers

    def cancelled(self) -> bool:
        return self.sources.cancelled()

    def _ask(self, kind: str, group: tuple[str, ...], send: Callable, read: Callable):
        question = "\n".join((kind, *group))
        saved = self.answers.load(question)
        if saved is not None:
            answer = json.loads(saved)
            return None if answer is None else read(answer)
        answer = send(group)
        # An interrupted request says nothing about the service.
        if answer is None and self.sources.cancelled():
            return None
        content = answer
        if isinstance(answer, dict):
            content = {name: asdict(match) for name, match in answer.items()}
        self.answers.save(
            question,
            json.dumps(content, ensure_ascii=False),
            is_failure=answer is None,
        )
        return answer

    def search(self, group: tuple[str, ...]) -> tuple[str, ...] | None:
        return self._ask("search", group, self.sources.search, tuple)

    def fetch(self, group: tuple[str, ...]) -> dict[str, Match] | None:
        return self._ask("fetch", group, self.sources.fetch, _matches)

    def crossref(self, group: tuple[str, ...]) -> dict[str, Match] | None:
        return self._ask("crossref", group, self.sources.crossref, _matches)
