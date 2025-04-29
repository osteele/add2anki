"""Command-line interface for add2anki."""

import importlib.metadata
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, TypedDict, cast

import click
from contextual_langdetect import contextual_detect
from rich.console import Console
from rich.prompt import IntPrompt, Prompt
from rich.table import Table

from add2anki.anki_client import AnkiClient, AudioConfig, Deck, Model, Note
from add2anki.audio import AudioGenerationService, create_audio_service

# Import directly from config.py to avoid circular imports
from add2anki.config import (
    FIELD_SYNONYMS,
    FieldMapping,
    find_matching_field,
    find_suitable_note_types,
    load_config,
    save_config,
)
from add2anki.exceptions import (
    Add2ankiError,
    AnkiConnectError,
    AudioGenerationError,
    FieldMappingError,
    InvalidArgumentError,
    LanguageDetectionError,
    ModelError,
    SentenceError,
    SRTParsingError,
)
from add2anki.language_detection import LanguageState
from add2anki.srt import filter_srt_entries, is_mandarin, parse_srt_file
from add2anki.translation import StyleType, TranslationService

console = Console()


# Type definition for common parameters used across multiple functions


@dataclass
class Sentence:
    """Represents a sentence to be added to Anki."""

    text: str
    translation: str
    pronunciation: str | None = None
    audio: str | None = None
    source_lang: str = "en"
    target_lang: str = "zh"
    pronunciation_script: Literal["Pinyin", "Hiragana", None] = None


# Mapping of language codes to language names
LANGUAGE_CODE_TO_NAME = {
    "en": "English",
    "zh": "Chinese",
    "ja": "Japanese",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "ru": "Russian",
    "it": "Italian",
    "ko": "Korean",
    "pt": "Portuguese",
}

# Special field name mappings
SPECIAL_FIELD_NAMES = {
    "zh": ["Hanzi", "hanzi"],
    "ja": ["Kanji", "kanji"],
}


@dataclass
class Settings:
    """Common parameters for add2anki operations.

        This class bundles the parameters that are used by interactive_add, process_file,
        and process_batch functions to reduce parameter duplication and improve
    maintainability.
    """

    anki_client: AnkiClient
    translation_service: TranslationService
    audio_service: AudioGenerationService | None
    style: StyleType
    deck_name: str
    deck: Deck | None
    note_type_name: str | None
    note_type: Model | None
    dry_run: bool
    verbose: bool
    debug: bool
    tags: str | None
    source_lang: str | None
    target_lang: str | None
    launch_anki: bool


def get_target_language(source_lang: str | None = None, target_lang: str | None = None) -> str:
    """Determine target language based on source language.

    Args:
        source_lang: Optional source language code.
        target_lang: Optional target language code. If provided, overrides the automatic selection.

    Returns:
        The target language code.
    """
    # If target language is explicitly provided, use it
    if target_lang:
        return target_lang

    # Default target language is Chinese if no source language specified
    if not source_lang:
        return "zh"

    # Default opposite language mappings
    language_pairs = {
        "en": "zh",  # English -> Chinese
        "zh": "en",  # Chinese -> English
        "ja": "en",  # Japanese -> English
        "es": "en",  # Spanish -> English
        "fr": "en",  # French -> English
        "de": "en",  # German -> English
    }

    return language_pairs.get(source_lang, "zh")


def get_field_name_synonyms(target_lang: str) -> dict[str, list[str]]:
    synonyms = {
        "hanzi": ["hanzi", "chinese", target_lang],
        "pinyin": ["pinyin", "pronunciation"],
        "english": ["english"],
        "audio": ["sound", "audio"],
    }
    if target_lang == "zh":
        synonyms["hanzi"].append("translation")
    elif target_lang == "en":
        synonyms["english"].append("translation")
    return synonyms


# Shared field mapping function for translation results
def map_fields_to_anki(
    field_names: list[str],
    english: str,
    hanzi: str,
    pinyin: str,
    source_lang: str,
    target_lang: str,
    audio_path: str | None = None,
) -> tuple[dict[str, str], bool]:
    """Map translation results to Anki fields.

    Args:
        field_names: List of field names from the Anki note type
        english: The original sentence
        hanzi: The translated text (typically Chinese)
        pinyin: The pronunciation (typically Pinyin)
        source_lang: Source language code
        target_lang: Target language code
        audio_path: Path to the generated audio file, if any

    Returns:
        A tuple containing:
        - Dictionary mapping field names to values
        - Boolean indicating whether an audio field was set
    """
    # Define semantic types and their corresponding synonyms
    semantic_types = get_field_name_synonyms(target_lang)

    # Create a mapping from semantic type to content
    content_by_type = {
        "hanzi": hanzi,
        "pinyin": pinyin,
        "english": english,
        "audio": f"[sound:{os.path.basename(audio_path)}]" if audio_path else "",
    }

    fields: dict[str, str] = {}
    audio_field_set = False

    # Loop through each field and determine its semantic type
    for field in field_names:
        field_lower = field.lower()

        for semantic_type, synonyms in semantic_types.items():
            # Check if this field matches any synonym for this semantic type
            if any(synonym.lower() in field_lower for synonym in synonyms):
                # For audio fields, only set one field and only if we have audio
                if semantic_type == "audio":
                    if not audio_path or audio_field_set:
                        break
                    audio_field_set = True

                # Add content to the field
                fields[field] = content_by_type[semantic_type]
                break

    return fields, audio_field_set


