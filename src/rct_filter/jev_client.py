"""Purpose: Submit one intact record under the fixed scoring conditions.
Inputs: Bibliographic text, a private credential and an injectable transport.
Outputs: A validated score, version mismatch, uncertain outcome or refusal.
Depends: recipe, split, transport and Python standard library.
"""

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .recipe import MODEL, request_body
from .split import validate_probability
from .transport import (
    BeforeSend,
    HttpsTransport,
    Request,
    Response,
    Transport,
    exchange,
    retry_delay,
)


@dataclass(frozen=True, slots=True)
class Score:
    value: float
    input_tokens: int
    model: str
    output_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class WrongModelVersion:
    input_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class Uncertain:
    """An accepted request cannot be ruled out."""


@dataclass(frozen=True, slots=True)
class Failure:
    status: int | None = None

    @property
    def fatal(self) -> bool:
        return self.status in (401, 402, 403)


type Outcome = Score | WrongModelVersion | Uncertain | Failure


def _tokens(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _decode(response: Response) -> Outcome:
    try:
        payload = json.loads(response.body)
        version = payload["model"]
        if not isinstance(version, str) or not version.strip():
            return Uncertain()
        usage = payload.get("usage")
        tokens = _tokens(usage.get("input_tokens")) if isinstance(usage, dict) else None
        if version != MODEL:
            return WrongModelVersion(tokens)
        if tokens is None:
            return Uncertain()
        output = _tokens(usage.get("output_tokens"))
        if "output_tokens" in usage and output is None:
            return Uncertain()
        answer = payload["answers"]["trial"]
        if answer.get("type", "noul") != "noul":
            return Uncertain()
        value = answer["noul"]
        validate_probability(value)
        return Score(value, tokens, version, output)
    except (KeyError, AttributeError, TypeError, ValueError, RecursionError):
        return Uncertain()


@dataclass(frozen=True, slots=True)
class JevClient:
    api_key: str | None = field(default=None, repr=False)
    transport: Transport = field(default_factory=HttpsTransport, repr=False)
    sleep: Callable[[float], None] = field(default=time.sleep, repr=False)

    def __post_init__(self):
        key = (
            self.api_key
            if self.api_key is not None
            else os.getenv("TYPESAFE_AI_API_KEY")
        )
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("A valid Jev API key is required")
        object.__setattr__(self, "api_key", key)

    def score(
        self,
        title: str | None,
        abstract: str,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Outcome:
        request = Request(
            "api.typesafe.ai",
            "/v1/systemone",
            request_body(title, abstract),
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        status = None
        for attempt in range(4):
            if cancelled and cancelled():
                break
            try:
                response = exchange(self.transport, request)
            except BeforeSend:
                response = None
                status = None
            else:
                if response is None:
                    return Uncertain()
                status = response.status
                if status == 200:
                    return _decode(response)
                if 200 < status < 300:
                    return Uncertain()
                if status != 429 and not 500 <= status < 600:
                    return Failure(status)
            if attempt == 3:
                break
            delay = retry_delay(response.retry_after if response else None, attempt)
            if delay > 86400:
                break
            if not cancelled or self.sleep is not time.sleep:
                self.sleep(delay)
                continue
            # A long Retry-After should not block shutdown.
            deadline = time.monotonic() + delay
            while (remaining := deadline - time.monotonic()) > 0:
                if cancelled():
                    return Failure(status)
                self.sleep(min(remaining, 0.25))
        return Failure(status)
