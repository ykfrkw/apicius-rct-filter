"""Purpose: Bound the time that a lookup spends without getting an answer.
Inputs: Seconds lost to failed requests and to waiting for another attempt.
Outputs: Whether a service is still asked, and whether the lookup is repeated later.
Depends: Python standard library.
"""

from dataclasses import dataclass, field


@dataclass(slots=True)
class Patience:
    """Only time lost to failures counts, and any answer of a service clears its own,
    so a service that answers, however slowly, is never cut off.

    One request is not shortened: a silent service costs at least its full timeout.
    """

    # Seconds for one service. Its last request may run past this by its own timeout.
    limit: float = 60
    # Above this, both services and the waits between attempts, nothing is repeated.
    repeat_limit: float = 100
    failed: dict[str, float] = field(default_factory=dict)
    waited: float = 0

    def is_spent(self, service: str) -> bool:
        return self.failed.get(service, 0) >= self.limit

    def lose(self, service: str, seconds: float) -> None:
        self.failed[service] = self.failed.get(service, 0) + seconds

    def give_up(self, service: str) -> None:
        self.failed[service] = max(self.failed.get(service, 0), self.limit)

    def answered(self, service: str) -> None:
        self.failed.pop(service, None)
        self.waited = 0

    def allows_repeat(self, delay: float) -> bool:
        """Count the wait in, if the lookup may be repeated after it."""
        if any(map(self.is_spent, self.failed)):
            return False
        if self.waited + sum(self.failed.values()) + delay >= self.repeat_limit:
            return False
        self.waited += delay
        return True
