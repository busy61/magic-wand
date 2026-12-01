import socket
import threading
import time

from helpers import recording_adapters, wait_for
from wandhub.config import HUB_DIR, load_config
from wandhub.fake import FakeWand
from wandhub.hub import CastMode, Hub
from wandhub.protocol import led
from wandhub.synth import GESTURES

YELLOW, BLUE, PURPLE = led(255, 180, 0), led(0, 80, 255), led(160, 0, 255)


def test_e2e_six_gestures():
    cfg = load_config(HUB_DIR / "config.toml", None)
    hub_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    hub_sock.bind(("127.0.0.1", 0))
    wand = FakeWand(hub_sock.getsockname(), bind=("127.0.0.1", 0))
    cfg["net"]["wand_port"] = wand.bound_port
    adapters, calls = recording_adapters(cfg)
    hub = Hub(
        cfg,
        lambda ip, data: hub_sock.sendto(data, (ip, cfg["net"]["wand_port"])),
        CastMode(),
        adapters=adapters,
    )
    stop = threading.Event()
    threads = [
        threading.Thread(target=hub.serve, args=(hub_sock, stop), daemon=True),
        threading.Thread(target=wand.run, args=(stop,), daemon=True),
    ]
    for t in threads:
        t.start()
    try:
        assert wait_for(lambda: wand.streaming, timeout=3.0)
        for gesture in GESTURES:
            wand.cast(gesture)
            time.sleep(0.8)
        wait_for(lambda: len(calls) >= 6 and PURPLE in wand.received, timeout=2.0)
    finally:
        stop.set()
        for t in threads:
            t.join(timeout=5.0)
        hub_sock.close()

    assert not any(t.is_alive() for t in threads)
    assert calls == [
        ("light", "on"),
        ("light", "off"),
        ("curtain", "open"),
        ("curtain", "close"),
        ("clerk", "photo"),
        ("clerk", "print"),
    ]
    received = wand.received
    assert YELLOW in received and BLUE in received and PURPLE in received
    assert not any(d.startswith(b"TXT") for d in received)
