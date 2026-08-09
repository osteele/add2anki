"""Tests for the CLI module."""

import os
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from add2anki.anki_client import Deck, Model, Note
from add2anki.cli import (
    ProcessingResult,
    ProcessingStatus,
    Sentence,
    Settings,
    add_sentence,
    check_environment,
    classify_positional_args,
    create_sentence,
    main,
    process_batch,
    process_sentence,
    process_text_file,
)
from add2anki.exceptions import AnkiConnectError, SentenceError
from add2anki.language_detection import LanguageCode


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


def test_process_sentence_skips_empty_input() -> None:
    settings = MagicMock()

    result = process_sentence("   ", settings)

    assert result == ProcessingResult("   ", ProcessingStatus.SKIPPED)
    settings.anki_client.assert_not_called()


def test_process_sentence_returns_failure_for_anki_error() -> None:
    settings = MagicMock(debug=False)
    settings.anki_client.get_decks.side_effect = AnkiConnectError("Anki is unavailable")

    with patch("add2anki.cli.console"):
        result = process_sentence("Hello", settings)

    assert result == ProcessingResult("Hello", ProcessingStatus.FAILED, "Anki is unavailable")


def test_process_batch_reports_failures() -> None:
    settings = MagicMock(debug=False, verbose=True)
    results = [
        ProcessingResult("first", ProcessingStatus.SUCCEEDED),
        ProcessingResult("second", ProcessingStatus.SKIPPED),
        ProcessingResult("third", ProcessingStatus.FAILED, "translation failed"),
    ]

    with (
        patch("add2anki.cli.process_sentence", side_effect=results),
        patch("add2anki.cli.console") as mock_console,
        pytest.raises(SentenceError, match="Failed to process 1 of 3 sentences"),
    ):
        process_batch(["first", "second", "third"], settings)

    mock_console.print.assert_any_call(
        "[bold green]1 succeeded[/bold green], [yellow]1 skipped[/yellow], [red]1 failed[/red]"
    )


def test_check_environment_missing_vars() -> None:
    """Test check_environment when environment variables are missing."""
    with patch.dict(os.environ, {}, clear=True):
        status, message = check_environment(audio_provider="elevenlabs")
        assert status is False
        assert "Missing environment variables" in message
        assert "OPENAI_API_KEY" in message
        assert "ELEVENLABS_API_KEY" in message


def test_check_environment_all_vars_present() -> None:
    """Test check_environment when all environment variables are present."""
    with patch.dict(os.environ, {"OPENAI_API_KEY": "test_key", "ELEVENLABS_API_KEY": "test_key"}, clear=True):
        status, message = check_environment(audio_provider="elevenlabs")
        assert status is True
        assert message == "All required environment variables are set"


