"""Tests for the Sentence class and related functionality."""

import os
from unittest.mock import MagicMock, patch

import pytest

from add2anki.anki_client import Deck, Model, Note
from add2anki.cli import (
    LANGUAGE_CODE_TO_NAME,
    SPECIAL_FIELD_NAMES,
    Sentence,
    add_sentence,
    create_sentence,
)
from add2anki.exceptions import (
    DeckError,
    FieldMappingError,
    InvalidArgumentError,
    ModelError,
    SentenceError,
)


def test_create_sentence_default_values() -> None:
    """Test creating a Sentence with default values."""
    sentence = create_sentence(
        text="Hello",
        translation="你好",
    )

    assert sentence.text == "Hello"
    assert sentence.translation == "你好"
    assert sentence.pronunciation is None
    assert sentence.audio is None
    assert sentence.source_lang == "en"  # default
    assert sentence.target_lang == "zh"  # default
    assert sentence.pronunciation_script is None


def test_create_sentence_with_pronunciation() -> None:
    """Test creating a Sentence with pronunciation."""
    sentence = create_sentence(
        text="Hello",
        translation="你好",
        pronunciation="Nǐ hǎo",
    )

    assert sentence.text == "Hello"
    assert sentence.translation == "你好"
    assert sentence.pronunciation == "Nǐ hǎo"
    assert sentence.audio is None
    assert sentence.source_lang == "en"
    assert sentence.target_lang == "zh"
    assert sentence.pronunciation_script == "Pinyin"  # auto-assigned for Chinese


def test_create_sentence_japanese() -> None:
    """Test creating a Japanese Sentence."""
    sentence = create_sentence(
        text="Hello",
        translation="こんにちは",
        pronunciation="Konnichiwa",
        source_lang="en",
        target_lang="ja",
        pronunciation_script="Hiragana",
    )

    assert sentence.text == "Hello"
    assert sentence.translation == "こんにちは"
    assert sentence.pronunciation == "Konnichiwa"
    assert sentence.audio is None
    assert sentence.source_lang == "en"
    assert sentence.target_lang == "ja"
    assert sentence.pronunciation_script == "Hiragana"


def test_sentence_direct_instantiation() -> None:
    """Test directly creating a Sentence object."""
    sentence = Sentence(
        text="Hello",
        translation="你好",
        pronunciation="Nǐ hǎo",
        audio="/path/to/audio.mp3",
        source_lang="en",
        target_lang="zh",
        pronunciation_script="Pinyin",
    )

    assert sentence.text == "Hello"
    assert sentence.translation == "你好"
    assert sentence.pronunciation == "Nǐ hǎo"
    assert sentence.audio == "/path/to/audio.mp3"
    assert sentence.source_lang == "en"
    assert sentence.target_lang == "zh"
    assert sentence.pronunciation_script == "Pinyin"


def test_add_sentence_basic() -> None:
    """Test the basic functionality of add_sentence."""
    # Create mock objects
    mock_anki_client = MagicMock()
    mock_note = MagicMock(spec=Note)
    mock_note.id = 12345
    mock_anki_client.add_note.return_value = mock_note

    # Create test objects
    deck = Deck(id=1, name="Test Deck")
    model = Model(
        id=2, name="Test Model", fields=["English", "Chinese", "Pinyin"], templates=["Card 1"], sort_field_idx=0
    )
    sentence = create_sentence(
        text="Hello",
        translation="你好",
        pronunciation="Nǐ hǎo",
    )

    # Call the function
    with patch("add2anki.cli.console"):  # Suppress console output
        result = add_sentence(
            sentence=sentence,
            deck=deck,
            model=model,
            anki_client=mock_anki_client,
            tags=["test"],
        )

    # Verify results
    assert result is mock_note
    mock_anki_client.add_note.assert_called_once()
    call_args = mock_anki_client.add_note.call_args[1]
    assert call_args["deck_name"] == deck
    assert call_args["model_name"] == model
    assert call_args["fields"]["English"] == "Hello"
    assert call_args["fields"]["Chinese"] == "你好"
    assert call_args["fields"]["Pinyin"] == "Nǐ hǎo"
    assert call_args["tags"] == ["test"]


