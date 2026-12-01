from __future__ import annotations

import logging
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .actions import Adapter, Dispatcher, make_adapters
from .feedback import FeedbackScheduler, Item, fail_items, off_items, press_items, success_items
from .link import WandRegistry
from .orientation import Axes, Fusion, MagCal, in_sector
from .protocol import Hello, Sample, ping
from .recognize import Recognition, make_recognizer
from .segment import Press, Segment, Segmenter

log = logging.getLogger(__name__)

RECV_BYTES = 2048


@dataclass
class WandSession:
    ip: str
    fusion: Fusion
    segmenter: Segmenter
    heading_at_press: float | None = None


class Mode(Protocol):
    segment_limits: tuple[float, float] | None
    done: bool

    def on_press(self, hub: Hub, w: WandSession, now: float) -> None: ...

    def on_segment(self, hub: Hub, w: WandSession, seg: Segment, now: float) -> None: ...


class Hub:
    def __init__(
        self,
        cfg: dict,
        send: Callable[[str, bytes], None],
        mode: Mode,
        *,
        adapters: dict[str, Adapter] | None = None,
        local_path: Path | None = None,
    ) -> None:
        self.cfg = cfg
        self.mode = mode
        self.local_path = local_path
        self.axes = Axes.from_config(cfg)
        self.mag_cal = MagCal.from_config(cfg)
        net = cfg["net"]
        self.registry = WandRegistry(net["ping_period_s"], net["wand_expire_s"], net["dup_gap_us"])
        self.sessions: dict[str, WandSession] = {}
        self.feedback = FeedbackScheduler()
        self.dispatcher = Dispatcher(make_adapters(cfg) if adapters is None else adapters)
        self.recognizer = make_recognizer(cfg)
        self._send_raw = send

    def handle_datagram(self, ip: str, data: bytes, now: float) -> None:
        packet = self.registry.on_datagram(ip, data, now)
        if isinstance(packet, Hello):
            log.info("wand %s hello id=%s fw=%s", ip, packet.wand_id, packet.fw)
            self._send_pings(now)
        elif isinstance(packet, Sample):
            self._on_sample(ip, packet, now)

    def tick(self, now: float) -> None:
        self._send_pings(now)
        self._flush_feedback(now)
        for done in self.dispatcher.results():
            if done.error is None:
                continue
            log.warning("cast wand=%s %s.%s -> error %r", done.tag, done.device, done.action, done.error)
            if done.tag in self.registry.wands:
                self.give_feedback(done.tag, fail_items(self.cfg["feedback"]), now)
        # expire() deletes the state, so keep it to report the link stats of whoever goes.
        known = dict(self.registry.wands)
        for ip in self.registry.expire(now):
            st = known[ip]
            self.sessions.pop(ip, None)
            self.feedback.drop(ip)
            log.info(
                "wand %s gone received=%d lost=%d dup=%d stale=%d bad=%d",
                ip, st.received, st.lost, st.dropped_dup, st.stale, st.bad,
            )

    def give_feedback(self, ip: str, items: list[Item], now: float) -> None:
        self.feedback.schedule(ip, items, now)
        self._flush_feedback(now)

    def serve(self, sock: socket.socket, stop: threading.Event) -> None:
        sock.settimeout(0.01)
        try:
            while not stop.is_set() and not self.mode.done:
                self._receive_one(sock)
                self.tick(time.monotonic())
        finally:
            self.dispatcher.shutdown()

    def _receive_one(self, sock: socket.socket) -> None:
        try:
            data, addr = sock.recvfrom(RECV_BYTES)
        except TimeoutError:
            return
        except OSError as e:
            log.warning("receive failed: %s", e)
            return
        try:
            self.handle_datagram(addr[0], data, time.monotonic())
        except Exception:
            # A bug in one mode callback must not take the whole demo down with it.
            log.exception("handling datagram from %s failed", addr[0])

    def _on_sample(self, ip: str, s: Sample, now: float) -> None:
        w = self.sessions.get(ip)
        if w is None:
            w = self.sessions[ip] = self._new_session(ip)
        w.fusion.update(s)
        event = w.segmenter.feed(s)
        if isinstance(event, Press):
            w.heading_at_press = w.fusion.heading(self.axes.tip)
            self.mode.on_press(self, w, now)
        elif isinstance(event, Segment):
            self.mode.on_segment(self, w, event, now)

    def _new_session(self, ip: str) -> WandSession:
        limits = self.mode.segment_limits
        if limits is None:
            limits = (self.cfg["segment"]["min_s"], self.cfg["segment"]["max_s"])
        fusion = Fusion(self.cfg["fusion"]["gain"], self.mag_cal)
        return WandSession(ip, fusion, Segmenter(*limits))

    def _send_pings(self, now: float) -> None:
        for ip in self.registry.due_pings(now):
            self._send(ip, ping())

    def _flush_feedback(self, now: float) -> None:
        for ip, msg in self.feedback.due(now):
            self._send(ip, msg)

    def _send(self, ip: str, data: bytes) -> None:
        try:
            self._send_raw(ip, data)
        except OSError as e:
            log.warning("send to %s failed: %s", ip, e)