def test_process_sentence(chinese_basic_model: Model) -> None:
    """Test process_sentence function."""
    # Mock the translation service
    mock_translation = MagicMock()
    mock_translation.hanzi = "你好"
    mock_translation.pinyin = "nǐ hǎo"
    mock_translation.english = "Hello"
    mock_translation.style = "conversational"

    mock_translation_service = MagicMock()
    mock_translation_service.translate.return_value = mock_translation

    # Mock the audio service
    mock_audio_service = MagicMock()
    mock_audio_service.generate_audio_file.return_value = "/tmp/audio.mp3"

    # Mock the Anki client
    mock_anki_client = MagicMock()
    mock_note = Note(
        id=12345,
        model_name="Chinese Basic",
        deck_name="Test Deck",
        fields={"Chinese": "你好", "Pronunciation": "nǐ hǎo", "Translation": "Hello"},
        tags=["add2anki"],
    )
    mock_anki_client.add_note.return_value = mock_note

    # Mock Model creation
    mock_anki_client.get_model_by_name.return_value = chinese_basic_model
    mock_anki_client.get_field_names.return_value = ["Chinese", "Pronunciation", "Translation", "Sound"]

    # Mock the config
    mock_config = MagicMock()
    mock_config.note_type = "Chinese Basic"

    with (
        patch("add2anki.cli.TranslationService", return_value=mock_translation_service),
        patch("add2anki.cli.create_audio_service", return_value=mock_audio_service),
        patch("add2anki.cli.load_config", return_value=mock_config),
        patch("add2anki.cli.save_config"),
        patch(
            "add2anki.cli.find_suitable_note_types",
            return_value=[
                (
                    chinese_basic_model,
                    {
                        "hanzi_field": "Chinese",
                        "pinyin_field": "Pronunciation",
                        "english_field": "Translation",
                    },
                )
            ],
        ),
        patch("add2anki.cli.detect_language") as mock_detect,
        patch("add2anki.cli.add_sentence", return_value=mock_note) as mock_add_sentence,
        patch("add2anki.cli.console"),
    ):
        # Configure the mock to return the expected language
        mock_detect.return_value = LanguageCode("en")

        # Create a Settings object
        params = Settings(
            deck_name="Test Deck",
            deck=None,
            anki_client=mock_anki_client,
            translation_service=mock_translation_service,
            audio_service=mock_audio_service,
            style="conversational",
            note_type=chinese_basic_model,
            note_type_name="Chinese Basic",
            dry_run=False,
            verbose=False,
            debug=False,
            tags=None,
            source_lang=None,
            target_lang=None,
            launch_anki=True,
        )
        process_sentence("Hello", params)

        # Verify add_sentence was called with the correct parameters
        mock_add_sentence.assert_called_once()
        args, _ = mock_add_sentence.call_args

        # Check that a Sentence object was passed
        assert isinstance(args[0], Sentence)
        assert args[0].text == "Hello"  # The input text, not the translation
        assert args[0].pronunciation == "nǐ hǎo"  # pinyin
        assert args[0].translation == "你好"  # hanzi as translation
        # Reset mocks for next test
        mock_add_sentence.reset_mock()
        mock_translation_service.reset_mock()

        # Test 2: Call the function with custom tags
        params = Settings(
            deck_name="Test Deck",
            deck=None,
            anki_client=mock_anki_client,
            translation_service=mock_translation_service,
            audio_service=mock_audio_service,
            style="conversational",
            note_type=chinese_basic_model,
            note_type_name="Custom Note Type",
            dry_run=False,
            verbose=False,
            debug=False,
            tags="custom,tags",
            source_lang=None,
            target_lang=None,
            launch_anki=True,
        )
        process_sentence("Hello", params)

        # Verify add_sentence was called with the correct parameters
        mock_add_sentence.assert_called_once()
        args, _ = mock_add_sentence.call_args

        # Check that a Sentence object was passed
        assert isinstance(args[0], Sentence)
        assert args[0].text == "Hello"  # The input text, not the translation
        assert args[0].pronunciation == "nǐ hǎo"  # pinyin
        assert args[0].translation == "你好"  # hanzi as translation

        # Reset mocks for next test
        mock_add_sentence.reset_mock()

        # Test 3: Call the function with empty tags
        params = Settings(
            deck_name="Test Deck",
            deck=None,
            anki_client=mock_anki_client,
            translation_service=mock_translation_service,
            audio_service=mock_audio_service,
            style="conversational",
            note_type=chinese_basic_model,
            note_type_name="default",
            dry_run=False,
            verbose=False,
            debug=False,
            tags="",
            source_lang=None,
            target_lang=None,
            launch_anki=True,
        )
        process_sentence("Hello", params)

        # Verify add_sentence was called with the correct parameters
        mock_add_sentence.assert_called_once()
        args, _ = mock_add_sentence.call_args

        # Check that a Sentence object was passed
        assert isinstance(args[0], Sentence)
        assert args[0].text == "Hello"  # The input text, not the translation
        assert args[0].pronunciation == "nǐ hǎo"  # pinyin
        assert args[0].translation == "你好"  # hanzi as translation


def test_process_sentence_chinese_to_english(chinese_basic_model: Model) -> None:
    translation = MagicMock(hanzi="你好", pinyin="nǐ hǎo", english="Hello")
    translation_service = MagicMock()
    translation_service.translate.return_value = translation
    anki_client = MagicMock()
    anki_client.get_decks.return_value = [Deck(id=1, name="Test Deck")]
    anki_client.get_model_by_name.return_value = chinese_basic_model
    settings = Settings(
        anki_client=anki_client,
        translation_service=translation_service,
        audio_service=None,
        style="conversational",
        deck_name="Test Deck",
        deck=None,
        note_type_name="Chinese Basic",
        note_type=chinese_basic_model,
        dry_run=False,
        verbose=False,
        debug=False,
        launch_anki=False,
        source_lang=LanguageCode("zh"),
        target_lang=LanguageCode("en"),
    )

    with patch("add2anki.cli.add_sentence") as mock_add_sentence, patch("add2anki.cli.console"):
        process_sentence("你好", settings)

    translation_service.translate.assert_called_once_with(
        "你好",
        style="conversational",
        source_lang=LanguageCode("zh"),
        target_lang=LanguageCode("en"),
    )
    sentence = mock_add_sentence.call_args.args[0]
    assert sentence.text == "你好"
    assert sentence.translation == "Hello"


