"""Tests for the audio module."""

import os
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from add2anki.audio import (
    AUDIO_CACHE_MAX_AGE_SECONDS,
    ElevenLabsAudioService,
    GoogleTranslateAudioService,
    _audio_cache_path,
    _prune_audio_cache,
    create_audio_service,
)
from add2anki.exceptions import AudioGenerationError, ConfigurationError


def test_elevenlabs_audio_service_init_no_api_key() -> None:
    """Test that ElevenLabsAudioService raises an error when no API key is provided."""
    with patch.dict(os.environ, {}, clear=True), pytest.raises(ConfigurationError):
        ElevenLabsAudioService()


def test_elevenlabs_audio_service_init_with_api_key() -> None:
    """Test that ElevenLabsAudioService can be initialized with an API key."""
    with patch.dict(os.environ, {}, clear=True), patch("elevenlabs.client.ElevenLabs") as mock_eleven_labs:
        service = ElevenLabsAudioService(eleven_labs_api_key="test_key")
        assert service.eleven_labs_api_key == "test_key"
        mock_eleven_labs.assert_called_once_with(api_key="test_key", timeout=15.0)


def test_elevenlabs_audio_service_init_from_env() -> None:
    """Test that ElevenLabsAudioService can get the API key from the environment."""
    with (
        patch.dict(os.environ, {"ELEVENLABS_API_KEY": "env_key"}, clear=True),
        patch("elevenlabs.client.ElevenLabs") as mock_eleven_labs,
    ):
        service = ElevenLabsAudioService()
        assert service.eleven_labs_api_key == "env_key"
        mock_eleven_labs.assert_called_once_with(api_key="env_key", timeout=15.0)


def test_get_mandarin_chinese_voice_success() -> None:
    """Test getting a Chinese voice successfully."""
    mock_voice = MagicMock()
    mock_voice.labels.languages = ["chinese"]
    mock_voice.voice_id = "voice_id_123"

    mock_response = MagicMock()
    mock_response.voices = [mock_voice]

    mock_client = MagicMock()
    mock_client.voices.get_all.return_value = mock_response

    with patch("add2anki.audio.ElevenLabs", return_value=mock_client):
        service = ElevenLabsAudioService(eleven_labs_api_key="test_key")
        # Mock the eleven_labs_client to avoid actual API calls
        service.eleven_labs_client = mock_client
        voice_id = service.get_mandarin_chinese_voice()
        assert voice_id == "voice_id_123"


def test_get_mandarin_chinese_voice_fallback_to_multilingual() -> None:
    """Test fallback to multilingual voice when no Chinese voice is found."""
    mock_voice = MagicMock()
    mock_voice.labels.languages = ["english"]
    mock_voice.labels.descriptions = ["multilingual"]
    mock_voice.voice_id = "voice_id_123"

    mock_response = MagicMock()
    mock_response.voices = [mock_voice]

    mock_client = MagicMock()
    mock_client.voices.get_all.return_value = mock_response

    with patch("add2anki.audio.ElevenLabs", return_value=mock_client):
        service = ElevenLabsAudioService(eleven_labs_api_key="test_key")
        # Mock the eleven_labs_client to avoid actual API calls
        service.eleven_labs_client = mock_client
        voice_id = service.get_mandarin_chinese_voice()
        assert voice_id == "voice_id_123"


def test_get_mandarin_chinese_voice_fallback_to_any() -> None:
    """Test fallback to any voice when no suitable voice is found."""
    mock_voice = MagicMock()
    mock_voice.labels.languages = ["english"]
    mock_voice.labels.descriptions = ["natural"]
    mock_voice.voice_id = "voice_id_123"

    mock_response = MagicMock()
    mock_response.voices = [mock_voice]

    mock_client = MagicMock()
    mock_client.voices.get_all.return_value = mock_response

    with patch("add2anki.audio.ElevenLabs", return_value=mock_client):
        service = ElevenLabsAudioService(eleven_labs_api_key="test_key")
        # Mock the eleven_labs_client to avoid actual API calls
        service.eleven_labs_client = mock_client
        voice_id = service.get_mandarin_chinese_voice()
        assert voice_id == "voice_id_123"