# Function to add a translation to Anki
def add_sentence(
    sentence: Sentence,
    deck: Deck,
    model: Model,
    anki_client: AnkiClient,
    tags: list[str] | None = None,
    dry_run: bool = False,
    verbose: bool = False,
) -> Note | None:
    """Add a sentence to Anki.

    Maps fields intelligently based on the source and target languages.

    Args:
        sentence: The Sentence to add
        deck: The Deck to add the note to
        model: The Model to use for the note
        anki_client: AnkiClient instance
        tags: List of tags to add to the note
        dry_run: Whether to simulate adding the note
        verbose: Whether to display verbose output

    Returns:
        The Note object if added successfully, None otherwise

    Raises:
        SentenceError: If the sentence is invalid
        FieldMappingError: If the fields can't be mapped properly
        ModelError: If the model is invalid
        DeckError: If the deck is invalid
        InvalidArgumentError: If arguments are invalid
    """
    # Validate pronunciation and pronunciation_script
    if (sentence.pronunciation is None) != (sentence.pronunciation_script is None):
        raise SentenceError(
            "Pronunciation and pronunciation_script must both be provided or both be None.", sentence_text=sentence.text
        )

    # Validate model
    if not model.fields:
        raise ModelError(f"Model '{model.name}' has no fields", model_name=model.name)

    # Get field names from the model
    field_names = model.fields

    # Prepare fields
    fields: dict[str, str] = {}

    # Maps language codes to potential field names
    def get_field_name_candidates(lang_code: str) -> list[str]:
        candidates: list[str] = []

        # Start with the language name (e.g., "English")
        if lang_code in LANGUAGE_CODE_TO_NAME:
            lang_name = LANGUAGE_CODE_TO_NAME[lang_code]
            candidates.append(lang_name)
            candidates.append(lang_name.lower())

        # Add special field names if available
        if lang_code in SPECIAL_FIELD_NAMES:
            special_fields = SPECIAL_FIELD_NAMES[lang_code]
            candidates.extend(special_fields)

        return candidates

    # Get candidates for source and target languages
    source_field_candidates = get_field_name_candidates(sentence.source_lang)
    target_field_candidates = get_field_name_candidates(sentence.target_lang)

    if not source_field_candidates:
        raise InvalidArgumentError(
            f"Unknown source language code: {sentence.source_lang}",
            argument_name="source_lang",
            argument_value=sentence.source_lang,
        )

    if not target_field_candidates:
        raise InvalidArgumentError(
            f"Unknown target language code: {sentence.target_lang}",
            argument_name="target_lang",
            argument_value=sentence.target_lang,
        )

    # Match field names
    source_field = None
    target_field = None
    pronunciation_field = None

    # Find source language field
    for candidate in source_field_candidates:
        for field in field_names:
            if candidate in field.lower():
                source_field = field
                break
        if source_field:
            break

    # Find target language field
    for candidate in target_field_candidates:
        for field in field_names:
            if candidate in field.lower() and field != source_field:
                target_field = field
                break
        if target_field:
            break

    # Find pronunciation field
    if sentence.pronunciation_script:
        script_name = sentence.pronunciation_script
        for field in field_names:
            if script_name.lower() in field.lower() or "pronunciation" in field.lower():
                pronunciation_field = field
                break

    # Validate that essential fields were mapped
    missing_semantic_fields: list[str] = []
    if not source_field:
        missing_semantic_fields.append(f"source text ({sentence.source_lang})")
    if not target_field:
        missing_semantic_fields.append(f"translation ({sentence.target_lang})")
    if sentence.pronunciation and not pronunciation_field:
        missing_semantic_fields.append(f"pronunciation ({sentence.pronunciation_script})")

    if missing_semantic_fields:
        raise FieldMappingError(
            f"Could not map fields for: {', '.join(missing_semantic_fields)}",
            model_name=model.name,
            missing_fields=missing_semantic_fields,  # Pass semantic roles instead of field names
        )

    # Assert fields are not None after check (for type checker)
    assert source_field is not None
    assert target_field is not None

    # Map fields based on detected matches
    fields[source_field] = sentence.text  # source_field is guaranteed to exist here
    fields[target_field] = sentence.translation  # target_field is guaranteed to exist here
    if pronunciation_field and sentence.pronunciation:
        fields[pronunciation_field] = sentence.pronunciation

    # Find audio field
    audio_field_set = False
    for field in field_names:
        if "sound" in field.lower() or "audio" in field.lower():
            if sentence.audio:
                fields[field] = f"[sound:{os.path.basename(sentence.audio)}]"
                audio_field_set = True
            break

    # Positional fallback removed

    # Check if we have at least one field mapped (redundant after specific checks, but safe)
    if not fields:
        raise FieldMappingError(
            f"Could not map any required fields for model '{model.name}'",
            model_name=model.name,
            missing_fields=field_names,
        )

    # Show preview in dry run mode
    if dry_run:
        console.print(f"[bold yellow]DRY RUN:[/bold yellow] Would add note to deck '{deck.name}'")
        console.print(f"[bold yellow]Note type:[/bold yellow] {model.name}")
        console.print(f"[bold yellow]Fields:[/bold yellow] {fields}")
        if sentence.audio:
            console.print(f"[bold yellow]Audio:[/bold yellow] {os.path.basename(sentence.audio)}")

        # Show tags
        note_tags = tags or ["add2anki"]
        if note_tags:
            console.print(f"[bold yellow]Tags:[/bold yellow] {', '.join(note_tags)}")
        else:
            console.print("[bold yellow]Tags:[/bold yellow] none")
        return None

    # Add note to Anki
    try:
        # Prepare audio configuration
        audio_config = None
        # Only create audio config if we haven't already set an audio field in fields
        # and we have an audio file
        if sentence.audio and not audio_field_set:
            # Check if audio file exists
            if not os.path.exists(sentence.audio):
                console.print(f"[bold yellow]Warning:[/bold yellow] Audio file not found: {sentence.audio}")
            else:
                audio_config = create_audio_config(
                    sentence.audio,
                    field_names,
                    [field for field in field_names if "sound" in field.lower() or "audio" in field.lower()],
                )

        # Prepare default tags if none provided
        note_tags = tags or ["add2anki"]

        # Add the note
        # The AnkiClient will now raise more specific exceptions directly
        note = anki_client.add_note(
            deck_name=deck,
            model_name=model,
            fields=fields,
            audio=audio_config,
            tags=note_tags,
        )
        console.print(f"[bold green]✓ Added note with ID:[/bold green] {note.id}")
        return note
    except Add2ankiError as e:
        console.print(f"[bold red]Error adding note:[/bold red] {e}")
        if verbose:
            console.print(f"[dim]Fields: {fields}[/dim]")
        raise


# Legacy code has been removed - use add_sentence instead


class PositionalArgKind(TypedDict):
    mode: Literal["interactive", "paths", "sentences"]
    values: list[str]


