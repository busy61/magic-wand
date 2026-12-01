import copy
import tomllib

import numpy as np
import pytest

from helpers import Sent, feed
from wandhub.config import HUB_DIR, load_config
from wandhub.hub import Hub, WandSession
from wandhub.modes import CalibrateAxesMode, CalibrateMagMode, CalibrateTargetsMode, RecordMode
from wandhub.orientation import DEFAULT_AXES as AXES
from wandhub.orientation import Fusion
from wandhub.protocol import CSV_HEADER, Sample, csv_row, led, vib
from wandhub.segment import Segment, Segmenter
from wandhub.synth import synth_cast, synth_rest

BASE_CFG = load_config(HUB_DIR / "config.toml", None)
IP = "10.0.0.5"
NOW = 100.0
WHITE, OFF, RED, GREEN = led(255, 255, 255), led(0, 0, 0), led(255, 0, 0), led(0, 255, 0)
VIB40, VIB80 = vib(40), vib(80)
STILL = (0.0, 0.0, 0.0)
LEVEL = (0.0, 0.0, 1.0)


@pytest.fixture
def make_hub(tmp_path):
    made = []

    def make(mode):
        sent = Sent()
        hub = Hub(copy.deepcopy(BASE_CFG), sent, mode, local_path=tmp_path / "local.toml")
        made.append(hub)
        return hub, sent

    yield make
    for hub in made:
        hub.dispatcher.shutdown()


def press(acc, held_s, *, mags=None, after=None):
    t0_us, seq0 = (0, 0) if after is None else (after[-1].t_us + 10_000, after[-1].seq + 1)
    n = round(held_s * 100)
    mags = [STILL] * n if mags is None else mags

    def frame(i, mag, mag_new, btn):
        return Sample(seq0 + i, t0_us + i * 10_000, acc, STILL, mag, mag_new, btn)

    held = [frame(1 + i, mags[i], mags[i] != STILL, True) for i in range(n)]
    return [frame(0, STILL, False, False), *held, frame(n + 1, STILL, False, False)]


def ellipsoid_points(n, seed=0):
    rng = np.random.default_rng(seed)
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return d * np.array([40.0, 50.0, 45.0]) + np.array([10.0, -5.0, 3.0])


def read_local(tmp_path):
    return tomllib.loads((tmp_path / "local.toml").read_text())


def test_record_writes_csv(make_hub, tmp_path):
    mode = RecordMode("flick_up", tmp_path / "data")
    hub, sent = make_hub(mode)
    first = synth_cast("flick_up", AXES)
    second = synth_cast("flick_up", AXES, t0_us=first[-1].t_us + 10_000, seq0=first[-1].seq + 1, seed=1)
    feed(hub, IP, first + second, NOW)
    takes = tmp_path / "data" / "flick_up"
    assert sorted(p.name for p in takes.iterdir()) == ["flick_up_001.csv", "flick_up_002.csv"]
    lines = (takes / "flick_up_001.csv").read_text().splitlines()
    assert lines[0] == CSV_HEADER
    assert lines[1:] == [csv_row(s) for s in first if s.btn]
    assert len((takes / "flick_up_002.csv").read_text().splitlines()) == 1 + sum(s.btn for s in second)
    assert sent.feedback(IP).count(vib(60)) == 2
    assert mode.count == 2


def test_record_continues_numbering(make_hub, tmp_path):
    takes = tmp_path / "data" / "circle"
    takes.mkdir(parents=True)
    (takes / "circle_002.csv").write_text(CSV_HEADER + "\n")
    (takes / "circle_007.csv").write_text(CSV_HEADER + "\n")
    (takes / "notes.txt").write_text("")
    hub, _ = make_hub(RecordMode("circle", tmp_path / "data"))
    feed(hub, IP, synth_cast("circle", AXES), NOW)
    assert (takes / "circle_008.csv").exists()


def test_record_skips_invalid(make_hub, tmp_path):
    mode = RecordMode("flick_up", tmp_path / "data")
    hub, sent = make_hub(mode)
    feed(hub, IP, press(LEVEL, 0.05), NOW)
    assert list((tmp_path / "data").rglob("*.csv")) == []
    assert sent.feedback(IP) == [WHITE, VIB40, OFF]
    assert mode.count == 0


