from __future__ import annotations

from dataclasses import dataclass

from .protocol import Hello, Packet, Sample, Status, parse_packet

REBOOT_BACKSTEP_US = 1_000_000


@dataclass
class WandState:
    ip: str
    last_seen: float
    wand_id: str | None = None
    last_seq: int | None = None
    last_t_us: int | None = None
    received: int = 0
    lost: int = 0
    dropped_dup: int = 0
    stale: int = 0
    bad: int = 0
    next_ping: float = 0.0


class WandRegistry:
    def __init__(self, ping_period_s: float, expire_s: float, dup_gap_us: int) -> None:
        self.ping_period_s = ping_period_s
        self.expire_s = expire_s
        self.dup_gap_us = dup_gap_us
        self.wands: dict[str, WandState] = {}
        self.bad_packets = 0

    def on_datagram(self, ip: str, data: bytes, now: float) -> Packet | None:
        packet = parse_packet(data)
        if packet is None:
            self.bad_packets += 1
            if ip in self.wands:
                self.wands[ip].bad += 1
            return None

        w = self.wands.get(ip)
        if w is None:
            w = self.wands[ip] = WandState(ip, now, next_ping=now)
        w.last_seen = now
        if isinstance(packet, (Hello, Status)):
            w.wand_id = packet.wand_id
        if isinstance(packet, Hello):
            w.next_ping = now
            w.last_seq = w.last_t_us = None
        if isinstance(packet, Sample) and not self._track(w, packet):
            return None
        return packet

    def _track(self, w: WandState, s: Sample) -> bool:
        w.received += 1
        prev_seq, prev_t_us = w.last_seq, w.last_t_us
        if prev_seq is None or prev_t_us is None or s.t_us < prev_t_us - REBOOT_BACKSTEP_US:
            w.last_seq, w.last_t_us = s.seq, s.t_us
            return True
        # A small step back is a duplicated or reordered datagram, not a reboot (a rebooted wand
        # re-sends HELLO first); passing it on would give fusion dt <= 0 and restart the AHRS.
        if s.seq <= prev_seq:
            w.stale += 1
            return False
        # Tracking follows every D frame, dropped ones included, so a dropped
        # catch-up frame's seq is not later counted as lost.
        w.last_seq, w.last_t_us = s.seq, s.t_us
        if s.seq > prev_seq + 1:
            w.lost += s.seq - prev_seq - 1
        if s.t_us - prev_t_us < self.dup_gap_us:
            w.dropped_dup += 1
            return False
        return True

    def due_pings(self, now: float) -> list[str]:
        due = [w for w in self.wands.values() if w.next_ping <= now]
        for w in due:
            w.next_ping = now + self.ping_period_s
        return [w.ip for w in due]

    def expire(self, now: float) -> list[str]:
        gone = [ip for ip, w in self.wands.items() if now - w.last_seen >= self.expire_s]
        for ip in gone:
            del self.wands[ip]
        return gone