def map_csv_headers_to_anki_fields(headers: Sequence[str], field_list: Sequence[str]) -> dict[str, str]:
    """Map CSV/TSV headers to Anki note fields.

    Args:
        headers: Sequence of column headers from the CSV/TSV file
        field_list: Sequence of field names from the Anki note type

    Returns:
        Dictionary mapping Anki field names to CSV/TSV column names
    """
    field_mapping: dict[str, str] = {}

    # Create a case-insensitive mapping of Anki fields
    anki_fields_lower = {field.lower(): field for field in field_list}

    # Map each header to a field if they match exactly (case-insensitive)
    for header in headers:
        header_lower = header.lower()
        if header_lower in anki_fields_lower:
            field_mapping[anki_fields_lower[header_lower]] = header

    # For fields that didn't get an exact match, try using synonyms
    for concept, synonyms in FIELD_SYNONYMS.items():
        # Skip if we already have a mapping for this concept
        if concept == "hanzi" and any(find_matching_field(field, "hanzi") for field in field_mapping):
            continue
        if concept == "pinyin" and any(find_matching_field(field, "pinyin") for field in field_mapping):
            continue
        if concept == "english" and any(find_matching_field(field, "english") for field in field_mapping):
            continue

        # Try to find a match using synonyms
        for header in headers:
            header_lower = header.lower()
            if any(synonym in header_lower for synonym in synonyms):
                # Find Anki field that matches this concept
                for field in field_list:
                    if field not in field_mapping and find_matching_field(field, concept):
                        field_mapping[field] = header
                        break

    # Check for audio/sound field
    for field in field_list:
        if "sound" in field.lower() and field not in field_mapping:
            for header in headers:
                if "sound" in header.lower() or "audio" in header.lower():
                    field_mapping[field] = header
                    break

    return field_mapping


def create_sentence(
    text: str,
    translation: str,
    pronunciation: str | None = None,
    audio_path: str | None = None,
    source_lang: str = "en",
    target_lang: str = "zh",
    pronunciation_script: Literal["Pinyin", "Hiragana", None] = None,
) -> Sentence:
    """Create a Sentence object from components.

    This helper function simplifies creating Sentence objects.

    Args:
        text: Original text
        translation: Translated text
        pronunciation: Pronunciation (e.g., pinyin)
        audio_path: Path to audio file
        source_lang: Source language code
        target_lang: Target language code
        pronunciation_script: Script used for pronunciation

    Returns:
        A Sentence object
    """
    # Default pronunciation_script to Pinyin for Chinese target language if pronunciation is provided
    if pronunciation and pronunciation_script is None and target_lang == "zh":
        pronunciation_script = "Pinyin"
    elif pronunciation and pronunciation_script is None and target_lang == "ja":
        pronunciation_script = "Hiragana"

    return Sentence(
        text=text,
        translation=translation,
        pronunciation=pronunciation,
        audio=audio_path,
        source_lang=source_lang,
        target_lang=target_lang,
        pronunciation_script=pronunciation_script,
    )


def check_environment(audio_provider: str) -> tuple[bool, str]:
    """Check if all required environment variables are set.

    Args:
        audio_provider: The audio service provider to use.

    Returns:
        A tuple of (status, message)
    """
    missing_vars: list[str] = []
    if not os.environ.get("OPENAI_API_KEY"):
        missing_vars.append("OPENAI_API_KEY")

    # Check for provider-specific environment variables
    if audio_provider.lower() == "elevenlabs" and not os.environ.get("ELEVENLABS_API_KEY"):
        missing_vars.append("ELEVENLABS_API_KEY")
    # Google Translate doesn't require any credentials

    if missing_vars:
        return False, f"Missing environment variables: {', '.join(missing_vars)}"
    return True, "All required environment variables are set"


def get_required_field(anki_client: AnkiClient, note_type: Model) -> str | None:
    """Get the required field for a note type.

    Args:
        anki_client: AnkiClient instance
        note_type: The note type Model instance

    Returns:
        The name of the required field, or None if not available
    """
    # First try to get the sort field, which is often the required field
    required_field = anki_client.get_model_sort_field(note_type)

    # If that fails, fall back to the first field
    if required_field is None:
        required_field = anki_client.get_first_field(note_type)

    return required_field


def check_note_type_compatibility(
    anki_client: AnkiClient, note_type: Model, headers: Sequence[str]
) -> tuple[bool, str | None]:
    """Check if a note type is compatible with the given headers.

    Args:
        anki_client: AnkiClient instance
        note_type: The note type Model instance
        headers: CSV/TSV headers

    Returns:
        A tuple of (is_compatible, error_message)
    """
    field_names = anki_client.get_field_names(note_type)
    required_field = get_required_field(anki_client, note_type)

    if required_field is None:
        # If we can't determine the required field, assume it's compatible
        return True, None

    # Create field mapping
    field_mapping = map_csv_headers_to_anki_fields(headers, field_names)

    # Check if the required field is mapped
    if required_field not in field_mapping:
        # Try to find similar column names to suggest
        header_lower = [h.lower() for h in headers]
        required_field_lower = required_field.lower()

        # Check for common abbreviations or alternative names
        alternatives = {
            "english": ["en", "eng"],
            "chinese": ["zh", "cn", "mandarin"],
            "japanese": ["jp", "ja"],
            "spanish": ["es", "sp"],
            "french": ["fr"],
            "german": ["de", "gr"],
            # Add more mappings as needed
        }

        # Check if the required field has known alternatives
        suggestions: list[str] = []
        for full_name, abbrevs in alternatives.items():
            if required_field_lower == full_name and any(abbr in header_lower for abbr in abbrevs):
                # Found an abbreviation in headers that matches the required field
                for abbr in abbrevs:
                    if abbr in header_lower:
                        idx = header_lower.index(abbr)
                        suggestions.append(headers[idx])
            elif required_field_lower in abbrevs and full_name.lower() in header_lower:
                # Found a full name in headers that matches the required field abbreviation
                idx = header_lower.index(full_name.lower())
                suggestions.append(headers[idx])

        suggestion_text = ""
        if suggestions:
            suggestion_msg = ", ".join(suggestions)
            suggestion_text = (
                f" Found similar columns: {suggestion_msg}. "
                f"Consider renaming these in your CSV or using a different note type."
            )

        return False, f"Required field '{required_field}' is not mapped to any CSV/TSV column.{suggestion_text}"

    return True, None