def test_add_sentence_field_mapping() -> None:
    """Test field mapping in add_sentence."""
    # Create mock objects
    mock_anki_client = MagicMock()
    mock_note = MagicMock(spec=Note)
    mock_note.id = 12345
    mock_anki_client.add_note.return_value = mock_note

    # Create test objects with semantically relevant field names
    deck = Deck(id=1, name="Test Deck")
    model = Model(
        id=2,
        name="Test Model",
        fields=["English", "Chinese", "Pinyin", "Notes"],  # Use standard names
        templates=["Card 1"],
        sort_field_idx=0,
    )
    sentence = create_sentence(
        text="Hello",
        translation="你好",
        pronunciation="Nǐ hǎo",
    )

    # Call the function
    with patch("add2anki.cli.console"):  # Suppress console output
        result = add_sentence(
            sentence=sentence,
            deck=deck,
            model=model,
            anki_client=mock_anki_client,
        )

    # Verify results - should map correctly now
    assert result is mock_note
    call_args = mock_anki_client.add_note.call_args[1]
    assert call_args["fields"]["English"] == "Hello"
    assert call_args["fields"]["Chinese"] == "你好"
    assert call_args["fields"]["Pinyin"] == "Nǐ hǎo"
    assert "Notes" not in call_args["fields"]  # Notes field should not be populated


def test_add_sentence_with_audio() -> None:
    """Test add_sentence with audio."""
    # Create mock objects
    mock_anki_client = MagicMock()
    mock_note = MagicMock(spec=Note)
    mock_note.id = 12345
    mock_anki_client.add_note.return_value = mock_note

    # Create test objects
    deck = Deck(id=1, name="Test Deck")
    model = Model(
        id=2,
        name="Test Model",
        fields=["English", "Chinese", "Pinyin", "Sound"],
        templates=["Card 1"],
        sort_field_idx=0,
    )

    # Create a temporary audio file for testing
    audio_path = "/tmp/test_audio.mp3"
    with patch("os.path.exists", return_value=True):  # Mock file existence
        sentence = create_sentence(
            text="Hello",
            translation="你好",
            pronunciation="Nǐ hǎo",
            audio_path=audio_path,
        )

        # Call the function
        with patch("add2anki.cli.console"):  # Suppress console output
            result = add_sentence(
                sentence=sentence,
                deck=deck,
                model=model,
                anki_client=mock_anki_client,
            )

    # Verify results
    assert result is mock_note
    call_args = mock_anki_client.add_note.call_args[1]
    # Check audio field is set
    assert call_args["fields"]["Sound"] == f"[sound:{os.path.basename(audio_path)}]"


def test_add_sentence_validation_errors() -> None:
    """Test validation errors in add_sentence."""
    # Create test objects
    deck = Deck(id=1, name="Test Deck")
    model = Model(id=2, name="Test Model", fields=["English", "Chinese"], templates=["Card 1"], sort_field_idx=0)

    # Test pronunciation/script mismatch
    sentence_bad_pronunciation = Sentence(
        text="Hello",
        translation="你好",
        pronunciation="Nǐ hǎo",
        audio=None,
        source_lang="en",
        target_lang="zh",
        pronunciation_script=None,  # Missing script but has pronunciation
    )

    with pytest.raises(SentenceError):
        add_sentence(
            sentence=sentence_bad_pronunciation,
            deck=deck,
            model=model,
            anki_client=MagicMock(),
        )

    # Test invalid model
    model_no_fields = Model(id=3, name="Empty Model", fields=[], templates=["Card 1"], sort_field_idx=0)
    valid_sentence = create_sentence(
        text="Hello",
        translation="你好",
    )

    with pytest.raises(ModelError):
        add_sentence(
            sentence=valid_sentence,
            deck=deck,
            model=model_no_fields,
            anki_client=MagicMock(),
        )

    # Test unknown language code
    sentence_unknown_lang = Sentence(
        text="Hello",
        translation="你好",
        source_lang="xyz",  # Invalid language code
        target_lang="zh",
    )

    with pytest.raises(InvalidArgumentError) as excinfo:
        add_sentence(
            sentence=sentence_unknown_lang,
            deck=deck,
            model=model,
            anki_client=MagicMock(),
        )
    assert "xyz" in str(excinfo.value)  # Error message should mention the invalid code


