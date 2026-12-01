from wandhub.link import WandRegistry
from wandhub.protocol import Hello, Sample, Status, format_data, format_hello, format_status

IP = "10.0.0.5"
HELLO = format_hello(Hello("wand-a1b2c3", "0.1.0", IP))


def data(seq, t_us):
    return format_data(Sample(seq, t_us, (0.0, 0.0, 1.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), False, False))


def registry():
    return WandRegistry(ping_period_s=0.5, expire_s=5.0, dup_gap_us=2000)


def test_hello_registers_and_pings_now():
    reg = registry()
    assert isinstance(reg.on_datagram(IP, HELLO, 100.0), Hello)
    assert reg.wands[IP].wand_id == "wand-a1b2c3"
    assert reg.due_pings(100.0) == [IP]
    assert reg.due_pings(100.2) == []
    assert reg.due_pings(100.5) == [IP]


def test_any_valid_packet_registers():
    reg = registry()
    assert isinstance(reg.on_datagram(IP, data(1, 0), 100.0), Sample)
    assert IP in reg.wands
    assert reg.due_pings(100.0) == [IP]


def test_status_sets_wand_id():
    reg = registry()
    status = format_status(Status("wand-a1b2c3", "0.1.0", 3987, -55, IP))
    assert isinstance(reg.on_datagram(IP, status, 100.0), Status)
    assert reg.wands[IP].wand_id == "wand-a1b2c3"


def test_hello_from_known_wand_pings_immediately():
    reg = registry()
    reg.on_datagram(IP, data(1, 0), 100.0)
    assert reg.due_pings(100.0) == [IP]
    assert reg.due_pings(100.1) == []
    reg.on_datagram(IP, HELLO, 100.1)
    assert reg.due_pings(100.1) == [IP]


def test_drops_catch_up_frames():
    reg = registry()
    assert reg.on_datagram(IP, data(1, 0), 100.0) is not None
    assert reg.on_datagram(IP, data(2, 10000), 100.01) is not None
    assert reg.on_datagram(IP, data(3, 10500), 100.011) is None
    assert reg.wands[IP].dropped_dup == 1
    assert isinstance(reg.on_datagram(IP, data(4, 20000), 100.02), Sample)
    assert reg.wands[IP].lost == 0


def test_catch_up_frame_still_counts_as_seen():
    reg = registry()
    reg.on_datagram(IP, data(1, 0), 100.0)
    reg.on_datagram(IP, data(2, 500), 103.0)
    assert reg.expire(107.0) == []


def test_counts_seq_loss():
    reg = registry()
    for seq in (1, 2, 5):
        reg.on_datagram(IP, data(seq, seq * 10000), 100.0)
    assert reg.wands[IP].lost == 2
    assert reg.on_datagram(IP, data(6, 50500), 100.0) is None
    assert isinstance(reg.on_datagram(IP, data(7, 70000), 100.0), Sample)
    assert reg.wands[IP].lost == 2


def test_wand_reboot_resets_tracking():
    reg = registry()
    reg.on_datagram(IP, data(500, 5_000_000), 100.0)
    assert isinstance(reg.on_datagram(IP, data(0, 1000), 101.0), Sample)
    assert reg.wands[IP].lost == 0
    assert reg.wands[IP].dropped_dup == 0
    assert isinstance(reg.on_datagram(IP, data(1, 11000), 101.01), Sample)
    assert reg.wands[IP].lost == 0


def test_time_going_back_alone_is_a_reboot():
    reg = registry()
    reg.on_datagram(IP, data(5, 5_000_000), 100.0)
    assert isinstance(reg.on_datagram(IP, data(9, 1000), 101.0), Sample)
    assert reg.wands[IP].lost == 0
    assert reg.wands[IP].dropped_dup == 0


def test_bad_packet_counted():
    reg = registry()
    assert reg.on_datagram(IP, b"garbage", 100.0) is None
    assert reg.bad_packets == 1
    assert IP not in reg.wands
    reg.on_datagram(IP, HELLO, 100.0)
    assert reg.on_datagram(IP, b"garbage", 100.1) is None
    assert reg.bad_packets == 2
    assert reg.wands[IP].bad == 1


def test_expire_after_5s():
    reg = registry()
    reg.on_datagram(IP, HELLO, 99.0)
    reg.on_datagram(IP, data(1, 0), 100.0)
    reg.on_datagram(IP, b"garbage", 102.0)
    assert reg.expire(104.9) == []
    assert reg.expire(105.0) == [IP]
    assert IP not in reg.wands
    assert reg.due_pings(105.0) == []


def test_duplicated_datagram_is_dropped():
    reg = registry()
    reg.on_datagram(IP, data(10, 100000), 100.0)
    assert reg.on_datagram(IP, data(10, 100000), 100.0) is None
    assert isinstance(reg.on_datagram(IP, data(11, 110000), 100.0), Sample)
    assert reg.wands[IP].lost == 0
    assert reg.wands[IP].stale == 1


def test_reordered_datagram_is_dropped():
    reg = registry()
    reg.on_datagram(IP, data(10, 100000), 100.0)
    reg.on_datagram(IP, data(12, 120000), 100.0)
    assert reg.on_datagram(IP, data(11, 110000), 100.0) is None
    assert isinstance(reg.on_datagram(IP, data(13, 130000), 100.0), Sample)
    assert reg.wands[IP].lost == 1


def test_hello_resets_tracking():
    reg = registry()
    reg.on_datagram(IP, data(300, 4_000_000), 100.0)
    reg.on_datagram(IP, HELLO, 101.0)
    assert isinstance(reg.on_datagram(IP, data(0, 4_500_000), 101.5), Sample)
    assert reg.wands[IP].lost == 0
