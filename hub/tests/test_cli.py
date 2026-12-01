import socket

import pytest

from wandhub.__main__ import build_parser, main


@pytest.fixture
def no_socket(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)


def test_cli_parses_commands():
    parser = build_parser()
    assert parser.parse_args(["record", "flick_up"]).label == "flick_up"
    for command in ["run", "calibrate-axes", "calibrate-mag", "calibrate-targets"]:
        assert parser.parse_args([command]).command == command


def test_calibrate_targets_requires_mag(tmp_path, no_socket):
    assert main(["calibrate-targets", "--local", str(tmp_path / "none.toml")]) == 2


def test_run_rejects_unknown_adapter(tmp_path, no_socket):
    local = tmp_path / "local.toml"
    local.write_text('[devices.light]\nadapter = "ha"\n')
    assert main(["run", "--local", str(local)]) == 2
