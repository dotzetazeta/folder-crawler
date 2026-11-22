"""A dependency-free, single-line progress meter for long-running operations."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterable
from collections.abc import Iterator
from types import TracebackType
from typing import TextIO
from typing import TypeVar

__all__ = ["ProgressMeter"]

ItemType = TypeVar("ItemType")

# Operations that finish faster than this never show a meter, which keeps the
# output of quick commands clean.
_START_DELAY_SECONDS = 0.5
_REFRESH_SECONDS = 0.1


class ProgressMeter:
    """Show how far an operation has come on one terminal line.

    The meter writes to `stream` (standard error by default) only when `enabled`
    is true and the operation has run for half a second. With a known `total` it
    shows a percentage, otherwise a running count and rate. Use it as a context
    manager so that the line is always finished, even on `KeyboardInterrupt`.
    """

    def __init__(
        self,
        description: str,
        *,
        total: int | None = None,
        unit: str = "files",
        enabled: bool = True,
        stream: TextIO | None = None,
    ) -> None:
        self.description = description
        self.total = total
        self.unit = unit
        self.enabled = enabled
        self.completed = 0
        self._stream = stream
        self._started_at = time.monotonic()
        self._rendered_at: float | None = None
        self._line_length = 0

    def __enter__(self) -> ProgressMeter:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        is_interrupted = exc_type is not None and issubclass(
            exc_type, KeyboardInterrupt
        )
        self.close(is_interrupted=is_interrupted)

    def advance(self, count: int = 1) -> None:
        """Record `count` more completed items and refresh the line when due."""
        self.completed += count
        if not self.enabled:
            return

        now = time.monotonic()
        if now - self._started_at < _START_DELAY_SECONDS:
            return
        if self._rendered_at is not None and now - self._rendered_at < _REFRESH_SECONDS:
            return
        self._render(now)

    def track(self, items: Iterable[ItemType]) -> Iterator[ItemType]:
        """Yield every item of `items`, advancing the meter after each one."""
        for item in items:
            yield item
            self.advance()

    def close(self, *, is_interrupted: bool = False) -> None:
        """Draw the final state and end the line, if the meter was ever shown."""
        if self._rendered_at is None:
            return
        self._render(time.monotonic(), suffix=" interrupted" if is_interrupted else "")
        self._output().write("\n")
        self._output().flush()
        self._rendered_at = None

    def _render(self, now: float, suffix: str = "") -> None:
        elapsed = max(now - self._started_at, 1e-9)
        rate = self.completed / elapsed
        if self.total:
            percent = min(100.0, 100.0 * self.completed / self.total)
            counts = f"{self.completed:,}/{self.total:,} {self.unit} ({percent:.0f}%)"
        else:
            counts = f"{self.completed:,} {self.unit}"

        line = f"{self.description}: {counts}, {rate:,.0f}/s{suffix}"
        padding = " " * max(0, self._line_length - len(line))
        self._output().write(f"\r{line}{padding}")
        self._output().flush()
        self._line_length = len(line)
        self._rendered_at = now

    def _output(self) -> TextIO:
        # Resolved on every write, so redirecting sys.stderr later is honored.
        if self._stream is not None:
            return self._stream
        return sys.stderr
