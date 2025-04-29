"""Tests for the tabular_data module."""

from unittest.mock import MagicMock, mock_open, patch

import pytest

from add2anki.anki_client import Deck, Model, Note
from add2anki.cli import Sentence
from add2anki.exceptions import AudioGenerationError, CSVColumnMappingError
from add2anki.tabular_data import (
    find_audio_columns,
    is_chinese_learning_table,
    process_tabular_file,
    verify_audio_files,
)


def test_is_chinese_learning_table() -> None:
    """Test the is_chinese_learning_table function."""
    assert is_chinese_learning_table(["Chinese", "English", "Notes"]) is True
    assert is_chinese_learning_table(["Mandarin", "Translation"]) is True
    assert is_chinese_learning_table(["Word", "Hanzi", "Meaning"]) is True
    assert is_chinese_learning_table(["ID", "chinese_word", "english_meaning"]) is True

    # Negative cases
    assert is_chinese_learning_table(["French", "English", "Notes"]) is False
    assert is_chinese_learning_table(["Word", "Translation", "Notes"]) is False
    assert is_chinese_learning_table(["ID", "Term", "Definition"]) is False


def test_find_audio_columns() -> None:
    """Test find_audio_columns function."""
    # Test with audio-related headers
    headers = ["Word", "Translation", "Audio File", "Sound Path", "MP3"]
    audio_columns = find_audio_columns(headers)
    assert "Audio File" in audio_columns
    assert "Sound Path" in audio_columns
    assert "MP3" in audio_columns
    assert len(audio_columns) == 3

    # Test with no audio-related headers
    headers = ["Word", "Translation", "Notes"]
    audio_columns = find_audio_columns(headers)
    assert len(audio_columns) == 0


def test_verify_audio_files() -> None:
    """Test verify_audio_files function."""
    file_path = "/path/to/csv"

    # Mock os.path.exists to control which files exist
    with patch("pathlib.Path.exists") as mock_exists:
        # Set up the mock to make all files exist
        mock_exists.return_value = True

        # Test with existing files
        rows = [
            {"Audio": "[sound:exists1.mp3]"},
            {"Audio": "[sound:exists2.mp3]"},
        ]
        missing_files = verify_audio_files(file_path, rows, ["Audio"])
        assert len(missing_files) == 0

        # Reset mock for missing files test
        mock_exists.reset_mock()
        # Set up the mock to make all files missing
        mock_exists.return_value = False

        # Test with missing files
        rows = [
            {"Audio": "[sound:missing1.mp3]"},
            {"Audio": "[sound:missing2.mp3]"},
        ]
        missing_files = verify_audio_files(file_path, rows, ["Audio"])
        assert len(missing_files) == 2


def test_process_tabular_file_unsupported_extension() -> None:
    """Test process_tabular_file with unsupported file extension."""
    # Create mock settings
    mock_settings = MagicMock()

    # Test with unsupported file extension
    with pytest.raises(CSVColumnMappingError) as excinfo:
        process_tabular_file("/path/to/file.txt", mock_settings)

    assert "Unsupported file extension" in str(excinfo.value)
    assert excinfo.value.csv_file == "/path/to/file.txt"


def test_process_tabular_file_file_not_found() -> None:
    """Test process_tabular_file with file not found."""
    # Create mock settings
    mock_settings = MagicMock()

    # Mock open to raise FileNotFoundError
    with (
        patch("builtins.open", side_effect=FileNotFoundError("File not found")),
        patch("add2anki.tabular_data.console"),
    ):
        with pytest.raises(CSVColumnMappingError) as excinfo:
            process_tabular_file("/path/to/file.csv", mock_settings)

        assert "Error reading CSV/TSV file" in str(excinfo.value)
        assert excinfo.value.csv_file == "/path/to/file.csv"


