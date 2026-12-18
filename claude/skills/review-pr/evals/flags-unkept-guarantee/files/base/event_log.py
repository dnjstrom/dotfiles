"""Remembers recently applied payment events."""

from collections import OrderedDict

MAX_EVENTS = 100


class EventLog:
    def __init__(self) -> None:
        self._recent: OrderedDict[str, None] = OrderedDict()

    def seen(self, event_id: str) -> bool:
        return event_id in self._recent

    def record(self, event_id: str) -> None:
        self._recent[event_id] = None
        if len(self._recent) > MAX_EVENTS:
            self._recent.popitem(last=False)