def test_note_type_selection(chinese_basic_model: Model) -> None:
    """Test note type selection behavior."""
    # Mock the translation service
    mock_translation = MagicMock()
    mock_translation.hanzi = "你好"
    mock_translation.pinyin = "nǐ hǎo"
    mock_translation.english = "Hello"
    mock_translation.style = "conversational"

    mock_translation_service = MagicMock()
    mock_translation_service.translate.return_value = mock_translation

    # Mock the audio service
    mock_audio_service = MagicMock()
    mock_audio_service.generate_audio_file.return_value = "/tmp/audio.mp3"

    # Mock the Anki client
    mock_anki_client = MagicMock()
    mock_note = Note(
        id=12345,
        model_name="Chinese Basic",
        deck_name="Test Deck",
        fields={"Chinese": "你好", "Pronunciation": "nǐ hǎo", "Translation": "Hello"},
        tags=["add2anki"],
    )
    mock_anki_client.add_note.return_value = mock_note
    mock_anki_client.get_field_names.return_value = [
        "Chinese",
        "Pronunciation",
        "Translation",
        "Sound",
    ]

    # Create model objects for testing
    custom_model = Model(
        id=2,
        name="Custom Note Type",
        fields=["Chinese", "Pronunciation", "Translation", "Sound"],
        templates=["Card 1"],
        sort_field_idx=0,
    )
    saved_model = Model(
        id=3,
        name="Saved Note Type",
        fields=["Chinese", "Pronunciation", "Translation", "Sound"],
        templates=["Card 1"],
        sort_field_idx=0,
    )

    # Mock get_model_by_name to return the appropriate model
    def mock_get_model_by_name(name: str) -> Model:
        if name == "Custom Note Type":
            return custom_model
        elif name == "Saved Note Type":
            return saved_model
        else:
            return chinese_basic_model

    mock_anki_client.get_model_by_name.side_effect = mock_get_model_by_name

    # Test 1: Using specific note type
    with (
        patch("add2anki.cli.TranslationService", return_value=mock_translation_service),
        patch("add2anki.cli.create_audio_service", return_value=mock_audio_service),
        patch("add2anki.cli.detect_language", return_value=LanguageCode("en")),
        patch("add2anki.cli.find_suitable_note_types", return_value=[(chinese_basic_model, {})]),
        patch("add2anki.cli.load_config", return_value=MagicMock(note_type="Previous Note Type")),
        patch("add2anki.cli.save_config"),
        patch("add2anki.cli.select_note_type", return_value=chinese_basic_model) as mock_select_note_type,
        patch("add2anki.cli.add_sentence", return_value=mock_note) as mock_add_sentence,
        patch("add2anki.cli.console"),
    ):
        process_sentence(
            "Hello",
            Settings(
                deck_name="Test Deck",
                deck=None,
                anki_client=mock_anki_client,
                translation_service=mock_translation_service,
                audio_service=mock_audio_service,
                style="conversational",
                note_type=custom_model,
                note_type_name="Custom Note Type",
                dry_run=False,
                verbose=False,
                debug=False,
                tags=None,
                source_lang=None,
                target_lang=None,
                launch_anki=True,
            ),
        )

        # Verify the model was used as specified
        assert mock_anki_client.get_model_by_name.call_count > 0
        assert any(call.args[0] == "Custom Note Type" for call in mock_anki_client.get_model_by_name.call_args_list)

    # Reset mocks
    mock_anki_client.reset_mock()

    # Test 2: Using 'default' note type
    mock_config = MagicMock()
    mock_config.note_type = "Saved Note Type"

    with (
        patch("add2anki.cli.TranslationService", return_value=mock_translation_service),
        patch("add2anki.cli.create_audio_service", return_value=mock_audio_service),
        patch("add2anki.cli.detect_language", return_value=LanguageCode("en")),
        patch("add2anki.cli.find_suitable_note_types", return_value=[(chinese_basic_model, {})]),
        patch("add2anki.cli.load_config", return_value=mock_config),
        patch("add2anki.cli.save_config"),
        patch("add2anki.cli.select_note_type", return_value=saved_model) as mock_select_note_type,
        patch("add2anki.cli.add_sentence", return_value=mock_note) as mock_add_sentence,
        patch("add2anki.cli.console"),
    ):
        process_sentence(
            "Hello",
            Settings(
                deck_name="Test Deck",
                deck=None,
                anki_client=mock_anki_client,
                translation_service=mock_translation_service,
                audio_service=mock_audio_service,
                style="conversational",
                note_type=None,
                note_type_name="default",
                dry_run=False,
                verbose=False,
                debug=False,
                tags=None,
                source_lang=None,
                target_lang=None,
                launch_anki=True,
            ),
        )

        # Verify select_note_type was called correctly
        mock_select_note_type.assert_called_once_with(mock_anki_client, "default")

        # Verify add_sentence was called with the model returned by select_note_type
        mock_add_sentence.assert_called_once()
        call_args = mock_add_sentence.call_args
        assert call_args is not None
        assert call_args[0][2] == saved_model  # Check the model argument (index 2)

    # Reset mocks
    mock_anki_client.reset_mock()

    # Test 3: Single available note type (auto-select)
    with (
        patch("add2anki.cli.TranslationService", return_value=mock_translation_service),
        patch("add2anki.cli.create_audio_service", return_value=mock_audio_service),
        patch("add2anki.cli.detect_language", return_value=LanguageCode("en")),
        patch("add2anki.cli.find_suitable_note_types", return_value=[(chinese_basic_model, {})]),
        patch("add2anki.cli.load_config", return_value=MagicMock(note_type=None)),
        patch("add2anki.cli.save_config"),
        patch("add2anki.cli.select_note_type", return_value=chinese_basic_model) as mock_select_note_type,
        patch("add2anki.cli.add_sentence", return_value=mock_note) as mock_add_sentence,
        patch("add2anki.cli.console"),
    ):
        process_sentence(
            "Hello",
            Settings(
                deck_name="Test Deck",
                deck=None,
                anki_client=mock_anki_client,
                translation_service=mock_translation_service,
                audio_service=mock_audio_service,
                style="conversational",
                note_type=None,
                note_type_name=None,
                dry_run=False,
                verbose=False,
                debug=False,
                tags=None,
                source_lang=None,
                target_lang=None,
                launch_anki=True,
            ),
        )

        # Verify select_note_type was called correctly
        mock_select_note_type.assert_called_once_with(mock_anki_client, None)

        # Verify the only available note type was used by checking the model passed to add_sentence
        mock_add_sentence.assert_called_once()
        call_args = mock_add_sentence.call_args
        assert call_args is not None
        assert call_args[0][2] == chinese_basic_model  # Check model arg


