from __future__ import annotations

import logging
import re
from pathlib import Path

import numpy as np

from .config import save_local
from .feedback import calib_items, fail_items, off_items, press_items, record_items
from .hub import Hub, WandSession
from .orientation import axes_from_gravity, mag_calibration
from .protocol import CSV_HEADER, csv_row
from .segment import Segment

log = logging.getLogger(__name__)

CALIBRATION_LIMITS = (0.1, 60.0)
# axes_from_gravity applies the same band to both poses; checking it here as well rejects
# a bad first pose at step 1 instead of only after the second press.
REST_G = (0.8, 1.2)


def _floats(v) -> list[float]:
    return [float(x) for x in v]


class RecordMode:
    def __init__(self, label: str, data_dir: Path) -> None:
        self.label = label
        self.dir = data_dir / label
        self.segment_limits: tuple[float, float] | None = None
        self.done = False
        self.count = 0

    def prompt(self) -> str:
        return f"record {self.label}: hold the button for each take, files go to {self.dir}"

    def on_press(self, hub: Hub, w: WandSession, now: float) -> None:
        hub.give_feedback(w.ip, press_items(hub.cfg["feedback"]), now)

    def on_segment(self, hub: Hub, w: WandSession, seg: Segment, now: float) -> None:
        if not seg.valid:
            hub.give_feedback(w.ip, off_items(), now)
            log.info("record wand=%s duration=%.2fs -> dropped", w.ip, seg.duration_s)
            return
        try:
            path = self._write(seg)
        except OSError as e:
            hub.give_feedback(w.ip, fail_items(hub.cfg["feedback"]), now)
            log.warning("record wand=%s -> write failed: %s", w.ip, e)
            return
        self.count += 1
        hub.give_feedback(w.ip, record_items(hub.cfg["feedback"]), now)
        log.info("record wand=%s duration=%.2fs -> %s (%d recorded)", w.ip, seg.duration_s, path, self.count)

    def _write(self, seg: Segment) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{self.label}_{self._next_number():03d}.csv"
        path.write_text("\n".join([CSV_HEADER, *(csv_row(s) for s in seg.samples)]) + "\n")
        return path

    def _next_number(self) -> int:
        pattern = re.compile(rf"{re.escape(self.label)}_(\d+)\.csv")
        numbers = [int(m[1]) for p in self.dir.iterdir() if (m := pattern.fullmatch(p.name))]
        return max(numbers, default=0) + 1


class _Calibration:
    section = ""

    def __init__(self) -> None:
        self.segment_limits: tuple[float, float] | None = CALIBRATION_LIMITS
        self.done = False

    def prompt(self) -> str:
        raise NotImplementedError

    def _take(self, w: WandSession, seg: Segment) -> dict | None:
        """Values to save once every step is in, else None; ValueError rejects this step."""
        raise NotImplementedError

    def on_press(self, hub: Hub, w: WandSession, now: float) -> None:
        hub.give_feedback(w.ip, press_items(hub.cfg["feedback"]), now)

    def on_segment(self, hub: Hub, w: WandSession, seg: Segment, now: float) -> None:
        fb = hub.cfg["feedback"]
        try:
            if not seg.valid:
                lo, hi = CALIBRATION_LIMITS
                raise ValueError(f"press lasted {seg.duration_s:.2f}s, keep it between {lo:g} and {hi:g}s")
            values = self._take(w, seg)
            if values is not None:
                save_local(hub.local_path, self.section, values)
        except (ValueError, OSError) as e:
            hub.give_feedback(w.ip, fail_items(fb), now)
            log.warning("calibrate %s wand=%s -> failed: %s", self.section, w.ip, e)
            log.info(self.prompt())
            return
        hub.give_feedback(w.ip, calib_items(fb), now)
        if values is None:
            log.info(self.prompt())
            return
        self.done = True
        log.info("calibrate %s -> saved %s to %s", self.section, values, hub.local_path)


class CalibrateAxesMode(_Calibration):
    section = "axes"

    def __init__(self) -> None:
        super().__init__()
        self._tip_up: np.ndarray | None = None

    def prompt(self) -> str:
        if self._tip_up is None:
            return "calibrate-axes 1/2: point the tip straight up, keep still, hold the button ~1 s"
        return "calibrate-axes 2/2: hold the wand level with the button face up, keep still, hold the button ~1 s"

    def _take(self, w: WandSession, seg: Segment) -> dict | None:
        gravity = np.mean([s.acc for s in seg.samples], axis=0)
        if self._tip_up is None:
            g = float(np.linalg.norm(gravity))
            if not REST_G[0] <= g <= REST_G[1]:
                raise ValueError(f"not at rest: |acc| = {g:.2f} g")
            self._tip_up = gravity
            return None
        axes = axes_from_gravity(self._tip_up, gravity)
        return {"tip": _floats(axes.tip), "up": _floats(axes.up)}


class CalibrateMagMode(_Calibration):
    section = "mag"

    def prompt(self) -> str:
        return "calibrate-mag: hold the button and turn the wand through every direction for ~20 s, then release"

    def _take(self, w: WandSession, seg: Segment) -> dict | None:
        cal = mag_calibration(np.array([s.mag for s in seg.samples if s.mag_new]))
        return {"offset": _floats(cal.offset), "scale": _floats(cal.scale)}


class CalibrateTargetsMode(_Calibration):
    section = "targets"

    def __init__(self, devices: list[str]) -> None:
        super().__init__()
        self.devices = list(devices)
        self._headings: dict[str, float] = {}

    def prompt(self) -> str:
        i = len(self._headings)
        if i == len(self.devices):
            return "calibrate-targets: done"
        return (
            f"calibrate-targets {i + 1}/{len(self.devices)}: stand at the demo spot, "
            f"point at {self.devices[i]} and press the button"
        )

    def _take(self, w: WandSession, seg: Segment) -> dict | None:
        if w.heading_at_press is None:
            raise ValueError("no heading at press")
        device = self.devices[len(self._headings)]
        headings = {**self._headings, device: round(w.heading_at_press, 1) % 360.0}
        if len(headings) < len(self.devices):
            self._headings = headings
            return None
        return headings
