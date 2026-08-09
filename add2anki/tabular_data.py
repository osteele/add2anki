import csv
import os
import pathlib
from collections.abc import Mapping, Sequence

from rich.console import Console

from add2anki.anki_client import AnkiClient, AudioConfig, Model, Note
from add2anki.cli import (
    Settings,
    create_audio_config,
    select_note_type,
)
from add2anki.config import load_config, save_config
from add2anki.exceptions import (
    Add2ankiError,
    AudioGenerationError,
    CSVColumnMappingError,
    FieldMappingError,
)
from add2anki.field_mapping import AnkiFieldName, InputFieldName, find_field_mapping

console = Console()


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
                    media_path = media_dir / audio_value
                    if not audio_path.exists() and not media_path.exists():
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


def add_note_from_fields(
    anki_client: AnkiClient,
    deck_name: str,
    model: Model,
    input_fields: dict[str, str],
    tags: list[str] | None = None,
    audio_config: AudioConfig | None = None,
    verbose: bool = False,
    field_mapping: Mapping[InputFieldName, AnkiFieldName] | None = None,
) -> Note | None:
    """Add a note to Anki using input fields mapped to model fields.

    Args:
        anki_client: The AnkiClient instance
        deck_name: Name of the deck to add the note to
        model: The Anki Model to use
        input_fields: Dictionary of input field names to values
        tags: Optional list of tags to add to the note
        audio_config: Optional audio configuration
        verbose: Whether to print verbose output

    Returns:
        The created Note object, or None if creation failed

    Raises:
        FieldMappingError: If fields can't be properly mapped
        Add2ankiError: For other errors related to adding notes
    """
    # Get the field names for this model
    model_field_names: list[str] = anki_client.get_field_names(model)

    # Map input field names to model field names
    # We create a list of input field names from the keys of input_fields
    input_field_names: list[InputFieldName] = [InputFieldName(field) for field in input_fields]

    # Find field mapping without language inference
    field_mapping = field_mapping or find_field_mapping(model, input_field_names, allow_unmapped=True)

    if not field_mapping:
        raise FieldMappingError(
            f"Could not map input fields to Anki note fields for model '{model.name}'",
            model_name=model.name,
            missing_fields=list(model_field_names),
        )

    # Map the input fields to model fields
    model_fields: dict[str, str] = {}
    for input_field, model_field in field_mapping.items():
        if input_field in input_fields:
            model_fields[str(model_field)] = input_fields[input_field]

    # Add the note
    note: Note = anki_client.add_note(
        deck_name=deck_name,
        model_name=model.name,
        fields=model_fields,
        tags=tags or [],
        audio=audio_config,
    )

    return note