def test_main_no_sentences_no_file() -> None:
    """Test main function with no sentences and no file (interactive mode)."""
    runner = CliRunner()

    # Mock environment and Anki checks to pass
    with (
        patch("add2anki.cli.check_environment", return_value=(True, "All good")),
        patch("add2anki.cli.AnkiClient") as mock_anki_client_class,
    ):
        mock_anki_client = MagicMock()
        mock_note = Note(
            id=12345,
            model_name="Chinese Basic",
            deck_name="Test Deck",
            fields={"Chinese": "你好", "Pronunciation": "nǐ hǎo", "Translation": "Hello"},
            tags=["add2anki"],
        )
        mock_anki_client.add_note.return_value = mock_note
        mock_anki_client.check_connection.return_value = (True, "Connected")
        # Mock get_deck_names to return a list of decks
        mock_anki_client.get_deck_names.return_value = ["Default"]
        mock_anki_client_class.return_value = mock_anki_client

        # Mock config
        mock_config = MagicMock()
        mock_config.deck_name = None
        mock_config.note_type = "Basic"

        with (
            patch("add2anki.cli.load_config", return_value=mock_config),
            patch("add2anki.cli.save_config"),
            patch("add2anki.cli.TranslationService", return_value=MagicMock()),
            patch("add2anki.cli.create_audio_service", return_value=MagicMock()),
            patch("add2anki.cli.interactive_add", return_value=None),
            patch("add2anki.cli.select_deck", return_value="Default"),
        ):
            result = runner.invoke(main, [])
            assert result.exit_code == 0