def create_audio_config(
    audio_path: str | None, field_names: list[str], specific_fields: list[str] | None = None
) -> AudioConfig:
    """Create a standardized audio configuration dictionary.

    Args:
        audio_path: Path to the audio file
        field_names: List of all field names in the note type
        specific_fields: Specific fields to attach audio to.

    If specific_fields is None, will find fields with 'sound' or 'audio' in their name.

    Returns:
        AudioConfig with standardized structure
    """
    if specific_fields:
        fields = specific_fields
    else:
        fields = [field for field in field_names if "sound" in field.lower() or "audio" in field.lower()]

    return {
        "path": "" if audio_path is None else audio_path,
        "filename": "" if audio_path is None else os.path.basename(audio_path),
        "fields": fields,
    }


def display_decks(
    decks: list[Deck] | list[str],
    default_deck: str | None = None,
) -> None:
    """Display available decks in a consistent tabular format.

    Args:
        decks: List of Deck objects or deck names
        default_deck: The name of the default/previously selected deck to highlight
    """
    table = Table(show_header=True, header_style="bold magenta", title="Available Decks")
    table.add_column("#", style="dim", width=3)
    table.add_column("Deck Name", style="bold blue")
    table.add_column("Default", style="dim", width=10)

    for i, deck_item in enumerate(decks, 1):
        # Get deck name from either Deck object or string
        deck_name = deck_item.name if isinstance(deck_item, Deck) else deck_item

        # Highlight the default/previously used deck
        is_default = ""
        row_num = str(i)
        if default_deck and deck_name == default_deck:
            is_default = "[bold green]✓ Default[/bold green]"
            row_num = f"[bold green]{i}[/bold green]"

        table.add_row(row_num, deck_name, is_default)

    console.print(table)


def select_deck(anki_client: AnkiClient) -> str:
    """Prompt user to select an Anki deck.

    Displays available decks and prompts the user to select one.
    Uses previously saved deck as the default selection if available.

    Args:
        anki_client: AnkiClient instance

    Returns:
        The selected deck name
    """
    # Get available decks
    decks = anki_client.get_decks()
    if not decks:
        raise Add2ankiError("No decks found in Anki")

    # Load configuration for default
    config = load_config()

    # If there's only one deck, use it
    if len(decks) == 1:
        selected_deck = decks[0].name
        console.print(f"[bold green]Using deck:[/bold green] {selected_deck}")

        # Save selection as default
        config.deck_name = selected_deck
        save_config(config)
        return selected_deck

    # Display available decks with default highlighted
    display_decks(decks, config.deck_name)

    # Find index of default deck for selection
    default_index = None
    deck_names = [deck.name for deck in decks]
    if config.deck_name and config.deck_name in deck_names:
        default_index = deck_names.index(config.deck_name) + 1

    # Prompt for selection
    choices = [str(i) for i in range(1, len(decks) + 1)]
    if default_index is not None:
        selection = IntPrompt.ask(
            "[bold blue]Select deck[/bold blue]",
            choices=choices,
            default=str(default_index),
        )
    else:
        selection = IntPrompt.ask(
            "[bold blue]Select deck[/bold blue]",
            choices=choices,
        )

    # Get the selected deck
    selected_deck = decks[int(selection) - 1].name

    # Save selection as default
    config.deck_name = selected_deck
    save_config(config)

    return selected_deck


def display_note_types(
    note_types: list[tuple[Model, FieldMapping]],
    anki_client: AnkiClient,
    is_chinese: bool = False,
    default_note_type: str | None = None,
) -> None:
    """Display available note types in a consistent tabular format.

    Args:
        note_types: List of tuples containing (note_type_name/Model, field_mapping)
        anki_client: AnkiClient instance
        is_chinese: Whether this is for Chinese learning (affects field highlighting)
        default_note_type: The name of the default/previously selected note type to highlight
    """
    # Load config to check for default note type if not provided
    if default_note_type is None:
        config = load_config()
        default_note_type = config.note_type

    table = Table(show_header=True, header_style="bold magenta", title="Available Note Types")
    table.add_column("#", style="dim", width=3)
    table.add_column("Note Type", style="bold blue")
    table.add_column("Fields", style="green")
    table.add_column("Audio Field", style="yellow")
    table.add_column("Card Types", style="cyan")
    table.add_column("Default", style="dim", width=10)

    for i, note_type_entry in enumerate(note_types, 1):
        # Extract model and mapping from entry
        model = note_type_entry[0]
        # Get name from Model
        nt_name = model.name
        mapping = note_type_entry[1] or {}  # Use empty dict if None

        # Get card templates
        card_templates = anki_client.get_card_templates(model)
        cards_str = ", ".join(card_templates)

        # Get all fields
        field_names = anki_client.get_field_names(model)

        # Format fields based on type
        formatted_fields: list[str] = []
        for field in field_names:
            if is_chinese:
                hanzi_field: str = mapping.get("hanzi_field", "")
                pinyin_field: str = mapping.get("pinyin_field", "")
                english_field: str = mapping.get("english_field", "")

                if field == hanzi_field or "hanzi" in field.lower():
                    formatted_fields.append(f"[bold blue]{field}[/bold blue]")
                elif field == pinyin_field or "pinyin" in field.lower():
                    formatted_fields.append(f"[green]{field}[/green]")
                elif field == english_field or "english" in field.lower():
                    formatted_fields.append(f"[yellow]{field}[/yellow]")
                else:
                    formatted_fields.append(field)
            else:
                formatted_fields.append(field)

        fields_str = " • ".join(formatted_fields)

        # Find audio field from mapping or by name
        sound_field: str | None = mapping.get("sound_field")
        audio_field: str = (
            sound_field
            if sound_field
            else next((f for f in field_names if "sound" in f.lower() or "audio" in f.lower()), "[dim]N/A[/dim]")
        )

        # Check if this is the default note type
        is_default = ""
        if default_note_type and nt_name == default_note_type:
            is_default = "[bold green]✓ Default[/bold green]"
            # Also highlight the row number for better visibility
            row_num = f"[bold green]{i}[/bold green]"
        else:
            row_num = str(i)

        table.add_row(row_num, nt_name, fields_str, audio_field, cards_str, is_default)

    console.print(table)

    if is_chinese:
        console.print("\nField colors: [bold blue]Hanzi[/bold blue] • [green]Pinyin[/green] • [yellow]English[/yellow]")
    console.print("Fields are separated by • bullets for better readability")


