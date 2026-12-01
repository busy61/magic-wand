from __future__ import annotations

import itertools

from wandhub.protocol import led, vib

Item = tuple[float, bytes]

_OFF = led(0, 0, 0)


def press_items(fb: dict) -> list[Item]:
    return [(0.0, led(*fb["press_color"])), (0.0, vib(fb["press_vib_ms"]))]


def success_items(fb: dict, color: list[int]) -> list[Item]:
    return [
        (0.0, led(*color)),
        (0.0, vib(fb["success_vib_ms"])),
        (fb["success_hold_s"], _OFF),
    ]


def fail_items(fb: dict) -> list[Item]:
    ms = fb["fail_vib_ms"]
    # Firmware VIB restarts the motor timer instead of queueing, so an early second VIB would merge
    # both pulses into one; it goes out only after the first ends plus the gap.
    second = ms / 1000 + fb["fail_vib_gap_s"]
    return [
        (0.0, led(*fb["fail_color"])),
        (0.0, vib(ms)),
        (second, vib(ms)),
        (fb["fail_hold_s"], _OFF),
    ]


def calib_items(fb: dict) -> list[Item]:
    return success_items(fb, fb["calib_color"])


def record_items(fb: dict) -> list[Item]:
    return [(0.0, _OFF), (0.0, vib(fb["record_vib_ms"]))]


def off_items() -> list[Item]:
    return [(0.0, _OFF)]


class FeedbackScheduler:
    def __init__(self) -> None:
        self._pending: dict[str, list[tuple[float, int, bytes]]] = {}
        self._order = itertools.count()

    def schedule(self, ip: str, items: list[Item], now: float) -> None:
        self._pending[ip] = [(now + delay, next(self._order), msg) for delay, msg in items]

    def due(self, now: float) -> list[tuple[str, bytes]]:
        ready: list[tuple[float, int, str, bytes]] = []
        for ip in list(self._pending):
            keep = []
            for when, order, msg in self._pending[ip]:
                if when <= now:
                    ready.append((when, order, ip, msg))
                else:
                    keep.append((when, order, msg))
            if keep:
                self._pending[ip] = keep
            else:
                del self._pending[ip]
        ready.sort()
        return [(ip, msg) for _, _, ip, msg in ready]

    def drop(self, ip: str) -> None:
        self._pending.pop(ip, None)