def test_main_with_sentences() -> None:
    """Test main function with sentences provided as arguments."""
    runner = CliRunner()

    # Mock environment and Anki checks to pass
    with (
        patch("add2anki.cli.check_environment", return_value=(True, "All good")),
        patch("add2anki.cli.AnkiClient") as mock_anki_client_class,
    ):
        mock_anki_client = MagicMock()
        mock_note = Note(
            id=12345,
            model_name="Chinese Basic",
            deck_name="Test Deck",
            fields={"Chinese": "你好", "Pronunciation": "nǐ hǎo", "Translation": "Hello"},
            tags=["add2anki"],
        )
        mock_anki_client.add_note.return_value = mock_note
        mock_anki_client.check_connection.return_value = (True, "Connected")
        mock_anki_client_class.return_value = mock_anki_client

        # Test 1: Using --deck option with a specific deck name
        mock_config = MagicMock()
        mock_config.deck_name = "Previous Deck"
        with (
            patch("add2anki.cli.load_config", return_value=mock_config),
            patch("add2anki.cli.find_suitable_note_types", return_value=[(chinese_basic_model, {})]),
            patch("add2anki.cli.process_batch", return_value=None) as mock_process_batch,
            patch("add2anki.cli.TranslationService", return_value=MagicMock()),
            patch("add2anki.cli.create_audio_service", return_value=MagicMock()),
            patch("add2anki.cli.detect_language") as mock_detect,
        ):
            # Mock language detection to return English
            mock_detect.return_value = LanguageCode("en")
            result = runner.invoke(main, ["Hello", "world", "--deck", "Smalltalk", "--no-launch-anki"])

            # Verify process_batch is called with the correct arguments
            mock_process_batch.assert_called_once()
            args = mock_process_batch.call_args[0]
            assert args[0] == ["Hello world"]  # sentences
            # Check that the second argument is an Settings instance
            assert isinstance(args[1], Settings)
            # Check that the deck_name is set correctly
            assert args[1].deck_name == "Smalltalk"
            # Check that the anki_client is set correctly
            assert args[1].anki_client == mock_anki_client

            mock_process_batch.reset_mock()

            # Test 2: Using --deck default to use the saved default deck
            mock_config = MagicMock()
            mock_config.deck_name = "Previous Deck"
            with (
                patch("add2anki.cli.load_config", return_value=mock_config),
                patch("add2anki.cli.find_suitable_note_types", return_value=[(chinese_basic_model, {})]),
                patch("add2anki.cli.detect_language") as mock_detect,
            ):
                # Mock language detection to return English
                mock_detect.return_value = LanguageCode("en")
                result = runner.invoke(main, ["Hello", "world", "--deck", "default", "--no-launch-anki"])
                assert result.exit_code == 0

                # Verify process_batch is called with the correct arguments
                mock_process_batch.assert_called_once()
                args = mock_process_batch.call_args[0]
                assert args[0] == ["Hello world"]  # sentences
                # Check that the second argument is an Settings instance
                assert isinstance(args[1], Settings)
                # Check that the deck_name is set correctly
                assert args[1].deck_name == "Previous Deck"
                # Check that the anki_client is set correctly
                assert args[1].anki_client == mock_anki_client


def test_main_parses_tags_and_target_language() -> None:
    runner = CliRunner()
    mock_config = MagicMock(deck_name="Previous Deck")

    with (
        patch("add2anki.cli.check_environment", return_value=(True, "All good")),
        patch("add2anki.cli.AnkiClient", return_value=MagicMock()),
        patch("add2anki.cli.load_config", return_value=mock_config),
        patch("add2anki.cli.TranslationService", return_value=MagicMock()),
        patch("add2anki.cli.create_audio_service", return_value=MagicMock()),
        patch("add2anki.cli.process_batch") as mock_process_batch,
    ):
        result = runner.invoke(
            main,
            ["Hello", "--deck", "Test Deck", "--tags", "csv, import", "-L", "zh", "--no-launch-anki"],
        )

        assert result.exit_code == 0
        settings = mock_process_batch.call_args.args[1]
        assert settings.tags == ["csv", "import"]
        assert settings.target_lang == LanguageCode("zh")

        mock_process_batch.reset_mock()
        result = runner.invoke(
            main,
            ["Hello", "--deck", "Test Deck", "--tags", "", "--no-launch-anki"],
        )

        assert result.exit_code == 0
        settings = mock_process_batch.call_args.args[1]
        assert settings.tags == []


