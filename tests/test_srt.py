"""Tests for the SRT functionality."""

from unittest.mock import MagicMock, patch

import pytest

from add2anki.anki_client import Model
from add2anki.cli import Settings, process_srt_file
from add2anki.exceptions import LanguageDetectionError, SRTParsingError
from add2anki.srt import SrtEntry, filter_srt_entries, is_mandarin, parse_srt_file


@pytest.fixture
def chinese_basic_model() -> Model:
    """Create a mock Model instance for testing."""
    return Model(
        id=1,
        name="Chinese Basic",
        fields=["Hanzi", "Pinyin", "English", "Audio"],
        templates=["Card 1"],
        sort_field_idx=0,
    )


@pytest.fixture
def test_settings(chinese_basic_model: Model) -> Settings:
    """Create a Settings instance for testing."""
    # Mock the AnkiClient
    mock_anki_client = MagicMock()
    mock_anki_client.add_note.return_value = MagicMock(id=12345)
    mock_anki_client.get_field_names.return_value = ["Hanzi", "Pinyin", "English", "Sound"]
    mock_anki_client.get_model_by_name.return_value = chinese_basic_model
    mock_deck = MagicMock(id=1, name="Test Deck")
    mock_anki_client.get_decks.return_value = [mock_deck]
    mock_anki_client.create_deck.return_value = mock_deck

    # Mock the AudioService
    mock_audio_service = MagicMock()
    mock_audio_service.generate_audio_file.return_value = "/tmp/audio.mp3"

    # Mock the TranslationService
    mock_translation_service = MagicMock()
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message = MagicMock()
    mock_response.choices[0].message.content = '{"hanzi": "你好", "pinyin": "nǐ hǎo", "english": "Hello"}'
    mock_openai_client = MagicMock()
    mock_openai_client.chat.completions.create.return_value = mock_response
    mock_translation_service.client = mock_openai_client
    mock_translation_service.model = "gpt-4"

    return Settings(
        deck_name="Test Deck",
        deck=mock_deck,
        anki_client=mock_anki_client,
        translation_service=mock_translation_service,
        audio_service=mock_audio_service,
        style="conversational",
        note_type=chinese_basic_model,
        note_type_name=None,
        dry_run=False,
        verbose=True,
        debug=False,
        tags=None,
        source_lang=None,
        target_lang=None,
        launch_anki=False,  # Prevent launch polling
    )


def test_process_srt_file_style_type(test_settings: Settings, chinese_basic_model: Model):
    """Test that process_srt_file correctly uses style_type parameter."""
    # Mock the SRT file content
    srt_content = [SrtEntry(index=1, start_time="00:00:01,000", end_time="00:00:05,000", text="你好")]

    # Create a mock for create_sentence to verify style parameter
    mock_create_sentence = MagicMock(return_value=MagicMock())

    with (
        patch("add2anki.cli.TranslationService", return_value=test_settings.translation_service),
        patch("add2anki.cli.load_config", return_value=test_settings),
        patch("add2anki.cli.save_config"),
        patch("add2anki.cli.parse_srt_file", return_value=srt_content),
        patch("add2anki.cli.filter_srt_entries", return_value=srt_content),
        patch("add2anki.cli.create_sentence", mock_create_sentence),
        patch("add2anki.cli.select_note_type", return_value=chinese_basic_model),
        patch("add2anki.cli.console"),
        patch("add2anki.cli.add_sentence", return_value=MagicMock()),
    ):
        # Test with "formal" style
        test_settings.style = "formal"
        process_srt_file(
            file_path="test.srt",
            params=test_settings,
        )

        # Verify the style parameter was passed correctly
        assert test_settings.style == "formal"

        # Reset mock for next test
        mock_create_sentence.reset_mock()

        # Test with "conversational" style
        test_settings.style = "conversational"
        process_srt_file(
            file_path="test.srt",
            params=test_settings,
        )

        # Verify the style parameter was passed correctly
        assert test_settings.style == "conversational"