def select_note_type(
    anki_client: AnkiClient, note_type_name: str | None = None, is_chinese: bool = False, save_to_config: bool = True
) -> Model:
    """Prompt user to select an Anki note type.

    Displays available note types and prompts the user to select one.
    Uses previously saved note type as the default selection if available.

    Args:
        anki_client: AnkiClient instance
        note_type_name: Pre-specified note type name to use (bypasses selection if provided)
        is_chinese: Whether this is for Chinese learning (affects field highlighting)
        save_to_config: Whether to save the selection as default

    Returns:
        The selected note type Model

    Raises:
        Add2ankiError: If no suitable note types are found
    """
    # Load configuration for default
    config = load_config()

    # If note_type_name is provided, try to use it directly without prompting
    if note_type_name:
        try:
            selected_model = anki_client.get_model_by_name(note_type_name)
            console.print(f"[bold green]Using specified note type:[/bold green] {selected_model.name}")

            # Save selection as default if requested
            if save_to_config:
                config.note_type = selected_model.name
                save_config(config)

            return selected_model
        except AnkiConnectError:
            # If the specified note type doesn't exist, continue with selection
            console.print(f"[bold yellow]Specified note type '{note_type_name}' not found.[/bold yellow]")

    # If we have a saved note type in config, try to use it
    if config.note_type:
        try:
            model = anki_client.get_model_by_name(config.note_type)
            console.print(f"[bold green]Using previously saved note type:[/bold green] {model.name}")
            return model
        except AnkiConnectError:
            # If the saved note type doesn't exist anymore, continue with selection
            console.print(f"[bold yellow]Previously saved note type '{config.note_type}' not found.[/bold yellow]")

    # Find suitable note types based on field structure
    suitable_note_types = find_suitable_note_types(anki_client)

    if not suitable_note_types:
        raise Add2ankiError("No suitable note types found in Anki. Please create a note type with appropriate fields.")

    # If there's only one suitable note type, use it
    if len(suitable_note_types) == 1:
        note_type_tuple = suitable_note_types[0]
        selected_model = note_type_tuple[0]
        console.print(f"[bold green]Using note type:[/bold green] {selected_model.name}")

        # Save selection as default if requested
        if save_to_config:
            config.note_type = selected_model.name
            save_config(config)

        return selected_model

    # Display available note types with default highlighted
    display_note_types(suitable_note_types, anki_client, is_chinese, config.note_type)

    # Find default selection index
    default_index = None
    if config.note_type:
        for i, note_type_entry in enumerate(suitable_note_types, 1):
            model = note_type_entry[0]
            if model.name == config.note_type:
                default_index = i
                break

    # Prompt for selection
    choices = [str(i) for i in range(1, len(suitable_note_types) + 1)]
    if default_index is not None:
        selection = IntPrompt.ask(
            "[bold blue]Select a note type[/bold blue]",
            choices=choices,
            default=str(default_index),
        )
    else:
        selection = IntPrompt.ask(
            "[bold blue]Select a note type[/bold blue]",
            choices=choices,
        )

    # Get the selected note type
    note_type_tuple = suitable_note_types[int(selection) - 1]
    selected_model = note_type_tuple[0]

    # Save selection as default if requested
    if save_to_config:
        config.note_type = selected_model.name
        save_config(config)

    return selected_model


def detect_language(text: str, hint: str | None = None) -> str:
    """Detect the language of a text.

    Args:
        text: The text to detect the language of
        hint: Optional language hint to improve detection

    Returns:
        The detected language code

    Raises:
        LanguageDetectionError: If the language could not be detected
    """
    try:
        languages = contextual_detect([text])
        if languages and languages[0]:
            return languages[0]
        raise LanguageDetectionError("Could not detect language")
    except Exception as e:
        raise LanguageDetectionError(f"Error detecting language: {e}") from e


def process_sentence(
    sentence_text: str,
    params: Settings,
    state: LanguageState | None = None,
) -> None:
    """Process a single sentence and add it to Anki.

    Args:
        sentence_text: The sentence to process.
        params: Settings instance containing common parameters.
        state: Optional language state for REPL mode context.
    """
    # Unpack parameters for clarity
    anki_client = params.anki_client
    translation_service = params.translation_service
    audio_service = params.audio_service
    style = params.style
    note_type_name = params.note_type_name
    dry_run = params.dry_run
    verbose = params.verbose
    debug = params.debug
    tags = params.tags
    source_lang = params.source_lang
    target_lang = params.target_lang
    launch_anki = params.launch_anki

    # Get the deck
    deck_name = params.deck_name
    deck = next((d for d in anki_client.get_decks() if d.name == deck_name), None)
    if not deck:
        deck = anki_client.create_deck(deck_name)

    # Get the model
    # Use select_note_type logic if name is 'default' or not provided
    if note_type_name and note_type_name.lower() != "default":
        try:
            # Try to get the model by the provided name first
            model = anki_client.get_model_by_name(note_type_name)
            console.print(f"[bold green]Using specified note type:[/bold green] {model.name}")
        except AnkiConnectError:
            # If specific name not found, fall back to selection logic
            console.print(
                f"[bold yellow]Specified note type '{note_type_name}' not found. Using selection logic.[/bold yellow]"
            )
            model = select_note_type(anki_client, note_type_name)
    else:
        # Handles None or 'default' case - uses saved config or prompts user
        model = select_note_type(anki_client, note_type_name)

    try:
        # Use source_lang if provided, otherwise detect
        detected_source_lang = source_lang
        if not detected_source_lang:
            # Use language detection with context if available
            if state and state.last_source_lang:
                # Use previous source language as a hint
                detected_source_lang = detect_language(sentence_text, hint=state.last_source_lang)
            else:
                detected_source_lang = detect_language(sentence_text)

        # Determine target language
        detected_target_lang = get_target_language(detected_source_lang, target_lang)

        # Update language state if provided
        if state:
            state.last_source_lang = detected_source_lang
            state.last_target_lang = detected_target_lang

        # Translate the sentence
        translation = translation_service.translate(sentence_text, style=style)

        # Generate audio if audio service is available
        audio_path = None
        if audio_service:
            try:
                audio_path = audio_service.generate_audio_file(translation.hanzi)
            except AudioGenerationError as e:
                console.print(f"[bold yellow]Warning:[/bold yellow] {e}")

        # Create a Sentence object
        sentence = Sentence(
            text=translation.english,
            translation=translation.hanzi,
            pronunciation=translation.pinyin,
            audio=audio_path,
            source_lang=detected_source_lang,
            target_lang=detected_target_lang,
            pronunciation_script="Pinyin",
        )

        # Add the sentence to Anki
        note_tags = [tag.strip() for tag in tags.split(",")] if tags else ["add2anki"]
        add_sentence(sentence, deck, model, anki_client, note_tags, dry_run, verbose)

    except Add2ankiError as e:
        console.print(f"[bold red]Error:[/bold red] {e}")
        if debug:
            import traceback

            console.print("[dim]" + traceback.format_exc() + "[/dim]")

    # Launch Anki if requested and not already running
    if launch_anki:
        try:
            # Check if Anki is already running
            status, _ = anki_client.check_connection()
            if not status:
                # Try to launch Anki
                console.print("[bold blue]Launching Anki...[/bold blue]")
                launch_status, launch_message = anki_client.launch_anki()
                if launch_status:
                    console.print(f"[bold green]{launch_message}[/bold green]")
                else:
                    console.print(f"[bold yellow]Warning:[/bold yellow] {launch_message}")
        except Exception as e:
            console.print(f"[bold yellow]Warning:[/bold yellow] Could not launch Anki: {e}")


