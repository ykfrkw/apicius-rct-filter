"""Purpose: Reserve estimated input usage atomically before dispatch.
Inputs: Serialized requests, token and dollar limits, and reported usage.
Outputs: Single-use reservations and a ledger including outstanding requests.
Depends: Python standard library.
"""

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from threading import Lock

USD_PER_INPUT_TOKEN = Decimal("0.000000042")


def estimate(body: bytes) -> int:
    """The recipe uses ASCII JSON, so bytes and characters have equal lengths."""
    return (len(body) + 1) // 2


@dataclass(frozen=True, slots=True, eq=False)
class Reservation:
    tokens: int


@dataclass(frozen=True, slots=True)
class Budget:
    max_tokens: int
    max_usd: Decimal
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)
    _balances: Counter[str] = field(default_factory=Counter, init=False, repr=False)
    _pending: set[Reservation] = field(default_factory=set, init=False, repr=False)

    def __post_init__(self):
        if type(self.max_tokens) is not int or self.max_tokens < 0:
            raise ValueError("Invalid token limit")
        limit = Decimal(str(self.max_usd))
        if not limit.is_finite() or limit < 0:
            raise ValueError("Invalid dollar limit")
        object.__setattr__(self, "max_usd", limit)

    @property
    def tokens(self) -> int:
        with self._lock:
            return self._balances["total"]

    @property
    def usd(self) -> Decimal:
        return self.tokens * USD_PER_INPUT_TOKEN

    def _fits(self, tokens: int) -> bool:
        return (
            tokens <= self.max_tokens and tokens * USD_PER_INPUT_TOKEN <= self.max_usd
        )

    @property
    def exceeded(self) -> bool:
        """Expose unexpectedly high provider usage without hiding actual costs."""
        return not self._fits(self.tokens)

    def reserve(self, body: bytes) -> Reservation | None:
        reservation = Reservation(estimate(body))
        with self._lock:
            total = self._balances["total"] + reservation.tokens
            if not self._fits(total):
                return None
            self._balances["total"] = total
            self._pending.add(reservation)
        return reservation

    def settle(self, reservation: Reservation, actual: int | None) -> None:
        """Charge the estimate when receipt is uncertain, zero for a known refusal."""
        if actual is not None and (type(actual) is not int or actual < 0):
            raise ValueError("Invalid usage")
        with self._lock:
            if reservation not in self._pending:
                raise ValueError("Unknown reservation")
            self._pending.remove(reservation)
            if actual is not None:
                self._balances["total"] += actual - reservation.tokens