def process_tabular_file(
    file_path: str,
    settings: Settings,
) -> None:
    """Process a CSV or TSV file and add the rows to Anki.

    Args:
        file_path: Path to the CSV/TSV file
        settings: Settings instance containing common parameters

    Raises:
        CSVColumnMappingError: If CSV columns can't be mapped to Anki fields
        FieldMappingError: If fields can't be properly mapped
        Add2ankiError: For other errors
    """
    console = Console()  # Initialize Rich console locally
    verbose = settings.verbose
    dry_run = settings.dry_run

    # Variables for field mapping
    error_count = 0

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

    # We don't need to check for specific language content anymore
    # The note type selection will use get_semantic_type to highlight fields appropriately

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

    # Determine note type based on headers and user preference, not language
    selected_note_type = select_note_type(settings.anki_client, settings.note_type_name)

    # At this point we have a selected note type
    field_names = settings.anki_client.get_field_names(selected_note_type)
    input_field_names = [InputFieldName(header) for header in headers]
    field_mapping = find_field_mapping(selected_note_type, input_field_names, allow_unmapped=True)
    if not field_mapping:
        raise FieldMappingError(
            f"Could not map any headers to Anki fields for note type '{selected_note_type.name}'",
            model_name=selected_note_type.name,
            missing_fields=list(headers),
        )

    # Show the headers from the CSV file
    console.print("[bold blue]CSV/TSV headers:[/bold blue]")
    for header in headers:
        console.print(f"- {header}")

    # Prepare tags
    note_tags = settings.tags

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

        # Convert row fields that might be non-string values to strings
        clean_row: dict[str, str] = {}
        for header, value in row.items():
            if value is None:
                clean_row[header] = ""
            else:
                clean_row[header] = str(value)

        # Handle audio fields if present
        audio_config: AudioConfig | None = None
        audio_columns = find_audio_columns(headers)

        for audio_column in audio_columns:
            if row.get(audio_column):
                audio_value = row[audio_column]
                audio_field = field_mapping.get(InputFieldName(audio_column))

                if audio_value.startswith("[sound:") and audio_value.endswith("]"):
                    # Already in Anki sound format, keep it as is
                    if verbose:
                        console.print(f"[blue]Using existing audio field value: {audio_value}[/blue]")
                else:
                    # Check if it's a file path
                    base_dir = pathlib.Path(file_path).parent
                    potential_path = base_dir / audio_value
                    media_path = base_dir / "media" / audio_value

                    actual_path = None
                    if potential_path.exists():
                        actual_path = potential_path
                    elif media_path.exists():
                        actual_path = media_path

                    if actual_path and audio_field:
                        # Create audio config for this file
                        audio_config = create_audio_config(str(actual_path), field_names, [str(audio_field)])
                        clean_row[audio_column] = ""
                        if verbose:
                            console.print(f"[blue]Attaching audio file: {actual_path}[/blue]")
                    else:
                        console.print(
                            f"[yellow]Warning: Audio path '{audio_value}' not found for row {row_num}.[/yellow]"
                        )
                break  # Only handle the first audio column for now

        # Show preview in dry run mode
        mapped_fields = {
            str(model_field): clean_row[str(input_field)]
            for input_field, model_field in field_mapping.items()
            if str(input_field) in clean_row
        }
        if dry_run:
            console.print(f"[bold yellow]DRY RUN:[/bold yellow] Would add note to deck '{settings.deck_name}'")
            console.print(f"[bold yellow]Note type:[/bold yellow] {selected_note_type.name}")
            console.print(f"[bold yellow]Fields:[/bold yellow] {mapped_fields}")
            if audio_config and "filename" in audio_config:
                console.print(f"[bold yellow]Audio:[/bold yellow] {audio_config['filename']}")
            if note_tags:
                console.print(f"[bold yellow]Tags:[/bold yellow] {', '.join(note_tags)}")
            else:
                console.print("[bold yellow]Tags:[/bold yellow] none")
            success_count += 1  # Count as success in dry run if it reaches here
            continue

        # Get the model
        model = settings.anki_client.get_model_by_name(selected_note_type.name)

        # Add the note using the new function that handles field mapping
        try:
            note = add_note_from_fields(
                anki_client=settings.anki_client,
                deck_name=settings.deck_name,
                model=model,
                input_fields=clean_row,
                tags=note_tags,
                audio_config=audio_config,
                verbose=verbose,
                field_mapping=field_mapping,
            )

            if note:
                console.print(f"[bold green]✓ Added note with ID:[/bold green] {note.id}")
                success_count += 1
            else:
                console.print("[bold red]Failed to add note[/bold red]")
                error_count += 1
        except Add2ankiError as e:
            console.print(f"[bold red]Error adding note:[/bold red] {e}")
            error_count += 1

    # Update the last used deck and note type in config
    config.deck_name = settings.deck_name
    if config.note_type != selected_note_type.name:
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
                f"[bold yellow]{error_count} rows encountered issues during processing "
                "(e.g., missing required field).[/bold yellow]"
            )
    else:
        console.print(f"\n[bold green]Successfully added {success_count} notes[/bold green]")
        if error_count > 0:
            console.print(f"[bold red]Failed processing or adding for {error_count} rows[/bold red]")
