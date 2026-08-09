"""Tests for the language detection module."""

from unittest.mock import MagicMock, patch

import pytest

from add2anki.language_detection import (
    LanguageCode,
    LanguageState,
    infer_languages,
    process_batch,
    process_sentence,
)


def test_language_validation() -> None:
    """Test Language class validation."""
    # Valid language codes
    assert LanguageCode("en") == "en"
    assert LanguageCode("zh") == "zh"
    assert LanguageCode("ja") == "ja"
    assert LanguageCode("spa") == "spa"  # 3-letter code

    # Invalid language codes
    with pytest.raises(ValueError):
        LanguageCode("INVALID")  # Not lowercase

    with pytest.raises(ValueError):
        LanguageCode("e")  # Too short

    with pytest.raises(ValueError):
        LanguageCode("12345")  # Too long and not alpha


def test_language_state_record_language() -> None:
    """Test LanguageState recording and history."""
    state = LanguageState()

    # Record languages
    state.record_language(LanguageCode("en"))
    state.record_language(LanguageCode("zh"))
    state.record_language(LanguageCode("zh"))
    state.record_language(LanguageCode("en"))
    state.record_language(LanguageCode("zh"))

    # Check language counts
    assert state.language_history is not None  # Ensure language_history is not None for type checking
    assert state.language_history[LanguageCode("en")] == 2
    assert state.language_history[LanguageCode("zh")] == 3

    # Most frequent should be set as detected language
    assert state.detected_language == LanguageCode("zh")

    # Primary languages should include both (as both appear >10% of the time)
    assert state.primary_languages is not None
    assert len(state.primary_languages) == 2
    assert LanguageCode("zh") in state.primary_languages
    assert LanguageCode("en") in state.primary_languages


def test_process_sentence_with_source_lang() -> None:
    """Test processing a sentence with explicit source language."""
    mock_translation = MagicMock()
    mock_translation.hanzi = "你好"
    mock_translation.pinyin = "ni3 hao3"
    mock_translation.english = "Hello"

    mock_translation_service = MagicMock()
    mock_translation_service.translate.return_value = mock_translation

    with patch("contextual_langdetect.contextual_detect") as mock_detect:
        mock_detect.return_value = ["zh"]  # Returns the language detection result
        process_sentence(
            "你好",
            target_lang=LanguageCode("en"),
            translation_service=mock_translation_service,
            source_lang=LanguageCode("zh"),
        )
        mock_translation_service.translate.assert_called_once_with("你好", style="conversational")


def test_process_sentence_with_empty_text() -> None:
    """Test processing an empty sentence."""
    mock_translation_service = MagicMock()

    # Process should skip empty text without error
    process_sentence(
        "",
        target_lang=LanguageCode("en"),
        translation_service=mock_translation_service,
    )

    # No translation should happen for empty text
    mock_translation_service.translate.assert_not_called()


def test_process_sentence_with_state() -> None:
    """Test processing a sentence with REPL state."""
    mock_translation = MagicMock()
    mock_translation.hanzi = "你好"
    mock_translation.pinyin = "ni3 hao3"
    mock_translation.english = "Hello"

    mock_translation_service = MagicMock()
    mock_translation_service.translate.return_value = mock_translation

    with patch("contextual_langdetect.contextual_detect") as mock_detect:
        # Return language detection results
        mock_detect.return_value = ["zh"]

        # Create a state with previous context
        state = LanguageState()
        state.record_language(LanguageCode("zh"))
        state.record_language(LanguageCode("zh"))

        # Ensure primary_languages is set
        state.primary_languages = [LanguageCode("zh")]

        # Process should succeed using state context
        process_sentence(
            "你好",
            target_lang=LanguageCode("en"),
            translation_service=mock_translation_service,
            state=state,
        )
        mock_translation_service.translate.assert_called_once_with("你好", style="conversational")


