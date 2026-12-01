import pytest

from wandhub.protocol import Sample
from wandhub.segment import Press, Segment, Segmenter


def frames(buttons, t0_us=0, seq0=0):
    return [
        Sample(seq0 + i, t0_us + i * 10000, (0.0, 0.0, 1.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), False, b)
        for i, b in enumerate(buttons)
    ]


def run(seg, samples):
    return [r for r in (seg.feed(s) for s in samples) if r is not None]


def test_press_and_release():
    samples = frames([False] * 2 + [True] * 30 + [False])
    events = run(Segmenter(0.15, 3.0), samples)
    assert events[0] == Press(samples[2].t_us)
    assert len(events) == 2
    segment = events[1]
    assert isinstance(segment, Segment)
    assert segment.samples == samples[2:32]
    assert segment.duration_s == pytest.approx(0.29)
    assert segment.valid


def test_short_press_invalid():
    events = run(Segmenter(0.15, 3.0), frames([False] + [True] * 10 + [False]))
    assert isinstance(events[0], Press)
    assert events[1].duration_s == pytest.approx(0.09)
    assert events[1].valid is False


def test_long_press_invalid_and_bounded():
    events = run(Segmenter(0.15, 3.0), frames([False] + [True] * 400 + [False]))
    segment = events[-1]
    assert segment.valid is False
    assert len(segment.samples) <= 302
    assert segment.duration_s == pytest.approx(3.99)


def test_press_exactly_max_is_valid():
    events = run(Segmenter(0.15, 3.0), frames([True] * 301 + [False]))
    assert events[-1].duration_s == pytest.approx(3.0)
    assert events[-1].valid


def test_starts_pressed():
    samples = frames([True] * 20 + [False], t0_us=5_000_000)
    events = run(Segmenter(0.15, 3.0), samples)
    assert events[0] == Press(5_000_000)
    assert len(events[1].samples) == 20
    assert events[1].valid


def test_reset_discards_open_press():
    seg = Segmenter(0.15, 3.0)
    samples = frames([True] * 20 + [False])
    assert run(seg, samples[:20])[0] == Press(0)
    seg.reset()
    assert seg.feed(samples[20]) is None


def test_held_after_reset_starts_new_press():
    seg = Segmenter(0.15, 3.0)
    samples = frames([True] * 40 + [False])
    run(seg, samples[:20])
    seg.reset()
    events = run(seg, samples[20:])
    assert events[0] == Press(samples[20].t_us)
    assert events[1].samples == samples[20:40]


def test_second_press_is_separate():
    samples = frames([True] * 20 + [False] * 5 + [True] * 25 + [False])
    events = run(Segmenter(0.15, 3.0), samples)
    assert [type(e) for e in events] == [Press, Segment, Press, Segment]
    assert events[3].samples == samples[25:50]


def test_time_going_back_mid_press_is_invalid_and_bounded():
    seg = Segmenter(0.15, 3.0)
    before = frames([True] * 30, t0_us=5_000_000)
    after = frames([True] * 500 + [False], t0_us=0, seq0=30)
    events = run(seg, before + after)
    assert events[-1].valid is False
    assert len(events[-1].samples) <= 302