def test_process_tabular_file_missing_audio() -> None:
    """Test process_tabular_file with missing audio files."""
    # Create mock settings
    mock_settings = MagicMock()
    mock_settings.source_lang = "en"  # Provide required source_lang
    mock_settings.target_lang = "zh"
    mock_settings.anki_client = MagicMock()
    mock_settings.audio_service = None

    # Mock model
    mock_model = Model(
        id=1, name="Test Model", fields=["Word", "Translation", "Audio"], templates=["Card 1"], sort_field_idx=0
    )

    # Mock CSV data
    headers = ["Word", "Translation", "Audio"]
    rows = [{"Word": "Hello", "Translation": "你好", "Audio": "[sound:missing.mp3]"}]

    # Mock file operations and CSV reading
    with (
        patch("builtins.open", mock_open()),  # Still need to mock open
        patch("csv.DictReader") as mock_dict_reader,
        patch("csv.Sniffer"),  # Mock Sniffer as it's still called
        patch("add2anki.tabular_data.console"),
        patch("pathlib.Path.exists", return_value=False),  # Mock pathlib.Path.exists for audio check
        patch("add2anki.tabular_data.select_note_type", return_value=mock_model),
        patch("add2anki.tabular_data.get_required_field", return_value="Word"),
        patch("add2anki.tabular_data.check_note_type_compatibility", return_value=(True, None)),
        # Ensure map_csv_headers returns a valid mapping so we get past that check
        patch(
            "add2anki.tabular_data.map_csv_headers_to_anki_fields",
            return_value={"Word": "Word", "Translation": "Translation", "Audio": "Audio"},
        ),
    ):
        # Configure the mock DictReader
        mock_dict_reader.return_value.fieldnames = headers
        mock_dict_reader.return_value.__iter__.return_value = iter(rows)

        with pytest.raises(AudioGenerationError) as excinfo:
            process_tabular_file("/path/to/file.csv", mock_settings)

        assert "missing audio files" in str(excinfo.value).lower()


def test_sentence_integration_with_tabular_data() -> None:
    """Test integration of Sentence class with tabular data processing."""
    # This test verifies that the Sentence class is properly used
    # in tabular data processing

    # Create mock objects and data
    mock_anki_client = MagicMock()
    mock_note = MagicMock(spec=Note)
    mock_note.id = 12345
    mock_anki_client.add_note.return_value = mock_note
    mock_anki_client.get_decks.return_value = [Deck(id=1, name="Test Deck")]

    mock_model = Model(id=2, name="Basic", fields=["English", "Chinese"], templates=["Card 1"], sort_field_idx=0)
    mock_anki_client.get_model_by_name.return_value = mock_model
    mock_anki_client.get_field_names.return_value = ["English", "Chinese"]

    # Mock CSV data
    headers = ["English", "Chinese"]
    rows = [{"English": "Hello", "Chinese": "你好"}]

    # Define a mock function for find_matching_field
    def mock_find_matching_field(field: str, role: str) -> bool:
        if role == "english" and field == "English":
            return True
        return bool(role == "hanzi" and field == "Chinese")

    # Use patch to mock the necessary functions
    with (
        patch("builtins.open", mock_open()),  # Still need to mock open
        patch("csv.DictReader") as mock_dict_reader,
        patch("csv.Sniffer"),  # Mock Sniffer as it's still called
        patch("add2anki.tabular_data.console"),
        patch("add2anki.tabular_data.add_sentence") as mock_add_sentence,
        patch("add2anki.tabular_data.create_sentence") as mock_create_sentence,
        patch("add2anki.tabular_data.select_note_type", return_value=mock_model),
        patch("add2anki.tabular_data.get_required_field", return_value="English"),
        patch("add2anki.tabular_data.check_note_type_compatibility", return_value=(True, None)),
        patch(
            "add2anki.tabular_data.map_csv_headers_to_anki_fields",
            return_value={"English": "English", "Chinese": "Chinese"},
        ),
        patch("pathlib.Path.exists", return_value=True),  # Assume audio files exist if checked
        # Patch find_matching_field using the defined mock function
        patch("add2anki.config.find_matching_field", side_effect=mock_find_matching_field),
    ):
        # Configure the mock DictReader
        mock_dict_reader.return_value.fieldnames = headers
        mock_dict_reader.return_value.__iter__.return_value = iter(rows)

        # Configure the create_sentence mock
        mock_sentence = MagicMock(spec=Sentence)
        mock_create_sentence.return_value = mock_sentence

        # Create mock settings
        mock_settings = MagicMock()
        mock_settings.anki_client = mock_anki_client
        mock_settings.deck_name = "Test Deck"
        mock_settings.source_lang = "en"
        mock_settings.target_lang = "zh"
        mock_settings.audio_service = None
        mock_settings.dry_run = False

        # Process the CSV file
        process_tabular_file("/path/to/file.csv", mock_settings)

        # Verify that create_sentence was called correctly
        mock_create_sentence.assert_called_once()
        _call_args, call_kwargs = mock_create_sentence.call_args  # Use kwargs
        assert call_kwargs["text"] == "Hello"  # Access via keyword
        assert call_kwargs["translation"] == "你好"  # Access via keyword
        assert call_kwargs["source_lang"] == "en"  # Access via keyword
        assert call_kwargs["target_lang"] == "zh"  # Access via keyword

        # Verify that add_sentence was called with the right parameters
        mock_add_sentence.assert_called_once()
