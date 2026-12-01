from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .orientation import Axes
from .protocol import Sample

MIN_CIRCLE_FRAMES = 10


@dataclass(frozen=True)
class Recognition:
    gesture: str | None
    debug: dict[str, float]


def _peak_offset(increments: np.ndarray) -> float:
    # The extreme, not the final value: a flick is usually returned to rest before release.
    if increments.size == 0:
        return 0.0
    cum = np.cumsum(increments)
    return float(cum[np.argmax(np.abs(cum))])


def _sweep_deg(pitch_rate: np.ndarray, yaw_rate: np.ndarray, min_rate: float) -> float:
    moving = np.hypot(pitch_rate, yaw_rate) >= min_rate
    if np.count_nonzero(moving) < MIN_CIRCLE_FRAMES:
        return 0.0
    phase = np.unwrap(np.arctan2(yaw_rate[moving], pitch_rate[moving]))
    return abs(math.degrees(phase[-1] - phase[0]))


def _tap_times(x: np.ndarray, t: np.ndarray, threshold: float) -> list[float]:
    above = np.concatenate(([0], (x > threshold).astype(np.int8), [0]))
    edges = np.flatnonzero(np.diff(above))
    return [float(t[a + np.argmax(x[a:b])]) for a, b in zip(edges[::2], edges[1::2])]


def _dominant(angle: float, others: tuple[float, float], rules: dict) -> bool:
    a = abs(angle)
    return a >= rules["angle_min_deg"] and all(a >= rules["dominance"] * abs(o) for o in others)


class RuleRecognizer:
    def __init__(self, rules: dict):
        self.rules = rules

    def classify(self, samples: list[Sample], axes: Axes) -> Recognition:
        r = self.rules
        if not samples:
            return Recognition(None, dict.fromkeys(("pitch", "yaw", "roll", "sweep", "taps", "tap_gap_s"), 0.0))
        t = np.array([s.t_us for s in samples], dtype=float) / 1e6
        dt = np.diff(t, prepend=t[0])
        gyro = np.array([s.gyro for s in samples], dtype=float)
        acc_tip = np.array([s.acc for s in samples], dtype=float) @ axes.tip
        pitch_rate, yaw_rate, roll_rate = gyro @ axes.right, gyro @ axes.up, gyro @ axes.tip
        pitch, yaw, roll = (_peak_offset(rate * dt) for rate in (pitch_rate, yaw_rate, roll_rate))
        sweep = _sweep_deg(pitch_rate, yaw_rate, r["circle_min_rate_dps"])
        x = acc_tip - acc_tip[: int(r["baseline_samples"])].mean()
        taps = _tap_times(x, t, r["tap_peak_g"])
        tap_gap = taps[1] - taps[0] if len(taps) >= 2 else 0.0
        debug = {
            "pitch": pitch,
            "yaw": yaw,
            "roll": roll,
            "sweep": sweep,
            "taps": float(len(taps)),
            "tap_gap_s": tap_gap,
        }

        min_rate = r["circle_min_rate_dps"]
        if (
            np.max(np.abs(pitch_rate)) >= min_rate
            and np.max(np.abs(yaw_rate)) >= min_rate
            and sweep >= r["circle_min_sweep_deg"]
        ):
            return Recognition("circle", debug)
        if (
            len(taps) == 2
            and r["tap_gap_min_s"] <= tap_gap <= r["tap_gap_max_s"]
            and max(abs(pitch), abs(yaw), abs(roll)) <= r["tap_max_angle_deg"]
        ):
            return Recognition("double_tap", debug)
        if _dominant(pitch, (yaw, roll), r):
            return Recognition("flick_up" if pitch > 0 else "flick_down", debug)
        if _dominant(yaw, (pitch, roll), r):
            return Recognition("swipe_left" if yaw > 0 else "swipe_right", debug)
        return Recognition(None, debug)


def make_recognizer(cfg: dict) -> RuleRecognizer:
    kind = cfg["recognizer"]["kind"]
    if kind != "rules":
        raise ValueError(f"unknown recognizer kind {kind!r}")
    return RuleRecognizer(cfg["recognizer"]["rules"])
