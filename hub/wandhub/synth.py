from __future__ import annotations

from collections.abc import Callable
from math import cos, pi, radians, sin

import numpy as np

from .orientation import Axes
from .protocol import Sample

RATE_HZ = 100
STEP_US = 1_000_000 // RATE_HZ
GYRO_NOISE_DPS = 0.5
ACC_NOISE_G = 0.005

EARTH_FIELD_NWU = np.array([35.36, 0.0, -35.36])


def rest_vectors(axes: Axes, heading_deg: float) -> tuple[np.ndarray, np.ndarray]:
    h = radians(heading_deg)
    tip_e, up_e = np.array([cos(h), -sin(h), 0.0]), np.array([0.0, 0.0, 1.0])
    right_e = np.cross(tip_e, up_e)
    b = EARTH_FIELD_NWU
    mag = (b @ tip_e) * axes.tip + (b @ right_e) * axes.right + (b @ up_e) * axes.up
    acc = axes.up.copy()
    return acc, mag


def _vec(v: np.ndarray) -> tuple[float, float, float]:
    return (float(v[0]), float(v[1]), float(v[2]))


def _frames(n, gyro_at, acc_at, mag, *, t0_us, seq0, btn, seed) -> list[Sample]:
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        t = i / RATE_HZ
        gyro = gyro_at(t) + rng.normal(0.0, GYRO_NOISE_DPS, 3)
        acc = acc_at(t) + rng.normal(0.0, ACC_NOISE_G, 3)
        out.append(
            Sample(seq0 + i, t0_us + i * STEP_US, _vec(acc), _vec(gyro), _vec(mag), i % 3 == 0, btn)
        )
    return out


def _count(duration_s: float) -> int:
    return int(round(duration_s * RATE_HZ))


def synth_rest(
    duration_s: float,
    axes: Axes,
    *,
    heading_deg: float = 0.0,
    t0_us: int = 0,
    seq0: int = 0,
    btn: bool = False,
    seed: int = 0,
) -> list[Sample]:
    acc, mag = rest_vectors(axes, heading_deg)
    return _frames(
        _count(duration_s),
        lambda t: np.zeros(3),
        lambda t: acc,
        mag,
        t0_us=t0_us,
        seq0=seq0,
        btn=btn,
        seed=seed,
    )


GESTURES = ("flick_up", "flick_down", "swipe_right", "swipe_left", "double_tap", "circle")

Rates = Callable[[float], tuple[float, float, float]]


def synth_motion(
    duration_s: float,
    axes: Axes,
    rates: Rates,
    tip_acc: Callable[[float], float] = lambda t: 0.0,
    *,
    heading_deg: float = 0.0,
    t0_us: int = 0,
    seq0: int = 0,
    seed: int = 0,
) -> list[Sample]:
    _, mag = rest_vectors(axes, heading_deg)

    def gyro_at(t):
        pitch, yaw, roll = rates(t)
        return pitch * axes.right + yaw * axes.up + roll * axes.tip

    return _frames(
        _count(duration_s),
        gyro_at,
        lambda t: axes.up + tip_acc(t) * axes.tip,
        mag,
        t0_us=t0_us,
        seq0=seq0,
        btn=True,
        seed=seed,
    )


def _tap_pulses(t: float) -> float:
    if 0.10 <= t < 0.14 or 0.40 <= t < 0.44:
        return 2.5
    if 0.14 <= t < 0.18 or 0.44 <= t < 0.48:
        return -1.5
    return 0.0


def _gesture_motion(gesture: str, scale: float, circle_turns: float) -> tuple[float, Rates, Callable[[float], float]]:
    still = lambda t: 0.0
    flick = lambda t: 300.0 * scale * sin(pi * t / 0.3)
    if gesture == "flick_up":
        return 0.3, lambda t: (flick(t), 0.0, 0.0), still
    if gesture == "flick_down":
        return 0.3, lambda t: (-flick(t), 0.0, 0.0), still
    if gesture == "swipe_left":
        return 0.3, lambda t: (0.0, flick(t), 0.0), still
    if gesture == "swipe_right":
        return 0.3, lambda t: (0.0, -flick(t), 0.0), still
    if gesture == "circle":
        w = 2 * pi / 0.8
        return 0.8 * circle_turns, lambda t: (200.0 * cos(w * t), 200.0 * sin(w * t), 0.0), still
    if gesture == "double_tap":
        return 0.6, lambda t: (0.0, 0.0, 0.0), _tap_pulses
    raise ValueError(f"unknown gesture {gesture!r}")


def synth_cast(
    gesture: str,
    axes: Axes,
    *,
    heading_deg: float = 0.0,
    t0_us: int = 0,
    seq0: int = 0,
    seed: int = 0,
    scale: float = 1.0,
    circle_turns: float = 1.0,
) -> list[Sample]:
    duration, rates, tip_acc = _gesture_motion(gesture, scale, circle_turns)
    frames = synth_rest(0.2, axes, heading_deg=heading_deg, t0_us=t0_us, seq0=seq0, seed=seed)

    def after(last: Sample) -> dict:
        return {"heading_deg": heading_deg, "t0_us": last.t_us + STEP_US, "seq0": last.seq + 1}

    frames += synth_motion(duration, axes, rates, tip_acc, seed=seed + 1, **after(frames[-1]))
    frames += synth_rest(0.2, axes, seed=seed + 2, **after(frames[-1]))
    return frames
