import pytest

from wandhub.config import HUB_DIR, load_config
from wandhub.feedback import (
    FeedbackScheduler,
    calib_items,
    fail_items,
    off_items,
    press_items,
    record_items,
    success_items,
)
from wandhub.protocol import led, vib

FB = load_config(HUB_DIR / "config.toml", None)["feedback"]
A = "10.0.0.5"
B = "10.0.0.6"


def test_press_items():
    assert press_items(FB) == [(0, led(255, 255, 255)), (0, vib(40))]


def test_success_items():
    assert success_items(FB, [255, 180, 0]) == [
        (0, led(255, 180, 0)),
        (0, vib(120)),
        (1.5, led(0, 0, 0)),
    ]


def test_fail_items():
    items = fail_items(FB)
    assert [msg for _, msg in items] == [led(255, 0, 0), vib(80), vib(80), led(0, 0, 0)]
    assert [delay for delay, _ in items] == [0, 0, pytest.approx(0.23), 1.0]


def test_calib_record_off_items():
    assert calib_items(FB) == success_items(FB, [0, 255, 0])
    assert record_items(FB) == [(0, led(0, 0, 0)), (0, vib(60))]
    assert off_items() == [(0, led(0, 0, 0))]


def test_scheduler_replaces_pending():
    sched = FeedbackScheduler()
    sched.schedule(A, success_items(FB, [255, 180, 0]), 0.0)
    assert sched.due(0.0) == [(A, led(255, 180, 0)), (A, vib(120))]
    sched.schedule(A, fail_items(FB), 1.0)
    assert sched.due(1.0) == [(A, led(255, 0, 0)), (A, vib(80))]
    assert sched.due(1.6) == [(A, vib(80))]
    assert sched.due(2.0) == [(A, led(0, 0, 0))]
    assert sched.due(10.0) == []


def test_scheduler_separate_per_wand():
    sched = FeedbackScheduler()
    sched.schedule(A, success_items(FB, [255, 180, 0]), 0.0)
    sched.schedule(B, fail_items(FB), 0.2)
    assert sched.due(0.2) == [
        (A, led(255, 180, 0)),
        (A, vib(120)),
        (B, led(255, 0, 0)),
        (B, vib(80)),
    ]
    assert sched.due(1.6) == [(B, vib(80)), (B, led(0, 0, 0)), (A, led(0, 0, 0))]


def test_scheduler_drop():
    sched = FeedbackScheduler()
    sched.schedule(A, success_items(FB, [255, 180, 0]), 0.0)
    sched.schedule(B, success_items(FB, [0, 80, 255]), 0.0)
    sched.drop(A)
    sched.drop("10.9.9.9")
    assert [ip for ip, _ in sched.due(5.0)] == [B, B, B]