def process_batch(
    sentences: Sequence[str],
    params: Settings,
) -> None:
    """Process a batch of sentences and add them to Anki.

    Args:
        sentences: The sentences to process
        params: Settings instance containing common parameters
    """
    # Extract only needed parameters
    verbose = params.verbose

    if params.debug:
        logging.basicConfig(level=logging.DEBUG)

    console = Console()  # Use Rich console
    success_count = 0

    for sentence in sentences:
        process_sentence(
            sentence,
            params,
        )
        success_count += 1

    if verbose:
        console.print(f"[bold green]Successfully processed {success_count} sentences[/bold green]")


def process_srt_file(
    file_path: str,
    params: Settings,
) -> None:
    """Process an SRT subtitle file and add the subtitles to Anki.

    Args:
        file_path: Path to the SRT file
        params: Settings instance containing common parameters

    Raises:
        SRTParsingError: If there's an error parsing the SRT file
        LanguageDetectionError: If the language of the subtitles can't be determined
        Add2ankiError: For other errors
    """

    # Unpack parameters for clarity
    anki_client = params.anki_client
    translation_service = params.translation_service
    audio_service = params.audio_service
    style = params.style
    note_type_name = params.note_type_name
    deck_name = params.deck_name
    dry_run = params.dry_run
    verbose = params.verbose
    tags = params.tags

    # Get the deck
    deck = next((d for d in anki_client.get_decks() if d.name == deck_name), None)
    if not deck:
        deck = anki_client.create_deck(deck_name)

    # Get the model
    if note_type_name:
        try:
            # Try to get the model by name
            model = anki_client.get_model_by_name(note_type_name)
        except AnkiConnectError:
            console.print(f"[bold yellow]Note type '{note_type_name}' not found. Using selection.[/bold yellow]")
            model = select_note_type(anki_client, note_type_name, save_to_config=(not dry_run))
    else:
        model = select_note_type(anki_client, note_type_name, save_to_config=(not dry_run))

    # Parse the SRT file
    console.print(f"[bold blue]Parsing SRT file:[/bold blue] {file_path}")

    try:
        # Parse and filter entries
        try:
            entries = list(filter_srt_entries(parse_srt_file(file_path)))
        except Exception as e:
            raise SRTParsingError(f"Error parsing SRT file: {e}", file_path=file_path) from e

        if not entries:
            raise SRTParsingError("No valid subtitles found in the SRT file", file_path=file_path)

        console.print(f"[bold green]Found {len(entries)} valid subtitles[/bold green]")

        # Check if the entries contain Mandarin
        sample_entries = entries[: min(5, len(entries))]
        mandarin_count = sum(1 for entry in sample_entries if is_mandarin(entry.text))

        if mandarin_count / len(sample_entries) < 0.5:
            raise LanguageDetectionError(
                "The SRT file does not appear to contain Mandarin Chinese subtitles",
                text=sample_entries[0].text if sample_entries else "",
            )

        # Load or create configuration
        config = load_config()

        # Update the last used deck in config
        config.deck_name = deck_name
        if not dry_run:
            save_config(config)

        # Process tags
        note_tags = []
        if tags is not None:
            if tags:  # If tags is not empty string
                note_tags = [tag.strip() for tag in tags.split(",")]
        else:
            note_tags = ["add2anki", "srt"]

        # Display tags information
        if note_tags:
            console.print(f"[bold blue]Adding tags:[/bold blue] {', '.join(note_tags)}")
        else:
            console.print("[bold blue]No tags will be added[/bold blue]")

        # Process each subtitle entry
        success_count = 0
        error_count = 0
        skip_count = 0

        for i, entry in enumerate(entries, 1):
            console.print(f"\n[bold blue]Processing subtitle {i} of {len(entries)}[/bold blue]")

            if verbose:
                console.print(f"[blue]Time: {entry.start_time} → {entry.end_time}[/blue]")

            console.print(f"[bold]Original (Mandarin):[/bold] {entry.text}")

            # Create reverse translation (Mandarin to English)
            # Prepare style instruction
            style_instruction = ""
            if style == "formal":
                style_instruction = " Use formal, literary language in the English translation."
            elif style == "conversational":
                style_instruction = " Use natural, conversational language in the English translation."
            elif style == "written":
                style_instruction = " Use clear, written language suitable for reading in the English translation."

            response = translation_service.client.chat.completions.create(
                model=translation_service.model,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": f"You are a helpful assistant that translates Mandarin Chinese to English. "
                        f"Provide the translation with the original Chinese (hanzi), pinyin romanization, "
                        f"and the English translation.{style_instruction} "
                        f"Respond with a JSON object with fields 'hanzi', 'pinyin', and 'english'.",
                    },
                    {
                        "role": "user",
                        "content": f"Translate the following Mandarin Chinese text to English: {entry.text}",
                    },
                ],
            )

            # Parse the response content as JSON
            import json

            content = response.choices[0].message.content
            if not content:
                raise Add2ankiError("Empty response from OpenAI API")

            data = json.loads(content)

            # Extract fields
            hanzi = data.get("hanzi", entry.text)
            pinyin = data.get("pinyin", "")
            english = data.get("english", "")

            # Generate audio for the Mandarin text (skip in dry-run mode)
            audio_path = None

            if not dry_run and audio_service is not None:
                console.print(f"[bold blue]Generating audio for:[/bold blue] {hanzi}")
                try:
                    audio_path = audio_service.generate_audio_file(hanzi)
                except AudioGenerationError as e:
                    console.print(f"[bold red]Error generating audio:[/bold red] {e}")
                    # Continue without audio

            # Create a Sentence object
            subtitle_sentence = create_sentence(
                text=english,  # English is the source language for SRT
                translation=hanzi,  # Hanzi is the translated text
                pronunciation=pinyin,  # Pinyin for pronunciation
                audio_path=audio_path,  # Audio path if generated
                source_lang="en",  # Source language is English
                target_lang="zh",  # Target language is Chinese
                pronunciation_script="Pinyin",
            )

            # Show preview in dry run mode
            if dry_run:
                console.print(f"[bold yellow]DRY RUN:[/bold yellow] Would add note to deck '{deck.name}'")
                console.print(f"[bold yellow]Note type:[/bold yellow] {model.name}")
                console.print(f"[bold yellow]Original text:[/bold yellow] {english}")
                console.print(f"[bold yellow]Translation:[/bold yellow] {hanzi}")
                console.print(f"[bold yellow]Pinyin:[/bold yellow] {pinyin}")
                if audio_path:
                    console.print(f"[bold yellow]Audio:[/bold yellow] {os.path.basename(audio_path)}")
                if note_tags:
                    console.print(f"[bold yellow]Tags:[/bold yellow] {', '.join(note_tags)}")
                else:
                    console.print("[bold yellow]Tags:[/bold yellow] none")
                success_count += 1
                continue

            try:
                # Add the sentence using our new function
                note = add_sentence(
                    sentence=subtitle_sentence,
                    deck=deck,
                    model=model,
                    anki_client=anki_client,
                    tags=note_tags,
                    dry_run=dry_run,
                    verbose=verbose,
                )

                if note:
                    success_count += 1
                else:
                    error_count += 1
            except Add2ankiError as e:
                console.print(f"[bold red]Error adding subtitle {i}:[/bold red] {e}")
                error_count += 1

        # Show summary
        if dry_run:
            console.print(
                f"\n[bold yellow]DRY RUN SUMMARY: Would have processed {len(entries)} subtitles[/bold yellow]"
            )
            console.print(f"[bold yellow]Would have added {success_count} notes[/bold yellow]")
            if skip_count > 0:
                console.print(f"[bold yellow]Would have skipped {skip_count} subtitles[/bold yellow]")
            if error_count > 0:
                console.print(f"[bold yellow]Would have encountered {error_count} errors[/bold yellow]")
        else:
            console.print(f"\n[bold green]Successfully added {success_count} notes[/bold green]")
            if skip_count > 0:
                console.print(f"[bold blue]Skipped {skip_count} subtitles[/bold blue]")
            if error_count > 0:
                console.print(f"[bold red]Failed to add {error_count} notes[/bold red]")

    except Add2ankiError as e:
        console.print(f"[bold red]Error processing SRT file:[/bold red] {e}")
        raise