def test_process_batch() -> None:
    """Test batch processing with contextual detection."""
    mock_translation = MagicMock()
    mock_translation.hanzi = "你好"
    mock_translation.pinyin = "ni3 hao3"

    mock_translation_service = MagicMock()
    mock_translation_service.translate.return_value = mock_translation

    # Mix of Chinese and English sentences
    sentences = ["你好", "很好", "Hello", "Good day"]

    with patch("contextual_langdetect.contextual_detect") as mock_detect:
        # Mock the contextual detection
        mock_detect.return_value = ["zh", "zh", "en", "en"]

        # Process batch - target language is English
        process_batch(
            sentences,
            target_lang=LanguageCode("en"),
            translation_service=mock_translation_service,
        )

        # Only Chinese sentences should be translated to English
        assert mock_translation_service.translate.call_count == 2
        mock_translation_service.translate.assert_any_call("你好", style="conversational")
        mock_translation_service.translate.assert_any_call("很好", style="conversational")


def test_process_batch_with_source_lang() -> None:
    """Test processing a batch with explicit source language."""
    mock_translation = MagicMock()
    mock_translation.hanzi = "你好"
    mock_translation.pinyin = "ni3 hao3"
    mock_translation.english = "Hello"

    mock_translation_service = MagicMock()
    mock_translation_service.translate.return_value = mock_translation

    sentences = ["Hello", "Good morning", "Hi there"]

    with patch("contextual_langdetect.contextual_detect") as mock_detect:
        # Mock source language verification
        mock_detect.return_value = ["en", "en", "en"]

        process_batch(
            sentences,
            target_lang=LanguageCode("zh"),
            translation_service=mock_translation_service,
            source_lang=LanguageCode("en"),
        )

        # All sentences should be translated
        assert mock_translation_service.translate.call_count == 3
        for sentence in sentences:
            mock_translation_service.translate.assert_any_call(sentence, style="conversational")


def test_process_batch_with_empty_text() -> None:
    """Test batch processing with empty text."""
    mock_translation_service = MagicMock()

    # Empty input should be handled gracefully
    process_batch(
        ["", "   ", "\n"],
        target_lang=LanguageCode("en"),
        translation_service=mock_translation_service,
    )

    # No translation calls should happen
    mock_translation_service.translate.assert_not_called()


def test_process_batch_with_valid_detection() -> None:
    """Test batch processing with valid language detection."""
    mock_translation_service = MagicMock()

    with patch("contextual_langdetect.contextual_detect") as mock_detect:
        # Return English for all detections
        mock_detect.return_value = ["en", "en", "en"]

        # Process batch with various texts
        process_batch(
            ["Text1", "Hello", "Text3"],
            target_lang=LanguageCode("zh"),
            translation_service=mock_translation_service,
        )

        # All texts should be processed since they all have valid language detections
        assert mock_translation_service.translate.call_count == 3


def test_process_batch_with_target_language() -> None:
    """Test batch processing with texts already in target language."""
    mock_translation_service = MagicMock()

    with patch("contextual_langdetect.contextual_detect") as mock_detect:
        # Return target language for second sentence
        mock_detect.return_value = ["en", "zh", "en"]

        # Process batch with target language as Chinese
        process_batch(
            ["Hello1", "你好", "Hello2"],
            target_lang=LanguageCode("zh"),
            translation_service=mock_translation_service,
        )

        # Second sentence should be skipped as it's already in target language
        assert mock_translation_service.translate.call_count == 2
        mock_translation_service.translate.assert_any_call("Hello1", style="conversational")
        mock_translation_service.translate.assert_any_call("Hello2", style="conversational")


def test_language_code_from_string() -> None:
    """Test LanguageCode.from_string method."""
    # Test with valid language codes
    assert LanguageCode.from_string("en") == "en"
    assert LanguageCode.from_string("zh") == "zh"
    assert LanguageCode.from_string("ja") == "ja"

    # Test with valid language names
    assert LanguageCode.from_string("english") == "en"
    assert LanguageCode.from_string("Chinese") == "zh"  # Case insensitive
    assert LanguageCode.from_string("japanese") == "ja"

    # Test with language codes that are also names
    assert LanguageCode.from_string("en") == "en"  # Works with direct code

    # Test fallback behavior
    with pytest.raises(ValueError):
        LanguageCode.from_string("nonexistent_language")


def test_infer_languages_from_one_sentence() -> None:
    with patch("add2anki.language_detection.contextual_detect", return_value=["zh"]):
        assert infer_languages(None, None, ["你好世界"]) == (LanguageCode("zh"), LanguageCode("en"))


def test_infer_languages_preserves_source_override() -> None:
    assert infer_languages(LanguageCode("en"), None, ["Hello world"]) == (
        LanguageCode("en"),
        LanguageCode("zh"),
    )
