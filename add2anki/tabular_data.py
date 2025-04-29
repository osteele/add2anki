import csv
import os
import pathlib
from collections.abc import Sequence
from typing import Any

from rich.console import Console
from rich.table import Table

from add2anki.anki_client import AudioConfig
from add2anki.cli import (
    Settings,
    add_sentence,
    check_note_type_compatibility,
    create_audio_config,
    create_sentence,
    get_required_field,
    get_target_language,
    map_csv_headers_to_anki_fields,
    select_note_type,
)
from add2anki.config import load_config, save_config
from add2anki.exceptions import Add2ankiError, AudioGenerationError, CSVColumnMappingError, FieldMappingError

console = Console()


def is_chinese_learning_table(headers: Sequence[str]) -> bool:
    """Determine if the CSV/TSV table is for Chinese language learning.

    Args:
        headers: Sequence of column headers from the CSV/TSV file

    Returns:
        True if the table appears to be for Chinese learning
    """
    chinese_indicators = ["chinese", "mandarin", "hanzi"]
    headers_lower = [h.lower() for h in headers]

    return any(indicator in header for header in headers_lower for indicator in chinese_indicators)


def verify_audio_files(file_path: str, rows: list[dict[str, str]], audio_columns: list[str]) -> list[str]:
    """Verify that audio files referenced in the CSV/TSV exist.

    Args:
        file_path: Path to the CSV/TSV file
        rows: List of dictionaries representing rows from the CSV/TSV
        audio_columns: List of column names that contain audio file paths

    Returns:
        List of missing audio files
    """
    missing_files: list[str] = []
    base_dir = pathlib.Path(file_path).parent
    media_dir = base_dir / "media"

    for row_num, row in enumerate(rows, 1):
        for column in audio_columns:
            if row.get(column):
                audio_value = row[column]

                # Handle Anki-style sound field value
                if audio_value.startswith("[sound:") and audio_value.endswith("]"):
                    filename = audio_value[7:-1]  # Remove [sound: and ]
                    # Try base directory first, then media subdirectory
                    audio_path = base_dir / filename
                    if not audio_path.exists():
                        audio_path = media_dir / filename
                        if not audio_path.exists():
                            missing_files.append(
                                f"Row {row_num}, '{column}': {filename} (not found in {base_dir} or {media_dir})"
                            )
                else:
                    # Regular file path
                    audio_path = base_dir / audio_value
                    if not audio_path.exists():
                        missing_files.append(f"Row {row_num}, '{column}': {audio_value}")

    return missing_files


def find_audio_columns(headers: Sequence[str]) -> list[str]:
    """Find columns that might contain audio file paths.

    Args:
        headers: Sequence of column headers from the CSV/TSV file

    Returns:
        List of column names that likely contain audio file paths
    """
    audio_indicators = ["audio", "sound", "mp3", "wav", "ogg"]
    return [header for header in headers if any(indicator in header.lower() for indicator in audio_indicators)]


