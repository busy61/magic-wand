from math import pi, sin

import pytest

from wandhub.orientation import DEFAULT_AXES, Axes
from wandhub.recognize import make_recognizer
from wandhub.synth import GESTURES, synth_cast, synth_motion

RULES = {
    "angle_min_deg": 30.0,
    "dominance": 2.0,
    "circle_min_rate_dps": 60.0,
    "circle_min_sweep_deg": 300.0,
    "tap_peak_g": 1.5,
    "tap_gap_min_s": 0.1,
    "tap_gap_max_s": 0.6,
    "tap_max_angle_deg": 30.0,
    "baseline_samples": 5,
}
CFG = {"recognizer": {"kind": "rules", "rules": RULES}}
TILTED = Axes.from_tip_up((0, 1, 0), (1, 0, 0))


def classify(samples, axes=DEFAULT_AXES):
    return make_recognizer(CFG).classify(samples, axes).gesture


def pressed(gesture, axes=DEFAULT_AXES, **kw):
    return [s for s in synth_cast(gesture, axes, **kw) if s.btn]


@pytest.mark.parametrize("axes", [DEFAULT_AXES, TILTED], ids=["default", "tilted"])
@pytest.mark.parametrize("gesture", GESTURES)
def test_recognizes_each_gesture(gesture, axes):
    assert classify(pressed(gesture, axes), axes) == gesture


def test_cast_is_rest_motion_rest_with_continuous_counters():
    frames = synth_cast("flick_up", DEFAULT_AXES, t0_us=1000, seq0=7)
    assert [s.seq for s in frames] == list(range(7, 7 + len(frames)))
    assert [s.t_us for s in frames] == [1000 + 10_000 * i for i in range(len(frames))]
    assert [s.btn for s in frames] == [False] * 20 + [True] * 30 + [False] * 20


def test_debug_has_all_keys():
    debug = make_recognizer(CFG).classify(pressed("flick_up"), DEFAULT_AXES).debug
    assert set(debug) == {"pitch", "yaw", "roll", "sweep", "taps", "tap_gap_s"}
    assert debug["pitch"] > 30


def test_rest_is_unknown():
    assert classify(synth_motion(0.5, DEFAULT_AXES, lambda t: (0, 0, 0))) is None


def test_small_flick_is_unknown():
    assert classify(pressed("flick_up", scale=0.2)) is None


def test_diagonal_is_unknown():
    rate = lambda t: 212 * sin(pi * t / 0.3)
    assert classify(synth_motion(0.3, DEFAULT_AXES, lambda t: (rate(t), rate(t), 0))) is None


def test_half_circle_is_not_circle():
    assert classify(pressed("circle", circle_turns=0.5)) != "circle"


def test_single_tap_is_not_double_tap():
    pulse = lambda t: 2.5 if 0.10 <= t < 0.14 else -1.5 if 0.14 <= t < 0.18 else 0.0
    assert classify(synth_motion(0.6, DEFAULT_AXES, lambda t: (0, 0, 0), pulse)) != "double_tap"


def test_empty_segment_is_unknown():
    assert classify([]) is None


def test_unknown_kind_rejected():
    with pytest.raises(ValueError):
        make_recognizer({"recognizer": {"kind": "model", "rules": RULES}})
