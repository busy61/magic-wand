from __future__ import annotations

import threading
import time
from collections.abc import Callable

from wandhub.protocol import Sample, format_data, ping


class Sent(list):
    def __call__(self, ip: str, data: bytes) -> None:
        self.append((ip, data))

    def feedback(self, ip: str | None = None) -> list[bytes]:
        return [d for i, d in self if d != ping() and (ip is None or i == ip)]


class RecordingAdapter:
    def __init__(self, device: str, calls: list[tuple[str, str]] | None = None) -> None:
        self.device = device
        self.calls = [] if calls is None else calls

    def run(self, action: str) -> None:
        self.calls.append((self.device, action))


def recording_adapters(cfg: dict) -> tuple[dict[str, RecordingAdapter], list[tuple[str, str]]]:
    calls: list[tuple[str, str]] = []
    return {name: RecordingAdapter(name, calls) for name in cfg["devices"]}, calls


class BlockingAdapter(RecordingAdapter):
    def __init__(self, device: str, calls: list[tuple[str, str]] | None = None) -> None:
        super().__init__(device, calls)
        self.release = threading.Event()

    def run(self, action: str) -> None:
        super().run(action)
        if not self.release.wait(5.0):
            raise TimeoutError("test never released the adapter")


class RaisingAdapter:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def run(self, action: str) -> None:
        raise self.exc


def feed(hub, ip: str, samples: list[Sample], now: float) -> None:
    for s in samples:
        hub.handle_datagram(ip, format_data(s), now)


def wait_for(pred: Callable[[], object], timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while not pred():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)
    return True


def tick_until(hub, now: float, pred: Callable[[], object], timeout: float = 2.0) -> bool:
    def step() -> object:
        hub.tick(now)
        return pred()

    return wait_for(step, timeout)
