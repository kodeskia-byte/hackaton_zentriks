"""In-process events for one active run. Clients recover state over REST."""

import asyncio
from datetime import datetime, timezone


class EventBus:
    def __init__(self) -> None:
        self.subscribers: dict[str, list[asyncio.Queue]] = {}
        self.sequence: dict[str, int] = {}

    def publish(self, run_id: str, event_type: str, payload: dict) -> dict:
        self.sequence[run_id] = self.sequence.get(run_id, 0) + 1
        message = {
            "type": event_type,
            "run_id": run_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "sequence": self.sequence[run_id],
            "payload": payload,
        }
        for queue in list(self.subscribers.get(run_id, [])):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                continue
        return message

    def subscribe(self, run_id: str) -> asyncio.Queue:
        listeners = self.subscribers.setdefault(run_id, [])
        if len(listeners) >= 20:
            raise RuntimeError("Demasiados observadores para esta ejecución")
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        listeners.append(queue)
        return queue

    def unsubscribe(self, run_id: str, queue: asyncio.Queue) -> None:
        listeners = self.subscribers.get(run_id, [])
        if queue in listeners:
            listeners.remove(queue)


bus = EventBus()
