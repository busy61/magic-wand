from __future__ import annotations

import logging
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol

log = logging.getLogger(__name__)


class Adapter(Protocol):
    def run(self, action: str) -> None: ...


class LogAdapter:
    def __init__(self, device: str) -> None:
        self.device = device

    def run(self, action: str) -> None:
        log.info("adapter %s %s", self.device, action)


_KINDS = {"log": LogAdapter}


def make_adapters(cfg: dict) -> dict[str, Adapter]:
    adapters: dict[str, Adapter] = {}
    for name, dev in cfg["devices"].items():
        kind = dev.get("adapter")
        if kind not in _KINDS:
            raise ValueError(f"device {name!r}: unknown adapter {kind!r}")
        adapters[name] = _KINDS[kind](name)
    return adapters


@dataclass(frozen=True)
class Done:
    tag: str
    device: str
    action: str
    error: Exception | None


class Dispatcher:
    def __init__(self, adapters: dict[str, Adapter], max_workers: int = 4) -> None:
        self._adapters = adapters
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="adapter")
        self._done: queue.Queue[Done] = queue.Queue()
        self._busy: set[str] = set()
        self._lock = threading.Lock()

    def submit(self, tag: str, device: str, action: str) -> bool:
        with self._lock:
            if device in self._busy:
                return False
            self._busy.add(device)
        self._pool.submit(self._run, tag, device, action)
        return True

    def _run(self, tag: str, device: str, action: str) -> None:
        error: Exception | None = None
        try:
            self._adapters[device].run(action)
        except Exception as e:
            error = e
        # Free the device before publishing: whoever reads the result may submit to it right away.
        with self._lock:
            self._busy.discard(device)
        self._done.put(Done(tag, device, action, error))

    def results(self) -> list[Done]:
        out = []
        while True:
            try:
                out.append(self._done.get_nowait())
            except queue.Empty:
                return out

    def shutdown(self) -> None:
        # Don't hold serve() hostage to a slow adapter (Clerk over ssh); a running call still finishes.
        self._pool.shutdown(wait=False, cancel_futures=True)
