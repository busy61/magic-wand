import copy
import errno
import logging
import socket
import threading

import pytest

from helpers import (
    BlockingAdapter,
    RaisingAdapter,
    Sent,
    feed,
    recording_adapters,
    tick_until,
    wait_for,
)
from wandhub.config import HUB_DIR, load_config
from wandhub.hub import CastMode, Hub
from wandhub.orientation import DEFAULT_AXES as AXES
from wandhub.protocol import Hello, format_data, format_hello, led, ping, vib
from wandhub.synth import synth_cast, synth_rest

BASE_CFG = load_config(HUB_DIR / "config.toml", None)
IP = "10.0.0.5"
OTHER_IP = "10.0.0.6"
NOW = 100.0
PING = ping()
WHITE, OFF, RED, YELLOW = led(255, 255, 255), led(0, 0, 0), led(255, 0, 0), led(255, 180, 0)
VIB40, VIB80, VIB120 = vib(40), vib(80), vib(120)


def hello(ip):
    return format_hello(Hello("wand-a1b2c3", "0.1.0", ip))


def press_then_release(pressed_s, t0_us=0, seq0=0):
    before = synth_rest(0.01, AXES, t0_us=t0_us, seq0=seq0)
    held = synth_rest(pressed_s, AXES, btn=True, t0_us=t0_us + 10_000, seq0=seq0 + 1)
    after = synth_rest(0.01, AXES, t0_us=held[-1].t_us + 10_000, seq0=held[-1].seq + 1)
    return before + held + after


def after(frames, gesture, **kw):
    return synth_cast(gesture, AXES, t0_us=frames[-1].t_us + 10_000, seq0=frames[-1].seq + 1, **kw)


def with_mag(**sections):
    cfg = copy.deepcopy(BASE_CFG)
    cfg["mag"] = {"offset": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]}
    cfg.update(sections)
    return cfg


def aim_and_flick(hub, heading):
    rest = synth_rest(5.0, AXES, heading_deg=heading)
    feed(hub, IP, rest + after(rest, "flick_up", heading_deg=heading), NOW)


@pytest.fixture
def make_hub():
    made = []

    def make(cfg=None, *, light=None, send=None, mode=None):
        cfg = copy.deepcopy(BASE_CFG) if cfg is None else cfg
        adapters, calls = recording_adapters(cfg)
        if light is not None:
            adapters["light"] = light
        sent = Sent()
        hub = Hub(cfg, send or sent, mode or CastMode(), adapters=adapters)
        made.append(hub)
        return hub, sent, calls

    yield make
    for hub in made:
        hub.dispatcher.shutdown()


@pytest.fixture
def blocking():
    adapter = BlockingAdapter("light")
    yield adapter
    adapter.release.set()


def test_hello_gets_ping(make_hub):
    hub, sent, _ = make_hub()
    hub.handle_datagram(IP, hello(IP), NOW)
    assert sent == [(IP, PING)]
    hub.tick(NOW + 0.1)
    assert sent == [(IP, PING)]
    hub.tick(NOW + 0.5)
    assert sent == [(IP, PING), (IP, PING)]


def test_flick_up_turns_light_on(make_hub, caplog):
    hub, sent, calls = make_hub()
    with caplog.at_level(logging.INFO, logger="wandhub.hub"):
        feed(hub, IP, synth_cast("flick_up", AXES), NOW)
    assert tick_until(hub, NOW, lambda: calls)
    assert calls == [("light", "on")]
    assert sent.feedback(IP) == [WHITE, VIB40, YELLOW, VIB120]
    hub.tick(NOW + 1.6)
    assert sent.feedback(IP) == [WHITE, VIB40, YELLOW, VIB120, OFF]
    assert "cast wand=10.0.0.5" in caplog.text
    assert "-> flick_up light.on ok" in caplog.text


def test_unknown_gesture_gives_fail_feedback(make_hub):
    hub, sent, calls = make_hub()
    feed(hub, IP, press_then_release(0.5), NOW)
    assert sent.feedback(IP) == [WHITE, VIB40, RED, VIB80]
    hub.tick(NOW + 0.25)
    assert sent.feedback(IP) == [WHITE, VIB40, RED, VIB80, VIB80]
    assert not wait_for(lambda: calls, timeout=0.1)


def test_short_press_dropped(make_hub):
    hub, sent, calls = make_hub()
    feed(hub, IP, press_then_release(0.05), NOW)
    hub.tick(NOW + 2.0)
    assert sent.feedback(IP) == [WHITE, VIB40, OFF]
    assert not wait_for(lambda: calls, timeout=0.1)


def test_busy_device_fails(make_hub, blocking):
    hub, sent, _ = make_hub(light=blocking)
    first = synth_cast("flick_up", AXES)
    feed(hub, IP, first, NOW)
    assert wait_for(lambda: blocking.calls)
    feed(hub, IP, after(first, "flick_up"), NOW + 1.0)
    assert sent.feedback(IP) == [WHITE, VIB40, YELLOW, VIB120, WHITE, VIB40, RED, VIB80]
    assert blocking.calls == [("light", "on")]


def test_adapter_error_fails(make_hub, caplog):
    hub, sent, _ = make_hub(light=RaisingAdapter(RuntimeError("boom")))
    feed(hub, IP, synth_cast("flick_up", AXES), NOW)
    assert sent.feedback(IP) == [WHITE, VIB40, YELLOW, VIB120]
    assert tick_until(hub, NOW + 0.1, lambda: RED in sent.feedback(IP))
    assert sent.feedback(IP)[-2:] == [RED, VIB80]
    assert "boom" in caplog.text