def test_main_with_file() -> None:
    """Test main function with a file input."""
    runner = CliRunner()

    # Create a temporary CSV file with sentences
    with runner.isolated_filesystem():
        with open("sentences.csv", "w") as f:
            f.write("text,Chinese,Pronunciation,Translation\n")
            f.write("Hello,你好,ni hao,Hello\n")
            f.write("World,世界,shi jie,World\n")

        # Mock environment and Anki checks to pass
        with (
            patch("add2anki.cli.check_environment", return_value=(True, "All good")),
            patch("add2anki.cli.AnkiClient") as mock_anki_client_class,
            patch("add2anki.cli.process_file", return_value=None) as mock_process_file,
            # Patch classify_positional_args to recognize the file
            patch("add2anki.cli.classify_positional_args", return_value={"mode": "paths", "values": ["sentences.csv"]}),
            patch("add2anki.cli.TranslationService"),  # Mock TranslationService
        ):
            mock_anki_client = MagicMock()
            mock_note = Note(
                id=12345,
                model_name="Chinese Basic",
                deck_name="Test Deck",
                fields={"Chinese": "你好", "Pronunciation": "nǐ hǎo", "Translation": "Hello"},
                tags=["add2anki"],
            )
            mock_anki_client.add_note.return_value = mock_note
            mock_anki_client.check_connection.return_value = (True, "Connected")
            mock_anki_client_class.return_value = mock_anki_client

            # Mock config that will be loaded
            mock_config = MagicMock()
            mock_config.deck_name = "Smalltalk"

            with (
                patch("add2anki.cli.load_config", return_value=mock_config),
                patch("rich.prompt.IntPrompt.ask", return_value="1"),
                patch("add2anki.cli.save_config"),
            ):
                # Run the CLI command
                result = runner.invoke(main, ["--file", "sentences.csv", "--no-launch-anki"])

                # Check that the command executed successfully
                assert result.exit_code == 0

                # Verify process_file was called with the right arguments
                mock_process_file.assert_called_once()


def test_main_with_csv_file() -> None:
    """Test main function with a CSV file input."""
    runner = CliRunner()

    # Create a temporary CSV file
    with runner.isolated_filesystem():
        with open("vocab.csv", "w") as f:
            f.write("Chinese,Pinyin,English,Notes\n")
            f.write("你好,ni hao,Hello,greeting\n")
            f.write("谢谢,xie xie,Thank you,polite\n")

        # Mock environment and Anki checks to pass
        with (
            patch("add2anki.cli.check_environment", return_value=(True, "All good")),
            patch("add2anki.cli.AnkiClient") as mock_anki_client_class,
            patch("add2anki.cli.process_file", return_value=None) as mock_process_file,
            # Patch classify_positional_args to recognize the file
            patch("add2anki.cli.classify_positional_args", return_value={"mode": "paths", "values": ["vocab.csv"]}),
            patch("add2anki.cli.TranslationService"),  # Mock TranslationService
        ):
            mock_anki_client = MagicMock()
            mock_note = Note(
                id=12345,
                model_name="Chinese Basic",
                deck_name="Test Deck",
                fields={"Chinese": "你好", "Pronunciation": "nǐ hǎo", "Translation": "Hello"},
                tags=["add2anki"],
            )
            mock_anki_client.add_note.return_value = mock_note
            mock_anki_client.check_connection.return_value = (True, "Connected")
            mock_anki_client_class.return_value = mock_anki_client

            # Mock load_config to return a config with deck_name set to "Chinese"
            mock_config = MagicMock()
            mock_config.deck_name = "Smalltalk"
            with (
                patch("add2anki.cli.load_config", return_value=mock_config),
                patch("rich.prompt.IntPrompt.ask", return_value="1"),
            ):
                # Use --deck option to bypass the interactive prompt
                result = runner.invoke(main, ["--file", "vocab.csv", "--deck", "Smalltalk", "--no-launch-anki"])

                # Verify the command executed successfully
                assert result.exit_code == 0

                # Verify process_file was called with the right arguments
                mock_process_file.assert_called_once()


