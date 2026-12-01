from __future__ import annotations

import argparse
import logging
import socket
import threading
import time
from pathlib import Path

from .actions import make_adapters
from .config import HUB_DIR, load_config
from .hub import CastMode, Hub, Mode
from .modes import CalibrateAxesMode, CalibrateMagMode, CalibrateTargetsMode, RecordMode
from .recognize import make_recognizer

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", type=Path, default=HUB_DIR / "config.toml", help="shared settings, in git")
    common.add_argument(
        "--local", type=Path, default=HUB_DIR / "local.toml", help="calibration and private overrides, not in git"
    )
    parser = argparse.ArgumentParser(prog="python -m wandhub", description="Magic wand hub.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", parents=[common], help="recognize gestures and drive the devices")
    record = sub.add_parser("record", parents=[common], help="save every press as <data>/<label>/<label>_NNN.csv")
    record.add_argument("label")
    record.add_argument("--data", type=Path, help="default: the hub directory's [record] data_dir")
    sub.add_parser("calibrate-axes", parents=[common], help="find the tip and up axes from gravity")
    sub.add_parser("calibrate-mag", parents=[common], help="magnetometer hard/soft iron offsets")
    sub.add_parser("calibrate-targets", parents=[common], help="heading of each device from the demo spot")
    return parser


def _make_mode(args: argparse.Namespace, cfg: dict) -> Mode:
    match args.command:
        case "run":
            return CastMode()
        case "record":
            data = args.data if args.data is not None else HUB_DIR / cfg["record"]["data_dir"]
            return RecordMode(args.label, data)
        case "calibrate-axes":
            return CalibrateAxesMode()
        case "calibrate-mag":
            return CalibrateMagMode()
        case "calibrate-targets":
            return CalibrateTargetsMode(list(cfg["devices"]))
    raise ValueError(f"unknown command {args.command!r}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(format="%(asctime)s %(message)s", level=logging.INFO)
    try:
        cfg = load_config(args.config, args.local)
        adapters = make_adapters(cfg)
        make_recognizer(cfg)
    except (OSError, ValueError) as e:
        log.error("bad config: %s", e)
        return 2
    if args.command == "calibrate-targets" and "mag" not in cfg:
        log.error("run calibrate-mag first: no [mag] in %s", args.local)
        return 2
    mode = _make_mode(args, cfg)
    net = cfg["net"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((net["listen_host"], net["hub_port"]))
        except OSError as e:
            log.error("cannot listen on %s:%d: %s", net["listen_host"], net["hub_port"], e)
            return 1
        hub = Hub(
            cfg,
            lambda ip, data: sock.sendto(data, (ip, net["wand_port"])),
            mode,
            adapters=adapters,
            local_path=args.local,
        )
        log.info("%s: listening on %s:%d", args.command, net["listen_host"], net["hub_port"])
        if prompt := getattr(mode, "prompt", None):
            log.info(prompt())
        try:
            hub.serve(sock, threading.Event())
            if mode.done:
                # serve() returns on the frame that finished the mode; without this the
                # wand keeps the green calibration light until someone sends it LED,0,0,0.
                time.sleep(cfg["feedback"]["success_hold_s"])
                hub.tick(time.monotonic())
        except KeyboardInterrupt:
            log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
