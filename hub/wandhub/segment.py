from __future__ import annotations

from dataclasses import dataclass

from .protocol import Sample


@dataclass(frozen=True)
class Press:
    t_us: int


@dataclass(frozen=True)
class Segment:
    samples: list[Sample]
    duration_s: float
    valid: bool


class Segmenter:
    def __init__(self, min_s: float, max_s: float) -> None:
        self.min_s = min_s
        self.max_s = max_s
        self.reset()

    def reset(self) -> None:
        self._pressed = False
        self._samples: list[Sample] = []
        self._first_t_us = 0
        self._last_t_us = 0
        self._full = False

    def feed(self, s: Sample) -> Press | Segment | None:
        if s.btn and not self._pressed:
            self._pressed = True
            self._samples = [s]
            self._first_t_us = self._last_t_us = s.t_us
            self._full = False
            return Press(s.t_us)
        if s.btn:
            self._hold(s)
            return None
        if not self._pressed:
            return None
        duration_s = (self._last_t_us - self._first_t_us) / 1e6
        segment = Segment(
            self._samples,
            duration_s,
            not self._full and self.min_s <= duration_s <= self.max_s,
        )
        self.reset()
        return segment

    def _hold(self, s: Sample) -> None:
        self._last_t_us = s.t_us
        # Stop buffering past max_s so a stuck button cannot grow memory; the flag is
        # sticky because a wand reboot mid-press sends t_us back below the first frame.
        elapsed_s = (s.t_us - self._first_t_us) / 1e6
        if self._full or not 0 <= elapsed_s <= self.max_s:
            self._full = True
        else:
            self._samples.append(s)