def test_classify_positional_args() -> None:
    """Test the classify_positional_args function."""
    # Empty arguments - interactive mode
    result = classify_positional_args(())
    assert result["mode"] == "interactive"
    assert result["values"] == []

    # File paths (with patch to simulate file existence)
    def path_exists(path: str) -> bool:
        return path == "file.txt"

    with patch("os.path.exists", side_effect=path_exists):
        # Single file path
        result = classify_positional_args(("file.txt",))
        assert result["mode"] == "paths"
        assert result["values"] == ["file.txt"]

        # Multiple file paths
        result = classify_positional_args(("file1.txt", "file2.csv"))
        assert result["mode"] == "paths"
        assert result["values"] == ["file1.txt", "file2.csv"]

    # File-like arguments that don't exist
    with patch("os.path.exists", return_value=False):
        # Single file-like path
        result = classify_positional_args(("file.txt",))
        assert result["mode"] == "paths"
        assert result["values"] == ["file.txt"]

        # Multiple file-like paths
        result = classify_positional_args(("file1.txt", "file2.csv"))
        assert result["mode"] == "paths"
        assert result["values"] == ["file1.txt", "file2.csv"]

    # Text arguments
    # Single sentence
    result = classify_positional_args(("Hello world",))
    assert result["mode"] == "sentences"
    assert result["values"] == ["Hello world"]

    # Multiple words that should be joined into a sentence
    result = classify_positional_args(("Hello", "world"))
    assert result["mode"] == "sentences"
    assert result["values"] == ["Hello world"]

    # Multiple sentences
    result = classify_positional_args(("Hello world", "How are you?"))
    assert result["mode"] == "sentences"
    assert result["values"] == ["Hello world", "How are you?"]

    # Mixed arguments should raise ValueError
    with patch("os.path.exists", side_effect=path_exists), pytest.raises(ValueError):
        classify_positional_args(("file.txt", "Hello world"))


def test_add_sentence_normal(chinese_basic_model: Model) -> None:
    """Test add_sentence with normal use case (with audio)."""
    # Import necessary classes
    from add2anki.anki_client import Deck, Note

    # Mock Anki client
    mock_anki_client = MagicMock()
    mock_note = Note(
        id=12345,
        model_name="Chinese Basic",
        deck_name="Test Deck",
        fields={"Chinese": "你好", "Pinyin": "nǐ hǎo", "English": "Hello"},
        tags=["add2anki"],
    )
    mock_anki_client.add_note.return_value = mock_note

    # Create Model and Deck objects
    mock_model = chinese_basic_model
    mock_deck = Deck(id=1, name="Test Deck")

    # Create a Sentence object
    sentence = create_sentence(
        text="你好",  # hanzi
        translation="Hello",
        pronunciation="nǐ hǎo",  # pinyin
        audio_path="/tmp/audio.mp3",
        source_lang="en",
        target_lang="zh",
        pronunciation_script="Pinyin",
    )

    # Call the function
    note = add_sentence(
        sentence=sentence,
        deck=mock_deck,
        model=mock_model,
        anki_client=mock_anki_client,
        tags=["add2anki"],
        dry_run=False,
    )

    # Verify the result
    assert note is not None  # First check that note is not None
    assert note.id == 12345

    # Verify that add_note was called with the right arguments
    mock_anki_client.add_note.assert_called_once()
    assert mock_anki_client.add_note.call_args[1]["deck_name"] == mock_deck
    assert mock_anki_client.add_note.call_args[1]["model_name"] == mock_model


def test_add_sentence_dry_run(chinese_basic_model: Model) -> None:
    """Test add_sentence in dry run mode."""
    # Import necessary classes
    from add2anki.anki_client import Deck

    # Mock Anki client
    mock_anki_client = MagicMock()
    # We shouldn't call add_note in dry run mode
    mock_anki_client.add_note.side_effect = Exception("Should not be called in dry run mode")

    # Create Model and Deck objects
    mock_model = chinese_basic_model
    mock_deck = Deck(id=1, name="Test Deck")

    # Create a Sentence object
    test_sentence = create_sentence(
        text="你好",  # hanzi
        translation="Hello",
        pronunciation="nǐ hǎo",  # pinyin
        audio_path="/tmp/audio.mp3",
        source_lang="en",
        target_lang="zh",
        pronunciation_script="Pinyin",
    )

    # Call the function in dry_run mode
    with patch("add2anki.cli.console"):
        result = add_sentence(
            sentence=test_sentence,
            deck=mock_deck,
            model=mock_model,
            anki_client=mock_anki_client,
            tags=["add2anki"],
            dry_run=True,  # This is what we're testing
        )

    # Verify no note was added and None was returned
    assert result is None
    # Verify that add_note was not called
    mock_anki_client.add_note.assert_not_called()