def process_text_file(
    path: str,
    params: Settings,
) -> None:
    """Process a text file containing sentences to add to Anki.

    Args:
        path: Path to the text file
        params: Settings instance containing common parameters
    """
    try:
        with open(path, encoding="utf-8") as f:
            content = f.read()

        # Split into lines and clean up
        lines: list[str] = []
        for line in content.splitlines():
            # Remove comments and strip whitespace
            line = line.split("#")[0].strip()
            if line:  # Skip empty lines
                lines.append(line)

        if params.verbose:
            console.print(f"[bold blue]Found {len(lines)} sentences in {path}[/bold blue]")

        # Process the lines
        if lines:  # Only process if there are lines to process
            process_batch(lines, params)
        elif params.verbose:
            console.print("[yellow]No sentences found in file (empty or only comments)[/yellow]")
    except OSError as e:
        console.print(f"[red]Error reading file {path}: {e}[/red]")
        raise click.Abort() from e


def process_file(
    path: str,
    params: Settings,
) -> None:
    """Process a file and add its contents to Anki.

    Args:
        path: Path to the file
        params: Settings instance containing common parameters
    """
    # Check if the file exists
    if not os.path.exists(path):
        console.print(f"[bold red]Error:[/bold red] File not found: {path}")
        return

    # Process based on file extension
    file_ext = os.path.splitext(path)[1].lower()

    if file_ext in [".csv", ".tsv"]:
        from add2anki.tabular_data import process_tabular_file

        process_tabular_file(path, params)
    elif file_ext == ".srt":
        process_srt_file(path, params)
    elif file_ext == ".txt" or file_ext == ".md":
        process_text_file(path, params)
    else:
        console.print(f"[bold red]Error:[/bold red] Unsupported file type: {file_ext}")


def classify_positional_args(args: tuple[str, ...]) -> PositionalArgKind:
    """Classify positional arguments for add2anki CLI.

    Returns a TypedDict:
      - mode: 'interactive', 'paths', or 'sentences'
      - values: [] (interactive), list of paths, or list of sentences
    Raises ValueError for mixed types or invalid paths.
    Treats args with any extension (e.g. .txt, .csv, .tsv, .srt) as files, case-insensitive.
    """

    def is_file_like(arg: str) -> bool:
        dot = arg.rfind(".")
        # Require a non-space before the dot, and extension up to 6 chars
        return dot > 0 and arg[dot - 1] != " " and len(arg) - dot <= 6

    if not args:
        return {"mode": "interactive", "values": []}

    all_exist = [os.path.exists(arg) for arg in args]
    all_paths = all(all_exist)
    any_exist = any(all_exist)
    all_file_like = all(is_file_like(arg.lower()) for arg in args)
    any_file_like = any(is_file_like(arg.lower()) for arg in args)
    all_no_spaces = all(" " not in arg for arg in args)

    if all_paths or all_file_like:
        return {"mode": "paths", "values": list(args)}
    elif any_exist or any_file_like:
        raise ValueError("Cannot mix file paths with non-path arguments.")
    elif len(args) == 1:
        return {"mode": "sentences", "values": [args[0]]}
    elif all_no_spaces:
        # Treat as a single sentence formed by joining words
        combined = " ".join(args)
        return {"mode": "sentences", "values": [combined]}
    elif all(" " in arg for arg in args):
        # All are sentences (contain spaces)
        return {"mode": "sentences", "values": list(args)}
    else:
        raise ValueError("Cannot mix sentences and single words/paths.")


