from __future__ import annotations

import tomllib
from pathlib import Path

import tomli_w

HUB_DIR = Path(__file__).resolve().parent.parent


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _read(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def load_config(base: Path, local: Path | None) -> dict:
    cfg = _read(base)
    if local is not None and local.exists():
        cfg = _merge(cfg, _read(local))
    return cfg


def save_local(local: Path, section: str, values: dict) -> None:
    doc = _read(local) if local.exists() else {}
    doc[section] = values
    local.write_text(tomli_w.dumps(doc))