def test_add_sentence_error_handling(chinese_basic_model: Model) -> None:
    """Test add_sentence error handling."""
    # Import necessary classes
    from add2anki.anki_client import Deck
    from add2anki.exceptions import Add2ankiError, FieldMappingError

    # Mock Anki client
    mock_anki_client = MagicMock()
    mock_anki_client.get_field_names.return_value = ["Hanzi", "Pinyin", "English"]
    mock_anki_client.get_model_by_name.return_value = chinese_basic_model

    # Create a test sentence
    sentence = create_sentence(
        text="你好",
        translation="Hello",
        pronunciation="nǐ hǎo",
        audio_path="/tmp/audio.mp3",
        source_lang="zh",
        target_lang="en",
        pronunciation_script="Pinyin",
    )

    # Create a test deck
    deck = Deck(id=1, name="Test Deck")

    # Test case 1: Field mapping error
    original_fields = chinese_basic_model.fields
    chinese_basic_model.fields = ["Field1", "Field2"]  # Use non-matching field names
    with (
        patch("add2anki.cli.console"),
        pytest.raises(FieldMappingError, match="Could not map any required fields for model 'Chinese Basic'"),
    ):
        add_sentence(sentence, deck, chinese_basic_model, mock_anki_client)
    chinese_basic_model.fields = original_fields  # Restore original fields

    # Test case 2: General Add2ankiError (e.g., connection error)
    # Patch the add_note method *on the specific mock instance*
    mock_anki_client.add_note.side_effect = Add2ankiError("General Anki error")
    with patch("add2anki.cli.console"), pytest.raises(Add2ankiError):
        add_sentence(sentence, deck, chinese_basic_model, mock_anki_client)
    # Reset side effect for subsequent tests if mock_anki_client is reused
    mock_anki_client.add_note.side_effect = None


def test_process_text_file_with_content(chinese_basic_model: Model) -> None:
    """Test processing a text file with valid sentences."""
    # Setup test data
    path = "sentences.txt"
    anki_client = MagicMock()
    translation_service = MagicMock()
    audio_service = MagicMock()

    params = Settings(
        deck_name="Test Deck",
        deck=None,
        anki_client=anki_client,
        translation_service=translation_service,
        audio_service=audio_service,
        style="conversational",
        note_type=chinese_basic_model,
        note_type_name=None,
        dry_run=False,
        verbose=False,
        debug=False,
        tags=None,
        source_lang=None,
        target_lang=None,
        launch_anki=True,
    )

    with (
        patch("builtins.open", new_callable=MagicMock),
        patch("add2anki.cli.process_batch") as mock_process_batch,
        patch("add2anki.cli.console"),
    ):
        # Mock file content
        file_content = """Hello world
# This is a comment and should be ignored
How are you?

# Empty lines should be skipped
Nice to meet you!"""

        # Setup mock file
        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = file_content
        mock_open = MagicMock(return_value=mock_file)

        with patch("builtins.open", mock_open):
            # Call the function
            process_text_file(
                path=path,
                settings=params,
            )

            # Verify process_batch was called with the correct arguments
            mock_process_batch.assert_called_once()
            call_args = mock_process_batch.call_args[0]

            # Check sentences list - should have comments and empty lines filtered out
            sentences = call_args[0]
            assert "Hello world" in sentences
            assert "How are you?" in sentences
            assert "Nice to meet you!" in sentences
            assert len(sentences) == 3  # 3 valid sentences

            # Check params was passed correctly
            assert call_args[1] == params


def test_process_text_file_empty(chinese_basic_model: Model) -> None:
    """Test processing an empty text file with only comments."""
    # Setup test data
    path = "empty.txt"
    anki_client = MagicMock()
    translation_service = MagicMock()
    audio_service = MagicMock()

    params = Settings(
        deck_name="Test Deck",
        deck=None,
        anki_client=anki_client,
        translation_service=translation_service,
        audio_service=audio_service,
        style="conversational",
        note_type=chinese_basic_model,
        note_type_name=None,
        dry_run=False,
        verbose=False,
        debug=False,
        tags=None,
        source_lang=None,
        target_lang=None,
        launch_anki=True,
    )

    with (
        patch("builtins.open", new_callable=MagicMock),
        patch("add2anki.cli.process_batch") as mock_process_batch,
        patch("add2anki.cli.console"),
    ):
        # Mock empty file
        file_content = """# Just comments
# And more comments

"""

        # Setup mock file
        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = file_content
        mock_open = MagicMock(return_value=mock_file)

        with patch("builtins.open", mock_open):
            # Call the function
            process_text_file(
                path=path,
                settings=params,
            )

            # Verify process_batch was not called for empty file
            mock_process_batch.assert_not_called()
