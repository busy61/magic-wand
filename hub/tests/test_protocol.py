import pytest

from wandhub.protocol import (
    Hello,
    Sample,
    Status,
    csv_row,
    format_data,
    led,
    parse_packet,
    ping,
    vib,
)

LINE = b"D,7,123456,0.0100,-0.0200,0.9900,1.500,-2.000,0.250,12.5,-3.0,40.1,1,0\n"
S = Sample(7, 123456, (0.01, -0.02, 0.99), (1.5, -2.0, 0.25), (12.5, -3.0, 40.1), True, False)


def test_parse_data_line():
    assert parse_packet(LINE) == S


def test_parse_status():
    assert parse_packet(b"S,wand-a1b2c3,0.1.0,3987,-55,192.168.1.23\n") == Status(
        "wand-a1b2c3", "0.1.0", 3987, -55, "192.168.1.23"
    )


def test_parse_hello():
    assert parse_packet(b"HELLO,wand-a1b2c3,0.1.0,192.168.1.23\r\n") == Hello(
        "wand-a1b2c3", "0.1.0", "192.168.1.23"
    )


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"D,1,2",
        b"\xff\xfe",
        b"Q,1",
        b"HELLO,a,b",
        b"D,7,123456,0.01,0,1,0,0,0,0,0,0,2,0",
        b"D,x,123456,0.01,0,1,0,0,0,0,0,0,1,0",
        b"S,a,b,notint,-55,ip",
    ],
)
def test_parse_rejects_garbage(data):
    assert parse_packet(data) is None


def test_format_data_roundtrip():
    assert format_data(S) == LINE
    assert parse_packet(format_data(S)) == S


def test_commands():
    assert ping() == b"PING\n"
    assert led(300, -5, 10) == b"LED,255,0,10\n"
    assert vib(5000) == b"VIB,2000\n"
    assert vib(-1) == b"VIB,0\n"


def test_csv_row():
    assert csv_row(S) == LINE[2:-1].decode()
