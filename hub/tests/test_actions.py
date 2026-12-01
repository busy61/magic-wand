import copy
import logging
import threading
import time

import pytest

from wandhub.actions import Dispatcher, Done, LogAdapter, make_adapters
from wandhub.config import HUB_DIR, load_config

CFG = load_config(HUB_DIR / "config.toml", None)


class BlockingAdapter:
    def __init__(self):
        self.release = threading.Event()
        self.calls = []

    def run(self, action):
        self.calls.append(action)
        if not self.release.wait(5.0):
            raise TimeoutError("test never released the adapter")


class RaisingAdapter:
    def __init__(self, exc):
        self.exc = exc

    def run(self, action):
        raise self.exc


class NullAdapter:
    def run(self, action):
        pass


def wait_results(d, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        got = d.results()
        if got:
            return got
        time.sleep(0.01)
    return []


@pytest.fixture
def blocking():
    adapter = BlockingAdapter()
    yield adapter
    adapter.release.set()


def test_make_adapters_from_config():
    adapters = make_adapters(CFG)
    assert set(adapters) == {"light", "curtain", "clerk"}
    assert all(isinstance(a, LogAdapter) for a in adapters.values())


def test_make_adapters_rejects_unknown_kind():
    cfg = copy.deepcopy(CFG)
    cfg["devices"]["light"]["adapter"] = "ha"
    with pytest.raises(ValueError):
        make_adapters(cfg)


def test_log_adapter_logs(caplog):
    with caplog.at_level(logging.INFO):
        LogAdapter("light").run("on")
    assert "light" in caplog.text and "on" in caplog.text


def test_dispatch_runs_in_background(blocking):
    d = Dispatcher({"light": blocking})
    start = time.monotonic()
    assert d.submit("10.0.0.5", "light", "on") is True
    assert time.monotonic() - start < 0.1
    time.sleep(0.05)
    assert d.results() == []
    blocking.release.set()
    assert wait_results(d) == [Done("10.0.0.5", "light", "on", None)]
    d.shutdown()


def test_busy_device_rejects(blocking):
    d = Dispatcher({"light": blocking, "curtain": NullAdapter()})
    assert d.submit("a", "light", "on") is True
    assert d.submit("b", "light", "off") is False
    assert d.submit("c", "curtain", "open") is True
    blocking.release.set()
    time.sleep(0.1)
    assert blocking.calls == ["on"]
    d.shutdown()


def test_adapter_error_reported():
    boom = RuntimeError("boom")
    d = Dispatcher({"clerk": RaisingAdapter(boom)})
    assert d.submit("10.0.0.5", "clerk", "print") is True
    [done] = wait_results(d)
    assert (done.tag, done.device, done.action) == ("10.0.0.5", "clerk", "print")
    assert done.error is boom
    d.shutdown()


def test_unknown_device_reported_not_raised():
    d = Dispatcher({})
    assert d.submit("10.0.0.5", "lamp", "on") is True
    [done] = wait_results(d)
    assert isinstance(done.error, KeyError)
    d.shutdown()


def test_device_free_after_done():
    d = Dispatcher({"light": NullAdapter()})
    assert d.submit("a", "light", "on") is True
    assert len(wait_results(d)) == 1
    assert d.submit("a", "light", "off") is True
    assert wait_results(d) == [Done("a", "light", "off", None)]
    d.shutdown()