def test_calibrate_axes_writes_local(make_hub, tmp_path):
    mode = CalibrateAxesMode()
    hub, sent = make_hub(mode)
    tip_up = press((0.0, 1.0, 0.0), 0.5)
    feed(hub, IP, tip_up + press(LEVEL, 0.5, after=tip_up), NOW)
    axes = read_local(tmp_path)["axes"]
    np.testing.assert_allclose(axes["tip"], [0, 1, 0], atol=1e-9)
    np.testing.assert_allclose(axes["up"], [0, 0, 1], atol=1e-9)
    assert mode.done
    assert sent.feedback(IP).count(GREEN) == 2


def test_calibrate_axes_rejects_bad_press(make_hub, tmp_path):
    mode = CalibrateAxesMode()
    hub, sent = make_hub(mode)
    first_step = mode.prompt()
    bad = press((0.0, 0.0, 0.3), 0.5)
    feed(hub, IP, bad, NOW)
    assert sent.feedback(IP) == [WHITE, VIB40, RED, VIB80]
    assert mode.prompt() == first_step
    assert not mode.done
    assert not (tmp_path / "local.toml").exists()
    tip_up = press((0.0, 1.0, 0.0), 0.5, after=bad)
    feed(hub, IP, tip_up + press(LEVEL, 0.5, after=tip_up), NOW)
    assert mode.done
    np.testing.assert_allclose(read_local(tmp_path)["axes"]["tip"], [0, 1, 0], atol=1e-9)


def test_calibrate_axes_rejects_poses_too_close(make_hub, tmp_path):
    mode = CalibrateAxesMode()
    hub, sent = make_hub(mode)
    tip_up = press(LEVEL, 0.5)
    feed(hub, IP, tip_up, NOW)
    second_step = mode.prompt()
    feed(hub, IP, press((0.0, 0.1, 0.99), 0.5, after=tip_up), NOW)
    assert sent.feedback(IP)[-2:] == [RED, VIB80]
    assert mode.prompt() == second_step
    assert not mode.done
    assert not (tmp_path / "local.toml").exists()


def test_calibrate_mag_writes_local(make_hub, tmp_path):
    mode = CalibrateMagMode()
    hub, sent = make_hub(mode)
    mags = [tuple(float(x) for x in p) for p in ellipsoid_points(600)]
    feed(hub, IP, press(LEVEL, 6.0, mags=mags), NOW)
    mag = read_local(tmp_path)["mag"]
    np.testing.assert_allclose(mag["offset"], [10, -5, 3], atol=1.0)
    assert len(mag["scale"]) == 3
    assert mode.done
    assert GREEN in sent.feedback(IP)


def test_calibrate_mag_rejects_too_few_points(make_hub, tmp_path):
    mode = CalibrateMagMode()
    hub, sent = make_hub(mode)
    feed(hub, IP, press(LEVEL, 2.0), NOW)
    assert sent.feedback(IP) == [WHITE, VIB40, RED, VIB80]
    assert not mode.done
    assert not (tmp_path / "local.toml").exists()


def test_calibrate_targets_writes_headings(make_hub, tmp_path):
    mode = CalibrateTargetsMode(["light", "curtain", "clerk"])
    hub, sent = make_hub(mode)
    seg = Segment(synth_rest(0.5, AXES, btn=True), 0.49, True)
    for device, heading in [("light", 90.04), ("curtain", 180.0), ("clerk", 269.96)]:
        assert device in mode.prompt()
        w = WandSession(IP, Fusion(0.5, None), Segmenter(0.1, 60.0), heading_at_press=heading)
        mode.on_segment(hub, w, seg, NOW)
    assert read_local(tmp_path)["targets"] == {"light": 90.0, "curtain": 180.0, "clerk": 270.0}
    assert mode.done
    assert sent.feedback(IP).count(GREEN) == 3


def test_calibration_rejects_too_short_press(make_hub, tmp_path):
    mode = CalibrateTargetsMode(["light", "curtain"])
    hub, sent = make_hub(mode)
    feed(hub, IP, press(LEVEL, 0.05), NOW)
    assert sent.feedback(IP) == [WHITE, VIB40, RED, VIB80]
    assert "light" in mode.prompt()
    assert not mode.done
