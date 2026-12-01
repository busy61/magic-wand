from __future__ import annotations

import math
from dataclasses import dataclass

import imufusion
import numpy as np

from .protocol import Sample

MAX_DT_S = 0.5
_NO_MAG = np.zeros(3)


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = np.linalg.norm(v)
    if n == 0:
        raise ValueError("zero-length axis")
    return v / n


@dataclass(frozen=True)
class Axes:
    tip: np.ndarray
    up: np.ndarray
    right: np.ndarray

    @classmethod
    def from_tip_up(cls, tip, up) -> Axes:
        t = _unit(tip)
        u = np.asarray(up, dtype=float)
        u = _unit(u - (u @ t) * t)
        return cls(t, u, np.cross(t, u))

    @classmethod
    def from_config(cls, cfg: dict) -> Axes:
        return cls.from_tip_up(cfg["axes"]["tip"], cfg["axes"]["up"])


DEFAULT_AXES = Axes.from_tip_up((1, 0, 0), (0, 0, 1))


def axes_from_gravity(acc_tip_up, acc_flat) -> Axes:
    a = np.asarray(acc_tip_up, dtype=float)
    b = np.asarray(acc_flat, dtype=float)
    for v in (a, b):
        if not 0.8 <= np.linalg.norm(v) <= 1.2:
            raise ValueError(f"not at rest: |acc| = {np.linalg.norm(v):.2f} g")
    cos = (a @ b) / (np.linalg.norm(a) * np.linalg.norm(b))
    if math.degrees(math.acos(np.clip(cos, -1.0, 1.0))) < 60.0:
        raise ValueError("the two poses are less than 60 degrees apart")
    return Axes.from_tip_up(a, b)


@dataclass(frozen=True)
class MagCal:
    offset: np.ndarray
    scale: np.ndarray

    def apply(self, m) -> np.ndarray:
        return (np.asarray(m, dtype=float) - self.offset) * self.scale

    @classmethod
    def from_config(cls, cfg: dict) -> MagCal | None:
        mag = cfg.get("mag")
        if mag is None:
            return None
        return cls(np.asarray(mag["offset"], dtype=float), np.asarray(mag["scale"], dtype=float))


def mag_calibration(points: np.ndarray) -> MagCal:
    p = np.asarray(points, dtype=float)
    if p.ndim != 2 or p.shape[1] != 3 or len(p) < 100:
        raise ValueError(f"need at least 100 magnetometer points, got {len(p)}")
    hi, lo = p.max(axis=0), p.min(axis=0)
    span = hi - lo
    if np.any(span < 0.3 * span.max()):
        raise ValueError(f"wand not turned enough: per-axis range {np.round(span, 1).tolist()}")
    radius = span / 2
    return MagCal((hi + lo) / 2, radius.mean() / radius)


class Fusion:
    def __init__(self, gain: float, mag_cal: MagCal | None):
        self.mag_cal = mag_cal
        self.ahrs = imufusion.Ahrs()
        self.ahrs.set_settings(
            imufusion.AhrsSettings(sample_rate=100.0, convention=imufusion.CONVENTION_NWU, gain=gain)
        )
        self._last_t_us: int | None = None

    def update(self, s: Sample) -> None:
        last, self._last_t_us = self._last_t_us, s.t_us
        if last is None:
            return
        dt = (s.t_us - last) / 1e6
        if dt <= 0 or dt > MAX_DT_S:
            self.ahrs.restart()
            return
        self.ahrs.set_sample_period(dt)
        # imufusion skips a zero magnetometer vector; update_no_magnetometer() would instead
        # zero the heading on every stale-mag frame during its 3 s startup, so it never converged.
        mag = self.mag_cal.apply(s.mag) if s.mag_new and self.mag_cal is not None else _NO_MAG
        self.ahrs.update(np.asarray(s.gyro, dtype=float), np.asarray(s.acc, dtype=float), mag)

    def heading(self, tip: np.ndarray) -> float:
        v = imufusion.quaternion_to_matrix(self.ahrs.get_quaternion()) @ np.asarray(tip, dtype=float)
        return math.degrees(math.atan2(-v[1], v[0])) % 360


def angle_diff(a: float, b: float) -> float:
    return (a - b + 180.0) % 360.0 - 180.0


def in_sector(heading: float, center: float, half_width: float) -> bool:
    return abs(angle_diff(heading, center)) <= half_width