def test_elevenlabs_generate_audio_file_success(tmp_path: Path) -> None:
    """Test successful audio generation with ElevenLabs."""
    mock_audio_data = b"audio_data"
    mock_client = MagicMock()
    mock_client.text_to_speech.convert.return_value = mock_audio_data

    with (
        patch("add2anki.audio.ElevenLabs", return_value=mock_client),
        patch("tempfile.gettempdir", return_value=str(tmp_path)),
    ):
        service = ElevenLabsAudioService(eleven_labs_api_key="test_key")
        # Directly mock both required attributes
        service.eleven_labs_client = mock_client
        # Skip the get_mandarin_chinese_voice call
        with patch.object(
            ElevenLabsAudioService,
            "get_mandarin_chinese_voice",
            return_value="voice_id_123",
        ):
            audio_path = service.generate_audio_file("你好")

            assert isinstance(audio_path, str)
            assert audio_path.endswith(".mp3")
            assert Path(audio_path).read_bytes() == mock_audio_data
            mock_client.text_to_speech.convert.assert_called_once()


def test_elevenlabs_generate_audio_file_error() -> None:
    """Test audio generation when an error occurs with ElevenLabs."""
    service = ElevenLabsAudioService(eleven_labs_api_key="test_key")
    # Mock to avoid actual API calls
    with (
        patch.object(
            ElevenLabsAudioService,
            "get_mandarin_chinese_voice",
            side_effect=AudioGenerationError("Test error"),
        ),
        pytest.raises(AudioGenerationError, match="Audio generation failed"),
    ):
        service.generate_audio_file("你好")


def test_create_audio_service() -> None:
    """Test the create_audio_service factory function."""
    # Test with google-translate provider
    with patch("add2anki.audio.GoogleTranslateAudioService") as mock_google_translate:
        create_audio_service("google-translate")
        mock_google_translate.assert_called_once()

    # Test with elevenlabs provider
    with patch("add2anki.audio.ElevenLabsAudioService") as mock_elevenlabs:
        create_audio_service("elevenlabs")
        mock_elevenlabs.assert_called_once()

    # Test with invalid provider
    with pytest.raises(ConfigurationError):
        create_audio_service("invalid-provider")


def test_google_translate_timeout(tmp_path: Path) -> None:
    """Test that Google Translate requests are bounded by the configured timeout."""
    with (
        patch("tempfile.gettempdir", return_value=str(tmp_path)),
        patch("urllib.request.urlopen", side_effect=TimeoutError("slow response")) as mock_urlopen,
        pytest.raises(AudioGenerationError, match="request failed"),
    ):
        GoogleTranslateAudioService(timeout=2.5).generate_audio_file("你好")

    assert mock_urlopen.call_args.kwargs["timeout"] == 2.5


def test_audio_cache_keys_include_provider_and_variant(tmp_path: Path) -> None:
    """Test that cache entries cannot collide across providers or voice settings."""
    with patch("tempfile.gettempdir", return_value=str(tmp_path)):
        google_path = _audio_cache_path("google", "你好", "zh-CN")
        eleven_path = _audio_cache_path("elevenlabs", "你好", "voice-1")
        other_voice_path = _audio_cache_path("elevenlabs", "你好", "voice-2")

    assert len({google_path, eleven_path, other_voice_path}) == 3


def test_audio_cache_prunes_only_old_regular_files(tmp_path: Path) -> None:
    """Test cache pruning without following symbolic links."""
    old_audio = tmp_path / "old.mp3"
    fresh_audio = tmp_path / "fresh.mp3"
    linked_audio = tmp_path / "linked.mp3"
    outside_audio = tmp_path / "outside.mp3"
    old_audio.write_bytes(b"old")
    fresh_audio.write_bytes(b"fresh")
    outside_audio.write_bytes(b"outside")
    linked_audio.symlink_to(outside_audio)
    old_timestamp = time.time() - AUDIO_CACHE_MAX_AGE_SECONDS - 1
    os.utime(old_audio, (old_timestamp, old_timestamp))

    _prune_audio_cache(tmp_path)

    assert not old_audio.exists()
    assert fresh_audio.exists()
    assert linked_audio.is_symlink()
    assert outside_audio.exists()