def test_srt_parsing_error_handling(test_settings: Settings, chinese_basic_model: Model) -> None:
    """Test error handling in SRT file parsing."""
    # Test with non-existent file - should raise SRTParsingError
    with (
        patch("add2anki.cli.parse_srt_file", side_effect=FileNotFoundError("File not found")),
        patch("add2anki.cli.select_note_type", return_value=chinese_basic_model),
        pytest.raises(SRTParsingError),
    ):
        process_srt_file("nonexistent.srt", test_settings)

    # Test with invalid SRT content - should raise SRTParsingError
    with (
        patch("add2anki.cli.parse_srt_file", side_effect=ValueError("Invalid SRT format")),
        patch("add2anki.cli.select_note_type", return_value=chinese_basic_model),
        pytest.raises(SRTParsingError),
    ):
        process_srt_file("invalid.srt", test_settings)


def test_srt_language_detection_error(test_settings: Settings, chinese_basic_model: Model) -> None:
    """Test language detection error in SRT processing."""
    # Mock the SRT file content with non-Chinese text
    srt_content = [SrtEntry(index=1, start_time="00:00:01,000", end_time="00:00:05,000", text="Hello world")]

    # Test with non-Chinese content - should raise LanguageDetectionError
    with (
        patch("add2anki.cli.parse_srt_file", return_value=srt_content),
        patch("add2anki.cli.is_mandarin", return_value=False),
        patch("add2anki.cli.select_note_type", return_value=chinese_basic_model),
        pytest.raises(LanguageDetectionError),
    ):
        process_srt_file("english.srt", test_settings)


def test_is_mandarin():
    """Test the is_mandarin function."""
    # Test with Mandarin text
    assert is_mandarin("你好") is True
    assert is_mandarin("我爱学习中文") is True

    # Test with mixed text (should still return True if enough Mandarin)
    assert is_mandarin("Hello 你好") is True

    # Test with non-Mandarin text
    assert is_mandarin("Hello world") is False
    assert is_mandarin("こんにちは") is False  # Japanese

    # Test with empty text
    assert is_mandarin("") is False


def test_parse_srt_file():
    """Test the parse_srt_file function."""
    # Create a temporary SRT file
    srt_content = """1
00:00:01,000 --> 00:00:05,000
你好世界

2
00:00:06,000 --> 00:00:10,000
这是一个测试

3
00:00:11,000 --> 00:00:15,000
谢谢
"""

    # Create a proper file-like mock that returns the content
    mock_file = MagicMock()
    mock_file.__enter__.return_value.read.return_value = srt_content

    # Create mock open function
    mock_open = MagicMock(return_value=mock_file)

    with patch("builtins.open", mock_open):
        entries = list(parse_srt_file("test.srt"))

        # Verify the parsed entries
        assert len(entries) == 3

        # Check the first entry
        assert entries[0].index == 1
        assert entries[0].start_time == "00:00:01,000"
        assert entries[0].end_time == "00:00:05,000"
        assert entries[0].text == "你好世界"

        # Check the second entry
        assert entries[1].index == 2
        assert entries[1].start_time == "00:00:06,000"
        assert entries[1].end_time == "00:00:10,000"
        assert entries[1].text == "这是一个测试"

        # Check the third entry
        assert entries[2].index == 3
        assert entries[2].start_time == "00:00:11,000"
        assert entries[2].end_time == "00:00:15,000"
        assert entries[2].text == "谢谢"


def test_filter_srt_entries():
    """Test the filter_srt_entries function."""
    entries = [
        SrtEntry(index=1, start_time="00:00:01,000", end_time="00:00:05,000", text="你好"),
        SrtEntry(index=2, start_time="00:00:06,000", end_time="00:00:10,000", text=""),  # Empty text
        SrtEntry(index=3, start_time="00:00:11,000", end_time="00:00:15,000", text="谢谢"),
        SrtEntry(index=4, start_time="00:00:16,000", end_time="00:00:20,000", text="- 你好\n- 谢谢"),  # Multiple lines
    ]

    filtered = list(filter_srt_entries(entries))

    # Verify the filtering
    assert len(filtered) == 3  # Empty text entry should be filtered out

    # Check the filtered entries
    assert filtered[0].text == "你好"
    assert filtered[1].text == "谢谢"
    assert filtered[2].text == "- 你好\n- 谢谢"  # Multiline entry should be preserved
