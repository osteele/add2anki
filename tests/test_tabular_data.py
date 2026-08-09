"""Tests for the tabular_data module."""

from pathlib import Path
from unittest.mock import MagicMock, mock_open, patch

import pytest

from add2anki.anki_client import Deck, Model, Note
from add2anki.exceptions import AudioGenerationError, CSVColumnMappingError, FieldMappingError
from add2anki.tabular_data import (
    find_audio_columns,
    process_tabular_file,
    verify_audio_files,
)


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
    ):
        # Configure the mock DictReader
        mock_dict_reader.return_value.fieldnames = headers
        mock_dict_reader.return_value.__iter__.return_value = iter(rows)

        with pytest.raises(AudioGenerationError) as excinfo:
            process_tabular_file("/path/to/file.csv", mock_settings)

        assert "missing audio files" in str(excinfo.value).lower()


def test_process_tabular_file_maps_audio_to_anki_field(tmp_path: Path) -> None:
    csv_path = tmp_path / "cards.csv"
    audio_path = tmp_path / "hello.mp3"
    csv_path.write_text("English,Chinese,Audio File,Notes\nHello,你好,hello.mp3,greeting\n", encoding="utf-8")
    audio_path.write_bytes(b"audio")

    model = Model(
        id=1,
        name="Chinese",
        fields=["English", "Chinese", "Sound"],
        templates=["Card 1"],
        sort_field_idx=0,
    )
    anki_client = MagicMock()
    anki_client.get_field_names.return_value = model.fields
    anki_client.get_model_by_name.return_value = model
    settings = MagicMock(
        anki_client=anki_client,
        note_type_name="Chinese",
        deck_name="Test Deck",
        tags=["csv"],
        verbose=False,
        dry_run=False,
    )
    note = MagicMock(spec=Note)
    note.id = 123

    with (
        patch("add2anki.tabular_data.select_note_type", return_value=model),
        patch("add2anki.tabular_data.load_config", return_value=MagicMock()),
        patch("add2anki.tabular_data.save_config"),
        patch("add2anki.tabular_data.add_note_from_fields", return_value=note) as mock_add_note,
    ):
        process_tabular_file(str(csv_path), settings)

    call = mock_add_note.call_args.kwargs
    assert call["audio_config"]["fields"] == ["Sound"]
    assert call["input_fields"]["Audio File"] == ""
    assert "Notes" not in call["field_mapping"]


def test_tabular_dry_run_validates_field_mapping(tmp_path: Path) -> None:
    csv_path = tmp_path / "cards.csv"
    csv_path.write_text("Notes\ngreeting\n", encoding="utf-8")
    model = Model(id=1, name="Basic", fields=["English"], templates=["Card 1"], sort_field_idx=0)
    settings = MagicMock(
        anki_client=MagicMock(),
        note_type_name="Basic",
        deck_name="Test Deck",
        tags=[],
        verbose=False,
        dry_run=True,
    )
    settings.anki_client.get_field_names.return_value = model.fields

    with (
        patch("add2anki.tabular_data.select_note_type", return_value=model),
        patch("add2anki.tabular_data.load_config", return_value=MagicMock()),
        pytest.raises(FieldMappingError, match="Could not map any headers"),
    ):
        process_tabular_file(str(csv_path), settings)


def test_add_note_from_fields() -> None:
    """Test the add_note_from_fields function."""
    # Create mock objects
    mock_anki_client = MagicMock()
    mock_note = MagicMock(spec=Note)
    mock_note.id = 12345
    mock_anki_client.add_note.return_value = mock_note
    mock_anki_client.get_field_names.return_value = ["English", "Chinese"]

    # Create a test model
    test_model = Model(id=1, name="Test Model", fields=["English", "Chinese"], templates=["Card 1"], sort_field_idx=0)

    # Create test fields
    input_fields = {"English Column": "Hello", "Chinese Column": "你好"}

    # Create field mapping result
    field_mapping = {"English Column": "English", "Chinese Column": "Chinese"}

    # Mock find_field_mapping
    with patch("add2anki.tabular_data.find_field_mapping", return_value=field_mapping):
        # Call add_note_from_fields
        from add2anki.tabular_data import add_note_from_fields

        note = add_note_from_fields(
            anki_client=mock_anki_client,
            deck_name="Test Deck",
            model=test_model,
            input_fields=input_fields,
            tags=["test"],
        )

        # Assertions
        assert note == mock_note
        mock_anki_client.add_note.assert_called_once()
        call_args = mock_anki_client.add_note.call_args[1]  # kwargs
        assert call_args["deck_name"] == "Test Deck"
        assert call_args["model_name"] == "Test Model"
        assert call_args["fields"] == {"English": "Hello", "Chinese": "你好"}
        assert call_args["tags"] == ["test"]


def test_tabular_data_processing() -> None:
    """Test processing tabular data without language inference."""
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

    # Use patch to mock the necessary functions
    with (
        patch("builtins.open", mock_open()),  # Still need to mock open
        patch("csv.DictReader") as mock_dict_reader,
        patch("csv.Sniffer"),  # Mock Sniffer as it's still called
        patch("add2anki.tabular_data.console"),
        patch("add2anki.tabular_data.add_note_from_fields", return_value=mock_note) as mock_add_note,
        patch("add2anki.tabular_data.select_note_type", return_value=mock_model),
        patch("add2anki.tabular_data.load_config", return_value=MagicMock()),
        patch("add2anki.tabular_data.save_config"),
        patch("pathlib.Path.exists", return_value=True),  # Assume audio files exist if checked
    ):
        # Configure the mock DictReader
        mock_dict_reader.return_value.fieldnames = headers
        mock_dict_reader.return_value.__iter__.return_value = iter(rows)

        # Create mock settings
        mock_settings = MagicMock()
        mock_settings.anki_client = mock_anki_client
        mock_settings.deck_name = "Test Deck"
        # These should be ignored in the tabular data path:
        mock_settings.source_lang = None
        mock_settings.target_lang = None
        mock_settings.audio_service = None
        mock_settings.dry_run = False

        # Process the CSV file
        process_tabular_file("/path/to/file.csv", mock_settings)

        # Verify add_note_from_fields was called with the right parameters
        mock_add_note.assert_called_once()
        call_args = mock_add_note.call_args[1]  # kwargs
        assert call_args["anki_client"] == mock_anki_client
        assert call_args["deck_name"] == "Test Deck"
        assert call_args["model"] == mock_model
        assert "input_fields" in call_args
        # The input fields from the CSV are passed directly
        # We should check that the row data is passed as input_fields
        assert "input_fields" in call_args
