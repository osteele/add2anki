"""Tests for the SRT functionality."""

from unittest.mock import MagicMock, patch

from add2anki.cli import process_srt_file
from add2anki.srt import SrtEntry, filter_srt_entries, is_mandarin, parse_srt_file


def test_process_srt_file_style_type():
    """Test that process_srt_file correctly uses style_type parameter."""
    # Mock the SRT file content
    srt_content = [SrtEntry(index=1, start_time="00:00:01,000", end_time="00:00:05,000", text="你好")]

    # Setup mocks
    mock_anki_client = MagicMock()
    mock_anki_client.add_note.return_value = 12345
    mock_anki_client.get_field_names.return_value = ["Hanzi", "Pinyin", "English", "Sound"]

    mock_audio_service = MagicMock()
    mock_audio_service.generate_audio_file.return_value = "/tmp/audio.mp3"

    # Mock the config
    mock_config = MagicMock()
    mock_config.note_type = "Chinese Basic"

    # Mock for OpenAI response
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message = MagicMock()
    mock_response.choices[0].message.content = '{"hanzi": "你好", "pinyin": "nǐ hǎo", "english": "Hello"}'

    # Mock the OpenAI client
    mock_openai_client = MagicMock()
    mock_openai_client.chat.completions.create.return_value = mock_response

    # Mock the TranslationService
    mock_translation_service = MagicMock()
    mock_translation_service.client = mock_openai_client
    mock_translation_service.model = "gpt-4"

    with (
        patch("add2anki.cli.TranslationService", return_value=mock_translation_service),
        patch("add2anki.cli.load_config", return_value=mock_config),
        patch("add2anki.cli.save_config"),
        patch("add2anki.cli.parse_srt_file", return_value=srt_content),
        patch("add2anki.cli.filter_srt_entries", return_value=srt_content),
        patch("add2anki.cli.is_mandarin", return_value=True),
        patch("add2anki.cli.find_suitable_note_types", return_value=[("Chinese Basic", {})]),
    ):
        # Test with "formal" style
        process_srt_file(
            file_path="test.srt",
            deck_name="Test Deck",
            anki_client=mock_anki_client,
            audio_service=mock_audio_service,
            style="formal",
            note_type="Chinese Basic",
            dry_run=True,  # Use dry run for easier testing
            verbose=False,
            debug=False,
            tags=None,
        )

        # Verify the style parameter was passed correctly to the OpenAI API
        # Specifically check the system prompt since style is used there
        mock_openai_client.chat.completions.create.assert_called_once()
        call_args = mock_openai_client.chat.completions.create.call_args[1]
        system_message = call_args["messages"][0]["content"]

        # The message should contain the formal style instruction
        assert "formal" in system_message.lower() or 'style="formal"' in system_message.lower()

        # Reset the mock for the next test
        mock_openai_client.chat.completions.create.reset_mock()

        # Test with "conversational" style
        process_srt_file(
            file_path="test.srt",
            deck_name="Test Deck",
            anki_client=mock_anki_client,
            audio_service=mock_audio_service,
            style="conversational",
            note_type="Chinese Basic",
            dry_run=True,
            verbose=False,
            debug=False,
            tags=None,
        )

        # Verify style parameter was passed correctly
        mock_openai_client.chat.completions.create.assert_called_once()
        call_args = mock_openai_client.chat.completions.create.call_args[1]
        system_message = call_args["messages"][0]["content"]

        # The message should contain the conversational style instruction
        assert "conversational" in system_message.lower() or 'style="conversational"' in system_message.lower()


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
