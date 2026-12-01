from __future__ import annotations

import math
from dataclasses import dataclass

Vec3 = tuple[float, float, float]

CSV_HEADER = "seq,t_us,ax,ay,az,gx,gy,gz,mx,my,mz,mag_new,btn"


@dataclass(frozen=True)
class Sample:
    seq: int
    t_us: int
    acc: Vec3
    gyro: Vec3
    mag: Vec3
    mag_new: bool
    btn: bool


@dataclass(frozen=True)
class Status:
    wand_id: str
    fw: str
    bat_mv: int
    rssi_dbm: int
    ip: str


@dataclass(frozen=True)
class Hello:
    wand_id: str
    fw: str
    ip: str


Packet = Sample | Status | Hello

_FLAGS = {"0": False, "1": True}


def _finite(text: str) -> float:
    value = float(text)
    # A NaN or inf would poison the AHRS state for every later frame.
    if not math.isfinite(value):
        raise ValueError(text)
    return value


def _parse_data(f: list[str]) -> Sample | None:
    if len(f) != 14 or f[12] not in _FLAGS or f[13] not in _FLAGS:
        return None
    v = [_finite(x) for x in f[3:12]]
    return Sample(
        int(f[1]),
        int(f[2]),
        (v[0], v[1], v[2]),
        (v[3], v[4], v[5]),
        (v[6], v[7], v[8]),
        _FLAGS[f[12]],
        _FLAGS[f[13]],
    )


def _parse_status(f: list[str]) -> Status | None:
    if len(f) != 6:
        return None
    return Status(f[1], f[2], int(f[3]), int(f[4]), f[5])


def _parse_hello(f: list[str]) -> Hello | None:
    if len(f) != 4:
        return None
    return Hello(f[1], f[2], f[3])


_PARSERS = {"D": _parse_data, "S": _parse_status, "HELLO": _parse_hello}


def parse_packet(data: bytes) -> Packet | None:
    try:
        fields = data.decode("ascii").rstrip("\r\n").split(",")
        parser = _PARSERS.get(fields[0])
        return parser(fields) if parser else None
    except (UnicodeDecodeError, ValueError):
        return None


def _data_fields(s: Sample) -> str:
    a, g, m = s.acc, s.gyro, s.mag
    return (
        f"{s.seq},{s.t_us},"
        f"{a[0]:.4f},{a[1]:.4f},{a[2]:.4f},"
        f"{g[0]:.3f},{g[1]:.3f},{g[2]:.3f},"
        f"{m[0]:.1f},{m[1]:.1f},{m[2]:.1f},"
        f"{int(s.mag_new)},{int(s.btn)}"
    )


def format_data(s: Sample) -> bytes:
    return f"D,{_data_fields(s)}\n".encode("ascii")


def format_status(st: Status) -> bytes:
    return f"S,{st.wand_id},{st.fw},{st.bat_mv},{st.rssi_dbm},{st.ip}\n".encode("ascii")


def format_hello(h: Hello) -> bytes:
    return f"HELLO,{h.wand_id},{h.fw},{h.ip}\n".encode("ascii")


def csv_row(s: Sample) -> str:
    return _data_fields(s)


def _clamp(value: int, hi: int) -> int:
    return max(0, min(hi, int(value)))


def ping() -> bytes:
    return b"PING\n"


def led(r: int, g: int, b: int) -> bytes:
    return f"LED,{_clamp(r, 255)},{_clamp(g, 255)},{_clamp(b, 255)}\n".encode("ascii")


def vib(ms: int) -> bytes:
    return f"VIB,{_clamp(ms, 2000)}\n".encode("ascii")