def process_tabular_file(
    file_path: str,
    params: Settings,
    note_type_name: str | None = None,
    tags: str | None = None,
    source_lang: str | None = None,
    target_lang: str | None = None,
    is_chinese: bool | None = None,
) -> None:
    """Process a CSV or TSV file and add the rows to Anki.

    Args:
        file_path: Path to the CSV/TSV file
        params: Settings instance containing common parameters
        note_type_name: Optional note type name to use
        tags: Optional comma-separated list of tags to add to notes
        source_lang: Optional source language code
        target_lang: Optional target language code
        is_chinese: Whether this is for Chinese learning

    Raises:
        CSVColumnMappingError: If CSV columns can't be mapped to Anki fields
        FieldMappingError: If fields can't be properly mapped
        Add2ankiError: For other errors
    """
    # Extract parameters
    deck_name = params.deck_name
    anki_client = params.anki_client
    audio_service = params.audio_service
    note_type_name = note_type_name or str(params.note_type_name)
    dry_run = params.dry_run
    verbose = params.verbose
    tags = tags or params.tags
    source_lang = source_lang or params.source_lang
    target_lang = target_lang or params.target_lang
    translation_service = params.translation_service

    # Variables for field mapping
    source_field = None
    target_field = None
    pronunciation_field = None
    audio_path = None
    error_count = 0

    console = Console()  # Use Rich console

    # Determine file type
    file_ext = os.path.splitext(file_path)[1].lower()
    if file_ext == ".csv":
        file_type = "CSV"
    elif file_ext == ".tsv":
        file_type = "TSV"
    else:
        raise CSVColumnMappingError(
            f"Unsupported file extension: {file_ext}. Expected .csv or .tsv", csv_file=file_path
        )

    # Open the CSV/TSV file
    try:
        with open(file_path, encoding="utf-8", newline="") as f:
            dialect = csv.Sniffer().sniff(f.read(1024))
            f.seek(0)
            reader = csv.DictReader(f, dialect=dialect)
            headers = reader.fieldnames or []
            rows = list(reader)
    except (OSError, csv.Error) as e:
        console.print(f"[red]Error reading file {file_path}: {e}[/red]")
        raise CSVColumnMappingError(f"Error reading CSV/TSV file: {e}", csv_file=file_path) from e

    console.print(f"[bold green]Read {len(rows)} rows from {file_type} file[/bold green]")

    # Check if the table is for Chinese language learning
    is_chinese = is_chinese_learning_table(headers) if is_chinese is None else is_chinese

    # Verify audio files if applicable
    audio_columns = find_audio_columns(headers)
    if audio_columns:
        console.print(f"[bold blue]Found potential audio columns:[/bold blue] {', '.join(audio_columns)}")
        missing_files = verify_audio_files(file_path, rows, audio_columns)
        if missing_files:
            for missing in missing_files:
                console.print(f"[bold red]Missing audio file:[/bold red] {missing}")
            raise AudioGenerationError(
                f"Found {len(missing_files)} missing audio files in CSV file",
                text="",  # No specific text
                provider="CSV audio column",
            )

    # Load or create configuration
    config = load_config()

    # Determine target language
    if source_lang is None:
        raise ValueError("source_lang must be provided")
    target_lang = get_target_language(source_lang, target_lang)

    # Determine note type
    selected_note_type = select_note_type(anki_client, str(note_type_name), is_chinese)

    # At this point we have a selected note type
    field_names = anki_client.get_field_names(selected_note_type)

    # Check if this note type is compatible with our CSV headers
    is_compatible, error_message = check_note_type_compatibility(anki_client, selected_note_type, headers)
    if not is_compatible:
        error_message = error_message or "Unknown compatibility issue"
        model_name = selected_note_type.name if hasattr(selected_note_type, "name") else str(selected_note_type)
        raise CSVColumnMappingError(
            f"Note type '{model_name}' is not compatible with CSV columns: {error_message}",
            csv_file=file_path,
            missing_columns=[
                field
                for field in anki_client.get_field_names(selected_note_type)
                if field.lower() not in [h.lower() for h in headers]
            ],
        )

    # Map CSV/TSV headers to Anki fields
    field_mapping = map_csv_headers_to_anki_fields(headers, field_names)

    # Check if we have any valid field mappings
    if not field_mapping:
        raise FieldMappingError(
            f"Could not map any headers to Anki fields for note type '{selected_note_type.name}'",
            model_name=selected_note_type.name,
            missing_fields=field_names,
        )

    # Show the field mapping
    console.print("[bold blue]Field mapping:[/bold blue]")
    field_table = Table(show_header=True, header_style="bold magenta")
    field_table.add_column("Anki Field")
    field_table.add_column("CSV/TSV Column")

    for anki_field, csv_column in field_mapping.items():
        field_table.add_row(anki_field, csv_column)

    console.print(field_table)

    # Check for any unmapped Anki fields
    unmapped_fields = [f for f in field_names if f not in field_mapping]
    if unmapped_fields:
        console.print(f"[bold yellow]Warning:[/bold yellow] Unmapped Anki fields: {', '.join(unmapped_fields)}")

    # Prepare tags
    note_tags = []
    if tags is not None:
        if tags:  # If tags is not empty string
            note_tags = [tag.strip() for tag in tags.split(",")]
    else:
        note_tags = ["add2anki"]

    # Display tags information
    if note_tags:
        console.print(f"[bold blue]Adding tags:[/bold blue] {', '.join(note_tags)}")
    else:
        console.print("[bold blue]No tags will be added[/bold blue]")

    # Process each row in the CSV/TSV
    success_count = 0
    error_count = 0

    for row_num, row in enumerate(rows, 1):
        console.print(f"\n[bold blue]Processing row {row_num} of {len(rows)}[/bold blue]")

        # Prepare fields for the note from mapped columns
        fields: dict[str, str] = {}
        for anki_field, csv_column in field_mapping.items():
            if csv_column in row:
                fields[anki_field] = row[csv_column]

        #  Combine audio handling for both Chinese and non-Chinese
        anki_sound_field: str | None = None
        csv_audio_column: str | None = None
        for field in field_names:
            if "sound" in field.lower() or "audio" in field.lower():
                anki_sound_field = field
                csv_audio_column = field_mapping.get(anki_sound_field)
                break

        audio_config: AudioConfig | None = None
        audio_value_from_csv: str | None = None

        if anki_sound_field and csv_audio_column and csv_audio_column in row:
            audio_value_from_csv = row.get(csv_audio_column)

        needs_audio_generation = True
        if audio_value_from_csv:
            if audio_value_from_csv.startswith("[sound:") and audio_value_from_csv.endswith("]"):
                assert anki_sound_field is not None
                fields[anki_sound_field] = audio_value_from_csv
                needs_audio_generation = False
                audio_config = None
                if verbose:
                    console.print(f"[blue]Using existing audio field value: {audio_value_from_csv}[/blue]")
            else:
                base_dir = pathlib.Path(file_path).parent
                potential_path = base_dir / audio_value_from_csv
                media_path = base_dir / "media" / audio_value_from_csv
                actual_path = None
                if potential_path.exists():
                    actual_path = potential_path
                elif media_path.exists():
                    actual_path = media_path

                if actual_path:
                    needs_audio_generation = False
                    assert anki_sound_field is not None
                    audio_config = create_audio_config(str(actual_path), field_names, [anki_sound_field])
                    fields[anki_sound_field] = ""
                    if verbose:
                        console.print(f"[blue]Attaching audio file: {actual_path}[/blue]")
                else:
                    console.print(
                        f"[yellow]Warning: Audio path '{audio_value_from_csv}' not found for row {row_num}. "
                        "Will attempt generation if possible.[/yellow]"
                    )
                    needs_audio_generation = True
                    assert anki_sound_field is not None
                    fields[anki_sound_field] = ""

        # Initialize hanzi_field to avoid possibly unbound error
        hanzi_field = None
        for field_name in field_names:
            if field_name.lower() in ("hanzi", "chinese", "characters"):
                hanzi_field = field_name
                break

        # --- Handle Chinese-specific logic (Translation/Pinyin/Audio Generation) ---
        if is_chinese:
            hanzi_text = fields.get(hanzi_field or "", "") if hanzi_field else ""

            needs_translation = bool(hanzi_field and not fields.get(hanzi_field))
            needs_pinyin = False
            pinyin_field = None
            for field_name in field_names:
                if field_name.lower() in ("pinyin", "pronunciation"):
                    pinyin_field = field_name
                    needs_pinyin = bool(pinyin_field and not fields.get(pinyin_field))
                    break

            if (needs_translation or needs_pinyin) and hanzi_text:
                console.print(f"[blue]Getting pronunciation and translation for:[/blue] {hanzi_text}")
                translation_result = translation_service.translate(hanzi_text, style=params.style)
                if needs_pinyin and pinyin_field:
                    fields[pinyin_field] = translation_result.pinyin
                if needs_translation and hanzi_field:
                    fields[hanzi_field] = translation_result.english

            if hanzi_field and not fields.get(hanzi_field, "").strip():
                console.print(
                    f"[yellow]Warning: Hanzi field '{hanzi_field}' is empty for row {row_num}. "
                    "Will attempt generation if possible.[/yellow]"
                )

        # Generate audio if needed and possible
        if needs_audio_generation and anki_sound_field and audio_service:
            hanzi_text = fields.get(hanzi_field or "", "") if is_chinese and hanzi_field else ""
            console.print(f"[bold blue]Generating audio for:[/bold blue] {hanzi_text}")

            # Generate audio file
            if not dry_run:
                generated_audio_path = audio_service.generate_audio_file(hanzi_text)
                if generated_audio_path:
                    audio_gen_fields: list[str] = [anki_sound_field]
                    audio_config = create_audio_config(generated_audio_path, field_names, audio_gen_fields)
                    fields[anki_sound_field] = ""
            else:
                # In dry run mode, just simulate audio generation
                dry_run_fields: list[str] = [anki_sound_field]
                audio_config = AudioConfig(
                    filename=f"[Would generate audio for '{hanzi_text}']",
                    path="[dry-run-placeholder]",
                    fields=dry_run_fields,
                )
                fields[anki_sound_field] = ""

        # --- End Chinese-specific logic ---
        # Final check before adding/printing
        required_field = get_required_field(anki_client, selected_note_type)
        if required_field and not fields.get(required_field, "").strip():
            console.print(
                f"[yellow]Warning: Required field '{required_field}' is empty for row {row_num}. "
                "Skipping note.[/yellow]"
            )
            error_count += 1
            continue

        # Handle fields that might have non-string values - convert to strings
        clean_fields: dict[str, str] = {}
        for field_name, value in fields.items():
            # Use explicit type annotation to help the type checker
            field_value: Any = value
            # Convert any value to string, handling None as empty string
            if field_value is None:
                clean_fields[field_name] = ""
            else:
                clean_fields[field_name] = str(field_value)
        # Replace the original fields dict with the clean one
        fields = clean_fields

        # Show preview in dry run mode
        if dry_run:
            console.print(f"[bold yellow]DRY RUN:[/bold yellow] Would add note to deck '{deck_name}'")
            console.print(f"[bold yellow]Note type:[/bold yellow] {selected_note_type.name}")
            console.print(f"[bold yellow]Fields:[/bold yellow] {fields}")
            if audio_config and "filename" in audio_config:
                console.print(f"[bold yellow]Audio:[/bold yellow] {audio_config['filename']}")
            elif anki_sound_field and fields.get(anki_sound_field, "").startswith("[sound:"):
                console.print(f"[bold yellow]Audio:[/bold yellow] Using field value {fields[anki_sound_field]}")
            if note_tags:
                console.print(f"[bold yellow]Tags:[/bold yellow] {', '.join(note_tags)}")
            else:
                console.print("[bold yellow]Tags:[/bold yellow] none")
            success_count += 1  # Count as success in dry run if it reaches here
            continue

        # Create a Sentence object
        text = fields.get(source_field or field_names[0], "")
        translation = fields.get(target_field or field_names[1] if len(field_names) > 1 else "", "")
        pronunciation = fields.get(pronunciation_field or field_names[2] if len(field_names) > 2 else "", "")

        # Determine source and target languages
        source_lang = source_lang or "en"
        target_lang = get_target_language(source_lang, target_lang)

        # Create the sentence object
        sentence = create_sentence(
            text=text,
            translation=translation,
            pronunciation=pronunciation or None,
            audio_path=audio_path,
            source_lang=source_lang,
            target_lang=target_lang,
            pronunciation_script="Pinyin" if target_lang == "zh" and pronunciation else None,
        )

        # Get the Deck object
        deck = next((d for d in anki_client.get_decks() if d.name == deck_name), None)
        if not deck:
            deck = anki_client.create_deck(deck_name)

        # Get the Model object
        model = anki_client.get_model_by_name(selected_note_type.name)

        # Add the sentence using the new function
        try:
            note = add_sentence(
                sentence=sentence, deck=deck, model=model, anki_client=anki_client, tags=note_tags, verbose=verbose
            )
            if note:
                console.print(f"[bold green]✓ Added note with ID:[/bold green] {note.id}")
                success_count += 1
            else:
                error_count += 1
        except Add2ankiError as e:
            console.print(f"[bold red]Error adding note:[/bold red] {e}")
            error_count += 1

    # Update the last used deck and note type in config
    config.deck_name = deck_name
    if is_chinese and config.note_type != selected_note_type.name:
        config.note_type = selected_note_type.name
    if not dry_run:
        save_config(config)

    # Show summary
    if dry_run:
        console.print(
            "\n[bold yellow]DRY RUN SUMMARY: Processed "
            f"{len(rows)} rows. Would attempt to add {success_count} notes.[/bold yellow]"
        )
        if error_count > 0:
            console.print(
                "[bold yellow]{error_count} rows encountered issues during processing "
                "(e.g., missing required field).[/bold yellow]"
            )
    else:
        console.print(f"\n[bold green]Successfully added {success_count} notes[/bold green]")
        if error_count > 0:
            console.print(f"[bold red]Failed processing or adding for {error_count} rows[/bold red]")