def test_add_sentence_anki_errors() -> None:
    """Test handling of AnkiConnect errors in add_sentence."""
    # Create test objects
    deck = Deck(id=1, name="Test Deck")
    model = Model(id=2, name="Test Model", fields=["English", "Chinese"], templates=["Card 1"], sort_field_idx=0)
    sentence = create_sentence(
        text="Hello",
        translation="你好",
    )

    # Import exception classes
    from add2anki.exceptions import ModelError

    # Create direct exceptions rather than side effects
    deck_error = DeckError("Deck 'Test Deck' not found", deck_name="Test Deck")
    model_error = ModelError("Model 'Test Model' not found", model_name="Test Model")
    field_error = FieldMappingError(
        "Missing required field", model_name="Test Model", missing_fields=["Required Field"]
    )

    # Test deck error case
    mock_anki_client = MagicMock()
    mock_anki_client.add_note.side_effect = deck_error

    with patch("add2anki.cli.console"), pytest.raises(DeckError) as excinfo:
        add_sentence(
            sentence=sentence,
            deck=deck,
            model=model,
            anki_client=mock_anki_client,
        )
    assert "Deck 'Test Deck' not found" in str(excinfo.value)

    # Test model error case
    mock_anki_client = MagicMock()
    mock_anki_client.add_note.side_effect = model_error

    with patch("add2anki.cli.console"), pytest.raises(ModelError) as excinfo:
        add_sentence(
            sentence=sentence,
            deck=deck,
            model=model,
            anki_client=mock_anki_client,
        )
    assert "Model 'Test Model' not found" in str(excinfo.value)

    # Test field error case
    mock_anki_client = MagicMock()
    mock_anki_client.add_note.side_effect = field_error

    with patch("add2anki.cli.console"), pytest.raises(FieldMappingError) as excinfo:
        add_sentence(
            sentence=sentence,
            deck=deck,
            model=model,
            anki_client=mock_anki_client,
        )
    assert "Missing required field" in str(excinfo.value)


def test_add_sentence_dry_run() -> None:
    """Test add_sentence in dry run mode."""
    # Create test objects
    deck = Deck(id=1, name="Test Deck")
    model = Model(id=2, name="Test Model", fields=["English", "Chinese"], templates=["Card 1"], sort_field_idx=0)
    sentence = create_sentence(
        text="Hello",
        translation="你好",
    )

    mock_anki_client = MagicMock()

    # Call in dry run mode
    with patch("add2anki.cli.console") as mock_console:
        result = add_sentence(
            sentence=sentence,
            deck=deck,
            model=model,
            anki_client=mock_anki_client,
            dry_run=True,
        )

    # Verify results
    assert result is None  # No note is returned in dry run mode
    mock_anki_client.add_note.assert_not_called()  # No actual note is added

    # Verify console output was called
    mock_console.print.assert_called()  # Should output dry run info


def test_language_code_mappings() -> None:
    """Test the language code to name mappings."""
    # Verify basic mapping
    assert LANGUAGE_CODE_TO_NAME["en"] == "English"
    assert LANGUAGE_CODE_TO_NAME["zh"] == "Chinese"

    # Check special field names
    assert "Hanzi" in SPECIAL_FIELD_NAMES["zh"]
    assert "Kanji" in SPECIAL_FIELD_NAMES["ja"]