def interactive_add(
    params: Settings,
    state: LanguageState | None = None,
) -> None:
    """Interactive mode for adding cards to Anki.

    Args:
        params: Settings instance containing common parameters.
        state: Optional language state for REPL mode context.
    """
    # Extract only needed parameters
    anki_client = params.anki_client
    verbose = params.verbose
    launch_anki = params.launch_anki

    if params.debug:
        logging.basicConfig(level=logging.DEBUG)

    state = state or LanguageState()

    # Launch Anki if needed
    if launch_anki:
        anki_client.launch_anki()

    # Start REPL
    console = Console()
    console.print("[bold blue]Interactive mode - enter sentences to add to Anki[/bold blue]")
    console.print("[bold blue]Type 'exit', 'quit', or press Ctrl+D to exit[/bold blue]")

    while True:
        try:
            # Get input from user
            sentence = Prompt.ask("\n[bold green]Enter a sentence[/bold green]")
            if sentence.lower() in ("exit", "quit"):
                break

            # Process the sentence
            process_sentence(sentence, params, state)

        except (KeyboardInterrupt, EOFError):
            console.print("\n[bold blue]Exiting...[/bold blue]")
            break
        except Exception as e:
            if verbose:
                console.print_exception()
            else:
                console.print(f"[bold red]Error: {e}[/bold red]")


@click.command()
@click.argument("sentences", nargs=-1)
@click.option(
    "--deck",
    "-d",
    default=None,
    help="Name of the Anki deck to add cards to. If not specified, will use saved deck or prompt for selection.",
)
@click.option(
    "--file",
    "-f",
    type=click.Path(exists=True, file_okay=True, dir_okay=False, readable=True),
    help="File containing data to add (text file, .csv/.tsv with headers, or .srt subtitle file)",
)
@click.option(
    "--host",
    default="localhost",
    help="Host where AnkiConnect is running. Default: localhost",
)
@click.option(
    "--port",
    default=8765,
    help="Port where AnkiConnect is running. Default: 8765",
)
@click.option(
    "--audio-provider",
    "-a",
    type=click.Choice(["google-translate", "elevenlabs"], case_sensitive=False),
    default="google-translate",
    help="Audio generation service to use. Default: google-translate",
)
@click.option(
    "--style",
    "-s",
    type=click.Choice(["written", "formal", "conversational"], case_sensitive=False),
    default="conversational",
    help="Style of the translation. Default: conversational",
)
@click.option(
    "--note-type",
    "-n",
    help="Note type to use. If not specified, will try to find a suitable one.",
)
@click.option(
    "--tags",
    "-t",
    help="Comma-separated list of tags to add to the note. Default: 'add2anki'. Use empty string for no tags.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Process sentences but don't add them to Anki",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Show more detailed output",
)
@click.option(
    "--debug",
    is_flag=True,
    help="Enable debug logging for troubleshooting",
)
@click.option(
    "--launch-anki/--no-launch-anki",
    default=True,
    help="Launch Anki if it's not running. Default: True",
)
@click.option(
    "--source-lang",
    "-l",
    type=click.Choice(["en", "zh", "ja", "es", "fr", "de"], case_sensitive=False),
    help="Source language code. If not specified, will detect automatically.",
)
@click.option(
    "--target-lang",
    "-t",
    type=click.Choice(["en", "zh", "ja", "fr", "de"], case_sensitive=False),
    help="Target language code. If not specified, will be determined based on source language.",
)
@click.option(
    "--short-version",
    help="Show just the version number and exit.",
    is_flag=True,
    default=False,
)
@click.option(
    "--version",
    is_flag=True,
    default=False,
    help="Show the version and exit.",
)
def main(
    sentences: tuple[str, ...],
    deck: str | None,
    file: str | None,
    host: str,
    port: int,
    audio_provider: str,
    style: str,
    note_type: str | None,
    tags: str | None,
    dry_run: bool,
    verbose: bool,
    debug: bool,
    launch_anki: bool,
    source_lang: str | None,
    target_lang: str | None,
    version: bool,
    short_version: bool,
):
    """Add language learning cards to Anki.

    SENTENCES are the sentences to add. If not provided, will read from FILE.
    If a SENTENCE appears to be a file path and exists, it will be processed as a file.
    """
    if short_version:
        v = importlib.metadata.version("add2anki")
        click.echo(v)
        return
    elif version:
        v = importlib.metadata.version("add2anki")
        click.echo(f"add2anki version {v}")
        return

    if debug:
        logging.basicConfig(level=logging.DEBUG)

    # Check environment
    status, message = check_environment(audio_provider)
    if not status:
        console.print(f"[red]Error: {message}[/red]")
        return

    # Create Anki client
    anki_client = AnkiClient(host=host, port=port)
    if launch_anki:
        anki_client.launch_anki()

    # Get deck name
    config = load_config()
    if deck is None or deck.lower() == "default":
        # No deck specified, use saved deck or prompt
        deck = config.deck_name if config.deck_name is not None else select_deck(anki_client)

    # Create translation service
    translation_service = TranslationService()

    # Create audio service if needed
    audio_service = create_audio_service(audio_provider) if audio_provider != "none" else None

    # Convert style string to StyleType
    style_type = cast(StyleType, style)

    # Create a single Settings instance to pass to all functions
    params = Settings(
        deck_name=deck,
        deck=None,
        anki_client=anki_client,
        translation_service=translation_service,
        audio_service=audio_service,
        style=style_type,
        note_type_name=note_type,
        note_type=None,
        dry_run=dry_run,
        verbose=verbose,
        debug=debug,
        tags=tags,
        source_lang=source_lang,
        target_lang=target_lang,
        launch_anki=launch_anki,
    )

    # Process file if provided
    if file:
        process_file(file, params)
        return

    # Classify positional arguments
    arg_info = classify_positional_args(sentences)

    if arg_info["mode"] == "interactive":
        interactive_add(params)
        return
    elif arg_info["mode"] == "paths":
        for path in arg_info["values"]:
            process_file(path, params)
        return
    elif arg_info["mode"] == "sentences":
        process_batch(arg_info["values"], params)
        return


if __name__ == "__main__":
    main()
