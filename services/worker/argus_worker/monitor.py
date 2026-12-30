"""How a run reports progress and learns that it should stop. The default does nothing."""

from collections.abc import Callable


class Monitor:
    def phase(self, status: str, payload: dict) -> None: ...

    def emit(self, kind: str, payload: dict) -> None: ...

    def stop_reason(self) -> str | None:
        return None

    def checkpoint(self, report: Callable[[], dict]) -> None:
        """Save the report to publish if this process dies before the next checkpoint."""
