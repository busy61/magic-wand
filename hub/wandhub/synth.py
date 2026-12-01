from __future__ import annotations

from math import cos, radians, sin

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
