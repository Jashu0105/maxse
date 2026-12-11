"""Scripted mock provider for tests and privacy checks."""

from __future__ import annotations

from collections.abc import Generator, Sequence

from maxse.models.base import Event, Message, Provider, ProviderError, ToolSpec


class MockProvider(Provider):
    """Plays back scripted turns and records the messages it received."""

    name = "mock"

    def __init__(
        self,
        script: Sequence[Sequence[Event]],
        seen: list[list[Message]] | None = None,
    ) -> None:
        self._script = [list(turn) for turn in script]
        self._index = 0
        self.seen: list[list[Message]] = seen if seen is not None else []

    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Generator[Event, None, None]:
        self.seen.append(list(messages))
        if self._index >= len(self._script):
            raise ProviderError("mock provider has no more scripted turns")
        turn = self._script[self._index]
        self._index += 1
        yield from turn
