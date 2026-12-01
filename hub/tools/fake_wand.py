from __future__ import annotations

import argparse
import logging
import sys
import threading
import time

from wandhub.fake import FakeWand
from wandhub.protocol import ping
from wandhub.synth import GESTURES

log = logging.getLogger("fake_wand")

KEYS = {
    "u": "flick_up",
    "d": "flick_down",
    "r": "swipe_right",
    "l": "swipe_left",
    "t": "double_tap",
    "c": "circle",
}
AUTO_GAP_S = 1.5
CONNECT_TIMEOUT_S = 10.0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Pretend to be a wand: HELLO, 100 Hz D frames, synthetic gestures.")
    p.add_argument("--hub", default="255.255.255.255", help="where HELLO goes; broadcast by default")
    p.add_argument("--hub-port", type=int, default=5005)
    p.add_argument("--port", type=int, default=5006, help="local port the hub sends commands to")
    p.add_argument("--heading", type=float, default=0.0, help="compass heading the wand points at, degrees")
    p.add_argument(
        "--auto", action="store_true", help=f"once connected, do every gesture {AUTO_GAP_S} s apart, then exit"
    )
    return p


def _print_commands(wand: FakeWand, stop: threading.Event) -> None:
    seen = 0
    while True:
        stopping = stop.wait(0.05)
        received = wand.received
        for data in received[seen:]:
            if data != ping():
                log.info("rx %s", data.decode("ascii", "replace").rstrip())
        seen = len(received)
        if stopping:
            return


def _wait_for_hub(wand: FakeWand, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while not wand.streaming:
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def _auto(wand: FakeWand) -> int:
    if not _wait_for_hub(wand, CONNECT_TIMEOUT_S):
        log.error("no hub answered within %.0f s", CONNECT_TIMEOUT_S)
        return 1
    for gesture in GESTURES:
        log.info("cast %s", gesture)
        wand.cast(gesture)
        time.sleep(AUTO_GAP_S)
    return 0


def _interactive(wand: FakeWand) -> int:
    keys = ", ".join(f"{k}={g}" for k, g in KEYS.items())
    log.info("type letters then Enter (%s); Ctrl-D quits", keys)
    for line in sys.stdin:
        for ch in line.strip():
            gesture = KEYS.get(ch.lower())
            if gesture is None:
                log.info("unknown key %r", ch)
            else:
                log.info("cast %s", gesture)
                wand.cast(gesture)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(format="%(asctime)s %(message)s", level=logging.INFO)
    try:
        wand = FakeWand((args.hub, args.hub_port), ("0.0.0.0", args.port), heading_deg=args.heading)
    except OSError as e:
        log.error("cannot listen on port %d: %s", args.port, e)
        return 1
    log.info("fake wand on port %d, HELLO to %s:%d", wand.bound_port, args.hub, args.hub_port)
    stop = threading.Event()
    threads = [
        threading.Thread(target=wand.run, args=(stop,), daemon=True),
        threading.Thread(target=_print_commands, args=(wand, stop), daemon=True),
    ]
    for t in threads:
        t.start()
    try:
        return _auto(wand) if args.auto else _interactive(wand)
    except KeyboardInterrupt:
        return 0
    finally:
        stop.set()
        for t in threads:
            t.join(timeout=2.0)


if __name__ == "__main__":
    raise SystemExit(main())
