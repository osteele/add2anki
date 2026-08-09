"""Tests for configuration persistence."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from add2anki.config import Add2ankiConfig, load_config, save_config


def test_save_config_replaces_file_atomically(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text('{"deck_name": "Old"}', encoding="utf-8")

    with patch("add2anki.config.get_config_path", return_value=config_path):
        save_config(Add2ankiConfig(deck_name="New", note_type="Basic"))

    assert json.loads(config_path.read_text(encoding="utf-8")) == {
        "note_type": "Basic",
        "deck_name": "New",
    }
    assert list(tmp_path.iterdir()) == [config_path]


def test_load_config_warns_and_recovers_from_invalid_json(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text("not json", encoding="utf-8")

    with (
        patch("add2anki.config.get_config_path", return_value=config_path),
        pytest.warns(UserWarning, match="Ignoring invalid configuration"),
    ):
        config = load_config()

    assert config == Add2ankiConfig()


def test_save_config_preserves_previous_file_when_replace_fails(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    original = '{"deck_name": "Old"}\n'
    config_path.write_text(original, encoding="utf-8")

    with (
        patch("add2anki.config.get_config_path", return_value=config_path),
        patch("add2anki.config.os.replace", side_effect=OSError("disk failure")),
        pytest.raises(OSError, match="disk failure"),
    ):
        save_config(Add2ankiConfig(deck_name="New"))

    assert config_path.read_text(encoding="utf-8") == original
    assert list(tmp_path.iterdir()) == [config_path]
