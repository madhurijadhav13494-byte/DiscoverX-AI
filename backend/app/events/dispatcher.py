from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.events.types import DomainEvent, DomainEventType

logger = logging.getLogger(__name__)

EventHandler = Callable[[Session, DomainEvent], Any]


class EventDispatcher:
    """In-process domain event bus routing events to registered notification handlers."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)

    def register(self, event_type: DomainEventType | str, handler: EventHandler) -> None:
        """Register a handler for a specific domain event type."""
        if handler not in self._handlers[event_type]:
            self._handlers[event_type].append(handler)

    def handlers_for(self, event_type: str) -> list[EventHandler]:
        """Return registered handlers for an event type."""
        return list(self._handlers.get(event_type, []))

    def publish(self, db: Session, event: DomainEvent) -> list[Any]:
        """Dispatch a domain event to all registered handlers."""
        results: list[Any] = []
        for handler in self.handlers_for(event.event_type):
            try:
                results.append(handler(db, event))
            except Exception:
                logger.exception(
                    "domain_event_handler_failed",
                    extra={"event_type": event.event_type},
                )
        return results


event_dispatcher = EventDispatcher()


def publish_event(db: Session, event: DomainEvent) -> list[Any]:
    """Publish a domain event on the global event dispatcher."""
    return event_dispatcher.publish(db, event)
