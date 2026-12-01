from __future__ import annotations

import logging
import queue
import socket
import threading
import time
from collections import deque
from dataclasses import replace

from .orientation import DEFAULT_AXES
from .protocol import Hello, Sample, Status, format_data, format_hello, format_status
from .synth import GESTURES, STEP_US, synth_cast, synth_rest

log = logging.getLogger(__name__)

WAND_ID = "wand-fake01"
FW = "fake"
FAKE_BAT_MV = 4000
FAKE_RSSI_DBM = -50
TICK_S = STEP_US / 1e6
MAX_LAG_TICKS = 5
BEACON_PERIOD_S = 1.0
HUB_TIMEOUT_S = 3.0
REST_CHUNK_S = 1.0
MAX_COMMAND_BYTES = 63
RECV_BYTES = 2048


def _is_uint(text: str, hi: int | None = None) -> bool:
    return text.isascii() and text.isdigit() and (hi is None or int(text) <= hi)


def _is_command(data: bytes) -> bool:
    """Same acceptance rules as the firmware's parseCommand."""
    if len(data) > MAX_COMMAND_BYTES and not data.startswith(b"TXT,"):
        return False
    try:
        text = data.decode("ascii").removesuffix("\n").removesuffix("\r")
    except UnicodeDecodeError:
        return False
    if text == "PING" or text.startswith("TXT,"):
        return True
    if text.startswith("LED,"):
        fields = text[4:].split(",")
        return len(fields) == 3 and all(_is_uint(f, 255) for f in fields)
    if text.startswith("VIB,"):
        return _is_uint(text[4:])
    return False


def _local_ip(bind_host: str, hub_host: str) -> str:
    if bind_host not in ("", "0.0.0.0"):
        return bind_host
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        # connect() on UDP only picks the outgoing interface; nothing is sent.
        probe.connect((hub_host, 9))
        return probe.getsockname()[0]
    except OSError:
        return "0.0.0.0"
    finally:
        probe.close()


class FakeWand:
    def __init__(
        self,
        hub_addr: tuple[str, int],
        bind: tuple[str, int] = ("0.0.0.0", 5006),
        *,
        heading_deg: float = 0.0,
    ) -> None:
        self.hub_addr = hub_addr
        self.heading_deg = heading_deg
        self.streaming = False
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hub_addr[0].endswith(".255"):
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self._sock.bind(bind)
        self.bound_port: int = self._sock.getsockname()[1]
        self._ip = _local_ip(bind[0], hub_addr[0])
        self._lock = threading.Lock()
        self._received: list[bytes] = []
        self._gestures: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._frames: deque[Sample] = deque()
        self._in_gesture = False
        self._seq = 0
        self._seed = 0
        self._hub: tuple[str, int] | None = None
        self._last_command = 0.0

    @property
    def received(self) -> list[bytes]:
        with self._lock:
            return list(self._received)

    def cast(self, gesture: str) -> None:
        if gesture not in GESTURES:
            raise ValueError(f"unknown gesture {gesture!r}")
        self._gestures.put(gesture)

    def run(self, stop: threading.Event) -> None:
        start = time.perf_counter()
        next_tick = next_beacon = start
        try:
            while not stop.is_set():
                now = time.perf_counter()
                self._check_link(now)
                if now >= next_tick:
                    # Same as the firmware's Ticker: after a stall, jump ahead instead of bursting stale frames.
                    if now - next_tick > MAX_LAG_TICKS * TICK_S:
                        next_tick = now
                    self._sample(round((next_tick - start) * 1e6))
                    next_tick += TICK_S
                if now >= next_beacon:
                    self._beacon()
                    next_beacon = now + BEACON_PERIOD_S
                self._receive(min(next_tick, next_beacon) - time.perf_counter())
        finally:
            self._sock.close()

    def _check_link(self, now: float) -> None:
        if self.streaming and now - self._last_command >= HUB_TIMEOUT_S:
            self.streaming = False
            self._hub = None
            log.info("no command from the hub for %.0f s, searching", HUB_TIMEOUT_S)

    def _receive(self, timeout: float) -> None:
        self._sock.settimeout(max(timeout, 0.001))
        try:
            data, addr = self._sock.recvfrom(RECV_BYTES)
        except TimeoutError:
            return
        except OSError as e:
            log.debug("receive failed: %s", e)
            return
        with self._lock:
            self._received.append(data)
        if not _is_command(data):
            return
        self._last_command = time.perf_counter()
        hub = (addr[0], self.hub_addr[1])
        if hub != self._hub:
            log.info("streaming to hub %s:%d", *hub)
        self._hub = hub
        self.streaming = True

    def _beacon(self) -> None:
        if self.streaming and self._hub is not None:
            self._send(format_status(Status(WAND_ID, FW, FAKE_BAT_MV, FAKE_RSSI_DBM, self._ip)), self._hub)
        else:
            self._send(format_hello(Hello(WAND_ID, FW, self._ip)), self.hub_addr)

    def _sample(self, t_us: int) -> None:
        if not self.streaming or self._hub is None:
            return
        s = replace(self._next_frame(), seq=self._seq, t_us=t_us)
        self._seq += 1
        self._send(format_data(s), self._hub)

    def _next_frame(self) -> Sample:
        if not self._frames:
            self._in_gesture = False
        if not self._in_gesture:
            try:
                gesture = self._gestures.get_nowait()
            except queue.Empty:
                pass
            else:
                frames = synth_cast(gesture, DEFAULT_AXES, heading_deg=self.heading_deg, seed=self._next_seed())
                self._frames = deque(frames)
                self._in_gesture = True
        if not self._frames:
            rest = synth_rest(REST_CHUNK_S, DEFAULT_AXES, heading_deg=self.heading_deg, seed=self._next_seed())
            self._frames.extend(rest)
        return self._frames.popleft()

    def _next_seed(self) -> int:
        self._seed += 1
        return self._seed

    def _send(self, data: bytes, addr: tuple[str, int]) -> None:
        try:
            self._sock.sendto(data, addr)
        except OSError as e:
            log.warning("send to %s:%d failed: %s", addr[0], addr[1], e)
