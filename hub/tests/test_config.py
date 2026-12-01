import tomllib

from wandhub.config import HUB_DIR, load_config, save_local

BASE = HUB_DIR / "config.toml"


def test_local_overrides_nested_key(tmp_path):
    local = tmp_path / "local.toml"
    local.write_text("[pointing]\nhalf_width_deg = 20.0\n")
    cfg = load_config(BASE, local)
    assert cfg["pointing"]["half_width_deg"] == 20.0
    assert cfg["pointing"]["enabled"] is True


def test_missing_local_is_fine(tmp_path):
    cfg = load_config(BASE, tmp_path / "none.toml")
    assert cfg["net"]["hub_port"] == 5005
    assert load_config(BASE, None) == cfg


def test_local_adds_new_section(tmp_path):
    local = tmp_path / "local.toml"
    local.write_text("[targets]\nlight = 90.0\n")
    cfg = load_config(BASE, local)
    assert cfg["targets"] == {"light": 90.0}
    assert cfg["gestures"]["circle"] == {"device": "clerk", "action": "print"}


def test_save_local_keeps_other_sections(tmp_path):
    local = tmp_path / "local.toml"
    save_local(local, "axes", {"tip": [0.0, 1.0, 0.0], "up": [0.0, 0.0, 1.0]})
    save_local(local, "mag", {"offset": [10.0, -5.0, 3.0], "scale": [1.0, 0.9, 1.1]})
    doc = tomllib.loads(local.read_text())
    assert doc["axes"]["tip"] == [0.0, 1.0, 0.0]
    assert doc["mag"]["offset"] == [10.0, -5.0, 3.0]


def test_save_local_replaces_whole_section(tmp_path):
    local = tmp_path / "local.toml"
    save_local(local, "targets", {"light": 90.0, "curtain": 180.0})
    save_local(local, "targets", {"clerk": 270.0})
    assert tomllib.loads(local.read_text())["targets"] == {"clerk": 270.0}


def test_shipped_config_matches_spec():
    cfg = load_config(BASE, None)
    assert cfg["gestures"] == {
        "flick_up": {"device": "light", "action": "on"},
        "flick_down": {"device": "light", "action": "off"},
        "swipe_right": {"device": "curtain", "action": "open"},
        "swipe_left": {"device": "curtain", "action": "close"},
        "double_tap": {"device": "clerk", "action": "photo"},
        "circle": {"device": "clerk", "action": "print"},
    }
    assert {name: dev["adapter"] for name, dev in cfg["devices"].items()} == {
        "light": "log",
        "curtain": "log",
        "clerk": "log",
    }