class CastMode:
    def __init__(self) -> None:
        self.segment_limits: tuple[float, float] | None = None
        self.done = False

    def on_press(self, hub: Hub, w: WandSession, now: float) -> None:
        hub.give_feedback(w.ip, press_items(hub.cfg["feedback"]), now)

    def on_segment(self, hub: Hub, w: WandSession, seg: Segment, now: float) -> None:
        if not seg.valid:
            hub.give_feedback(w.ip, off_items(), now)
            log.info("cast wand=%s duration=%.2fs -> dropped", w.ip, seg.duration_s)
            return
        rec = hub.recognizer.classify(seg.samples, hub.axes)
        mapping, result = self._cast(hub, w, rec.gesture)
        if result == "ok":
            color = hub.cfg["devices"][mapping["device"]]["color"]
            hub.give_feedback(w.ip, success_items(hub.cfg["feedback"], color), now)
        else:
            hub.give_feedback(w.ip, fail_items(hub.cfg["feedback"]), now)
        action = f"{mapping['device']}.{mapping['action']}" if mapping else "-"
        _log_cast(w, rec, action, result)

    def _cast(self, hub: Hub, w: WandSession, gesture: str | None) -> tuple[dict | None, str]:
        if gesture is None:
            return None, "unknown"
        mapping = hub.cfg["gestures"].get(gesture)
        if mapping is None or mapping["device"] not in hub.cfg["devices"]:
            return None, "unmapped"
        if not _pointing_ok(hub, w, mapping["device"]):
            return mapping, "miss"
        if not hub.dispatcher.submit(w.ip, mapping["device"], mapping["action"]):
            return mapping, "busy"
        return mapping, "ok"


def _pointing_ok(hub: Hub, w: WandSession, device: str) -> bool:
    pointing = hub.cfg["pointing"]
    target = hub.cfg.get("targets", {}).get(device)
    if not pointing["enabled"] or hub.mag_cal is None or target is None or w.heading_at_press is None:
        return True
    return in_sector(w.heading_at_press, target, pointing["half_width_deg"])


def _fmt_heading(heading: float | None) -> str:
    return "-" if heading is None else f"{heading:.0f}"


def _log_cast(w: WandSession, rec: Recognition, action: str, result: str) -> None:
    d = rec.debug
    log.info(
        "cast wand=%s heading=%s pitch=%.0f yaw=%.0f roll=%.0f sweep=%.0f taps=%d -> %s %s %s",
        w.ip, _fmt_heading(w.heading_at_press), d["pitch"], d["yaw"], d["roll"], d["sweep"], d["taps"],
        rec.gesture or "-", action, result,
    )