def test_pointing_miss_and_hit(make_hub):
    cfg = with_mag(targets={"light": 90.0})
    hub, sent, calls = make_hub(cfg)
    aim_and_flick(hub, 270.0)
    assert RED in sent.feedback(IP) and YELLOW not in sent.feedback(IP)
    assert not wait_for(lambda: calls, timeout=0.1)

    hub, sent, calls = make_hub(copy.deepcopy(cfg))
    aim_and_flick(hub, 90.0)
    assert YELLOW in sent.feedback(IP)
    assert wait_for(lambda: calls == [("light", "on")])


def test_pointing_skipped_without_target(make_hub):
    hub, sent, calls = make_hub(with_mag())
    aim_and_flick(hub, 270.0)
    assert wait_for(lambda: calls == [("light", "on")])


def test_pointing_skipped_when_disabled(make_hub):
    cfg = with_mag(targets={"light": 90.0})
    cfg["pointing"]["enabled"] = False
    hub, sent, calls = make_hub(cfg)
    aim_and_flick(hub, 270.0)
    assert wait_for(lambda: calls == [("light", "on")])


def test_unmapped_gesture_fails(make_hub):
    cfg = copy.deepcopy(BASE_CFG)
    del cfg["gestures"]["flick_up"]
    hub, sent, calls = make_hub(cfg)
    feed(hub, IP, synth_cast("flick_up", AXES), NOW)
    assert sent.feedback(IP) == [WHITE, VIB40, RED, VIB80]
    assert not wait_for(lambda: calls, timeout=0.1)


def test_send_error_does_not_crash(make_hub, caplog):
    def unreachable(ip, data):
        raise OSError(errno.EHOSTUNREACH, "No route to host")

    hub, _, calls = make_hub(send=unreachable)
    hub.handle_datagram(IP, hello(IP), NOW)
    feed(hub, IP, synth_cast("flick_up", AXES), NOW)
    hub.tick(NOW + 0.5)
    hub.tick(NOW + 1.6)
    assert wait_for(lambda: calls == [("light", "on")])
    assert "No route to host" in caplog.text


def test_expire_mid_press_discards_session(make_hub):
    hub, sent, _ = make_hub()
    frames = press_then_release(0.1)[:-1]
    feed(hub, IP, frames, NOW)
    assert sent.feedback(IP) == [WHITE, VIB40]
    hub.tick(NOW + 5.0)
    assert IP not in hub.sessions
    back = synth_rest(0.1, AXES, btn=True, t0_us=frames[-1].t_us + 100_000, seq0=frames[-1].seq + 10)
    feed(hub, IP, back, NOW + 5.0)
    assert sent.feedback(IP) == [WHITE, VIB40, WHITE, VIB40]
    feed(hub, IP, synth_rest(0.01, AXES, t0_us=back[-1].t_us + 10_000, seq0=back[-1].seq + 1), NOW + 5.0)
    assert sent.feedback(IP) == [WHITE, VIB40, WHITE, VIB40, OFF]


def test_expire_logs_link_stats(make_hub, caplog):
    hub, _, _ = make_hub()
    frames = synth_rest(0.05, AXES)
    with caplog.at_level(logging.INFO, logger="wandhub.hub"):
        feed(hub, IP, frames[:2] + frames[3:], NOW)
        hub.handle_datagram(IP, b"garbage", NOW)
        hub.tick(NOW + 5.0)
    assert "wand 10.0.0.5 gone received=4 lost=1 dup=0 stale=0 bad=1" in caplog.text


def test_feedback_goes_to_casting_wand(make_hub):
    hub, sent, calls = make_hub()
    hub.handle_datagram(IP, hello(IP), NOW)
    hub.handle_datagram(OTHER_IP, hello(OTHER_IP), NOW)
    feed(hub, IP, synth_rest(0.5, AXES), NOW)
    feed(hub, OTHER_IP, synth_cast("flick_up", AXES), NOW)
    hub.tick(NOW + 1.6)
    assert (IP, PING) in sent
    assert sent.feedback(IP) == []
    assert sent.feedback(OTHER_IP) == [WHITE, VIB40, YELLOW, VIB120, OFF]
    assert wait_for(lambda: calls == [("light", "on")])


class PressBoomMode(CastMode):
    def on_press(self, hub, w, now):
        raise RuntimeError("boom")


class DoneMode(CastMode):
    def __init__(self):
        super().__init__()
        self.done = True


@pytest.fixture
def udp_pair():
    hub_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    wand_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    hub_sock.bind(("127.0.0.1", 0))
    wand_sock.bind(("127.0.0.1", 0))
    wand_sock.settimeout(2.0)
    yield hub_sock, wand_sock
    hub_sock.close()
    wand_sock.close()


def test_serve_survives_mode_error_and_stops(make_hub, udp_pair, caplog):
    hub_sock, wand_sock = udp_pair
    wand_port = wand_sock.getsockname()[1]
    hub, _, _ = make_hub(send=lambda ip, data: hub_sock.sendto(data, (ip, wand_port)), mode=PressBoomMode())
    stop = threading.Event()
    thread = threading.Thread(target=hub.serve, args=(hub_sock, stop))
    thread.start()
    try:
        pressed = synth_rest(0.01, AXES, btn=True)[0]
        wand_sock.sendto(format_data(pressed), hub_sock.getsockname())
        assert wand_sock.recvfrom(64)[0] == PING
    finally:
        stop.set()
        thread.join(2.0)
    assert not thread.is_alive()
    assert "boom" in caplog.text


def test_serve_returns_when_mode_done(make_hub, udp_pair):
    hub_sock, _ = udp_pair
    hub, _, _ = make_hub(mode=DoneMode())
    thread = threading.Thread(target=hub.serve, args=(hub_sock, threading.Event()))
    thread.start()
    thread.join(2.0)
    assert not thread.is_alive()
