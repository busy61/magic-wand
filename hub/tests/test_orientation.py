import numpy as np
import pytest

from wandhub.orientation import (
    DEFAULT_AXES,
    Fusion,
    MagCal,
    angle_diff,
    axes_from_gravity,
    in_sector,
    mag_calibration,
)
from wandhub.synth import synth_rest


def ellipsoid_points(n=500, seed=0):
    rng = np.random.default_rng(seed)
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return d * np.array([40.0, 50.0, 45.0]) + np.array([10.0, -5.0, 3.0])


def test_axes_from_gravity():
    axes = axes_from_gravity((0, 1, 0), (0, 0.05, 0.99))
    np.testing.assert_allclose(axes.tip, (0, 1, 0), atol=1e-6)
    np.testing.assert_allclose(axes.up, (0, 0, 1), atol=1e-6)
    np.testing.assert_allclose(axes.right, (1, 0, 0), atol=1e-6)


@pytest.mark.parametrize("tip_up, flat", [((0, 0, 0.3), (0, 0, 1)), ((0, 0, 1), (0, 0.1, 0.99))])
def test_axes_from_gravity_rejects_bad_input(tip_up, flat):
    with pytest.raises(ValueError):
        axes_from_gravity(tip_up, flat)


def test_default_axes_right_is_minus_y():
    np.testing.assert_allclose(DEFAULT_AXES.right, (0, -1, 0), atol=1e-12)


def test_mag_calibration_recovers_offset_and_scale():
    points = ellipsoid_points()
    cal = mag_calibration(points)
    np.testing.assert_allclose(cal.offset, (10, -5, 3), atol=1.0)
    norms = np.linalg.norm(cal.apply(points), axis=1)
    assert np.all(np.abs(norms - norms.mean()) <= 0.05 * norms.mean())


def test_mag_calibration_rejects_flat_data():
    points = ellipsoid_points()
    points[:, 2] = 7.0
    with pytest.raises(ValueError):
        mag_calibration(points)


def test_mag_calibration_rejects_too_few_points():
    with pytest.raises(ValueError):
        mag_calibration(ellipsoid_points(n=50))


@pytest.mark.parametrize("heading", [0.0, 90.0, 200.0, 315.0])
def test_fusion_heading_matches_synth(heading):
    fusion = Fusion(0.5, MagCal(np.zeros(3), np.ones(3)))
    for s in synth_rest(5.0, DEFAULT_AXES, heading_deg=heading):
        fusion.update(s)
    assert abs(angle_diff(fusion.heading(DEFAULT_AXES.tip), heading)) < 5


def test_fusion_survives_time_jumps():
    fusion = Fusion(0.5, MagCal(np.zeros(3), np.ones(3)))
    before = synth_rest(1.0, DEFAULT_AXES, heading_deg=90.0)
    ahead = synth_rest(1.0, DEFAULT_AXES, heading_deg=90.0, t0_us=before[-1].t_us + 2_000_000, seq0=100, seed=1)
    back = synth_rest(5.0, DEFAULT_AXES, heading_deg=90.0, t0_us=ahead[-1].t_us - 3_000_000, seq0=200, seed=2)
    for s in before + ahead + back:
        fusion.update(s)
    assert abs(angle_diff(fusion.heading(DEFAULT_AXES.tip), 90.0)) < 5


def test_in_sector():
    assert in_sector(350, 10, 30)
    assert not in_sector(45, 10, 30)
    assert in_sector(10, 350, 30)
    assert angle_diff(10, 350) == 20
