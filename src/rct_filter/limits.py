"""Purpose: Bound what one import may cost in time and memory.
Inputs: The most rows, lines, characters and reading steps that a caller accepts.
Outputs: Errors raised while reading, before the cost is paid.
Depends: Python standard library.
"""

from dataclasses import dataclass, field
from math import inf

from .records import Unreadable

_COUNTED = ("rows", "lines", "kept", "steps")


class ImportRefused(ValueError):
    """The import would cost more than the caller accepts."""


class TooManyRows(ImportRefused):
    pass


class TooLarge(ImportRefused):
    pass


class TooDamaged(ImportRefused):
    """Reading on would mean going over the same broken text again and again."""

    def __init__(self, unreadable: tuple[Unreadable, ...] = ()):
        super().__init__()
        self.unreadable = unreadable


@dataclass(slots=True)
class Limits:
    """Use each instance for one import. The defaults accept everything.

    Several files that are read with one instance share all limits but `record`.
    """

    rows: float = inf
    lines: float = inf
    # Characters in one line or one reference.
    record: float = inf
    # Memory for the text of the lines and of the references, in bytes. One emoji makes a whole text
    # take four bytes per character, and column names repeat in every row.
    kept: float = inf
    # Work that yields no rows, each step taking about a microsecond.
    steps: float = inf
    _kept: int = field(default=0, init=False)
    _steps: int = field(default=0, init=False)
    _rows: int = field(default=0, init=False)
    _lines: int = field(default=0, init=False)

    def spent(self) -> dict[str, int]:
        """What the files read so far have cost, to go on from with `resume`."""
        return {name: getattr(self, f"_{name}") for name in _COUNTED}

    def resume(self, spent: dict[str, int]) -> None:
        for name in _COUNTED:
            setattr(self, f"_{name}", spent[name])

    def check_rows(self, count: int) -> None:
        """Check the rows found so far in the file that is being read."""
        if self._rows + count > self.rows:
            raise TooManyRows()

    def finish_file(self, rows: int) -> None:
        self._rows += rows

    def take_lines(self, count: int) -> None:
        self._lines += count
        if self._lines > self.lines:
            raise TooLarge()

    def check_record(self, length: int) -> None:
        if length > self.record:
            raise TooLarge()

    def keep(self, size: int) -> None:
        self._kept += size
        if self._kept > self.kept:
            raise TooLarge()

    def spend(self, steps: int) -> None:
        self._steps += steps
        if self._steps > self.steps:
            raise TooDamaged()
